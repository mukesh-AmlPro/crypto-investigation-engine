"""Everything that can be read about the execution of one EVM transaction, as one file with a hash (roadmap S4.14, S4.9).

The transaction, receipt and block are kept as the node gave them. The balance changes, calls and state changes come from the readers that the transaction page
uses. The contract versions say which code the called contracts had before the block and whether it is the same now. A part that a provider cannot give is in the file with its reason. The content hash is the shared one, so /verify-report accepts the file.
"""
import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Path, Response

from app import audit
from app.auth import get_current_user
from app.chains.base import ChainError, NotFound, SourceUnavailable, now_iso
from app.db import connect
from app.entitlements import download_user
from app.intel import balance_changes, contract_versions, evm_execution, governance, smart_account
from app.intel.governance import NET

router = APIRouter(prefix="/intel", tags=["Execution forensics"])
MAX_BYTES, SECONDS = 5_000_000, 45
TX = Path(pattern=r"^0x[0-9a-fA-F]{64}$")
VERSION = "execution-evidence-2"  # 2: contract versions at the block (S4.9)
LIMITS = (
    "The transaction, receipt and block are what one node returned. They were not checked against a second operator.",
    "Calls and state changes need a provider with debug access. Input data and storage values are not in the file, only method identifiers and counts.",
    "The file shows what was executed. It does not show who controls an address, or why the transaction was made.")


async def collect(network: str, tx_hash: str, adapter=None) -> dict:
    adapter, tx_hash = adapter or smart_account._adapter(network), tx_hash.lower()
    tx, receipt = await asyncio.gather(adapter.rpc("eth_getTransactionByHash", [tx_hash]), adapter.rpc("eth_getTransactionReceipt", [tx_hash]))
    if not isinstance(tx, dict) and not isinstance(receipt, dict):
        raise NotFound("No public node knows this transaction")
    if any(isinstance(x, dict) and str(x.get(k)).lower() != tx_hash for x, k in ((tx, "hash"), (receipt, "transactionHash"))):
        raise SourceUnavailable("The node answered with another transaction")
    number = (receipt or tx).get("blockNumber")

    async def part(work):
        try:
            return {"state": "read", "reason": None, "data": await asyncio.wait_for(work, SECONDS)}
        except asyncio.TimeoutError:
            return {"state": "not read", "reason": "the time limit was reached", "data": None}
        except (ChainError, ValueError) as exc:
            return {"state": "not read", "reason": " ".join(str(exc).split())[:300], "data": None}

    async def block():
        got = await adapter.rpc("eth_getBlockByNumber", [number, False])
        if not isinstance(got, dict):
            raise SourceUnavailable("the node gave no block")
        return {k: got.get(k) for k in ("number", "hash", "parentHash", "timestamp", "miner", "stateRoot", "receiptsRoot", "transactionsRoot", "gasUsed", "baseFeePerGas")}
    given = lambda x, what: {"state": "read" if isinstance(x, dict) else "not read", "reason": None if isinstance(x, dict) else f"no node gave the {what}", "data": x if isinstance(x, dict) else None}
    waiting = {"state": "not read", "reason": "the transaction is not in a block yet", "data": None}
    names = ("block", "balance_changes", "calls", "state_changes", "contract_versions")
    got = await asyncio.gather(part(block()), part(balance_changes.balance_changes(network, tx_hash, adapter)), part(evm_execution.trace_evm_execution(network, tx_hash)),
                               part(evm_execution.state_diff(network, tx_hash)), part(contract_versions.contract_versions(network, tx_hash, adapter))) if number else [waiting] * 5
    parts = {"transaction": given(tx, "transaction"), "receipt": given(receipt, "receipt"), **dict(zip(names, got))}
    checks = []
    if parts["block"]["data"] and receipt:
        same = str(receipt.get("blockHash")).lower() == str(parts["block"]["data"]["hash"]).lower()
        checks.append({"check": "The receipt names the hash of the block that the node gives for that height.", "result": "agrees" if same else "does not agree; the block may have been replaced"})
    logs = (receipt or {}).get("logs")
    if parts["calls"]["data"] and isinstance(logs, list) and parts["calls"]["data"].get("logs") and not parts["calls"]["data"].get("truncated"):
        seen = sum(not x["reverted"] for x in parts["calls"]["data"]["logs"])
        checks.append({"check": "The trace has as many events as the receipt.", "result": "agrees" if seen == len(logs) else f"does not agree ({seen} and {len(logs)})"})
    return {"title": "AMLPro execution evidence", "report_id": str(uuid.uuid4()), "report_version": VERSION, "generated_at": now_iso(), "network": network, "tx_hash": tx_hash,
            "parts": parts, "not_read": [f"{k.replace('_', ' ')}: {v['reason']}" for k, v in parts.items() if v["state"] != "read"], "checks": checks, "source": adapter.source_name(), "limitations": list(LIMITS)}


@router.get("/execution-evidence/{network}/{tx_hash}")
async def execution_evidence(network: str = NET, tx_hash: str = TX, user=Depends(get_current_user)):
    """What the file would hold, for the screen: states, reasons and checks, without the raw data."""
    got = await governance._metered(user, lambda: collect(network, tx_hash))
    return {**got, "parts": {k: {"state": v["state"], "reason": v["reason"]} for k, v in got["parts"].items()}}


@router.get("/execution-evidence/{network}/{tx_hash}/export")
async def export_execution_evidence(network: str = NET, tx_hash: str = TX, user=Depends(download_user)):
    from app import report_signing
    report = await governance._metered(user, lambda: collect(network, tx_hash))
    report["content_sha256"] = report_signing.recompute_content_hash(report)
    if len(json.dumps(report, default=str)) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="The evidence of this transaction is too large for one file")
    with connect() as db:  # no audit record, no file
        report_signing.sign_report(db, report, "")
        audit.record(db, "execution_evidence.exported", actor=user, target_type="transaction", target_id=f"{network}:{report['tx_hash']}",
                     details={"report_id": report["report_id"], "content_sha256": report["content_sha256"], "not_read": len(report["not_read"])})
    return Response(json.dumps(report, indent=2, ensure_ascii=False), media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="amlpro-execution-{network}-{report["tx_hash"][:12]}.json"', "X-Content-SHA256": report["content_sha256"], "Cache-Control": "no-store"})
