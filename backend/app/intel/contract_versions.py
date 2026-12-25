"""Which contract code a transaction ran against, and whether it is still the same (roadmap S4.9, transaction digital twin). Read only.

For the contract a transaction called, a contract it made and the contracts that emitted its events, this reads the state just
before the transaction's block (block N-1) and at the latest block:

* the keccak-256 of the code at the address (eth_getCode),
* where the address forwards its calls: EIP-1967 implementation or beacon, EIP-1822, legacy OpenZeppelin, an EIP-1167 clone or an
  EIP-7702 delegation, and the keccak-256 of that code.

The two are compared, so an investigator sees when the code behind an address was replaced after the transaction. An Upgraded event in
the transaction itself is named, because then the code changed while the transaction ran. Nothing is signed or sent. Old state needs a
node that keeps it (an archive node); a refusal is reported per contract as not read, never guessed.
"""
import asyncio
import re

from fastapi import APIRouter, Depends, Path

from app import audit
from app.auth import get_current_user
from app.chains.abi import keccak256
from app.chains.base import ChainError, NotFound, SourceUnavailable, now_iso
from app.intel import smart_account
from app.intel.mev_proxy import SEL_IMPLEMENTATION, SLOTS, minimal_proxy_target, slot_address

router = APIRouter(prefix="/intel/execution", tags=["Execution forensics"])
VERSION = "contract-versions-1"
MAX_CONTRACTS = 8
PARALLEL = 4
SECONDS = 40
CODE_RE = re.compile(r"^0x(?:[0-9a-fA-F]{2})*$")
WORD_RE = re.compile(r"^0x[0-9a-fA-F]{0,64}$")
ADDR_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
UPGRADED = "0x" + keccak256(b"Upgraded(address)").hex()
BEACON_UPGRADED = "0x" + keccak256(b"BeaconUpgraded(address)").hex()
NO_ARCHIVE = ("missing trie node", "header not found", "historical state", "state is not available", "pruned", "archive")
LIMITS = (
    "The state is read at the end of the block before the transaction. A change made earlier in the same block by another transaction is not seen.",
    "Only standard forwarding patterns are read. A contract that keeps its implementation elsewhere is shown as a plain contract.",
    "The same code hash says the code is identical. It does not say what the code does or who controls it.",
    "Old state needs a node that keeps it. Where the node refuses, the contract is shown as not read, which is not the same as unchanged.",
)


def code_hash(code: str) -> str | None:
    """keccak-256 of the code, the value Ethereum itself uses; None when there is no code."""
    body = code[2:]
    return None if not body else "0x" + keccak256(bytes.fromhex(body)).hex()


def delegation_target(code: str) -> str | None:
    """EIP-7702: an account whose code is 0xef0100 followed by an address runs that address's code."""
    c = code.lower()
    return "0x" + c[8:] if c.startswith("0xef0100") and len(c) == 48 else None


def _reason(exc: Exception) -> str:
    text = " ".join(str(exc).split())
    if any(marker in text.lower() for marker in NO_ARCHIVE):
        return "the node keeps no state for that block (it is not an archive node)"
    return text[:200] or type(exc).__name__


async def _code(adapter, address: str, at: str) -> str:
    code = await adapter.rpc("eth_getCode", [address, at], cache=False)
    if not isinstance(code, str) or not CODE_RE.fullmatch(code):
        raise SourceUnavailable("the node gave no readable code")
    return code.lower()


async def _slot(adapter, address: str, name: str, at: str) -> str | None:
    word = await adapter.rpc("eth_getStorageAt", [address, SLOTS[name], at], cache=False)
    if not isinstance(word, str) or not WORD_RE.fullmatch(word):
        raise SourceUnavailable("the node gave no readable storage slot")
    return slot_address(word)


async def version_at(adapter, address: str, at: str) -> dict:
    """The code at one address at one block, and where it forwards calls."""
    code = await _code(adapter, address, at)
    out = {"state": "read", "code_hash": code_hash(code), "code_bytes": (len(code) - 2) // 2, "kind": None,
           "implementation": None, "implementation_code_hash": None, "beacon": None, "notes": []}
    if out["code_hash"] is None:
        out["kind"] = "no code"
        return out
    target = delegation_target(code)
    if target:
        out.update(kind="EIP-7702 delegated account", implementation=target)
    elif (clone := minimal_proxy_target(code)):
        out.update(kind="EIP-1167 clone", implementation=clone)
    else:
        beacon = await _slot(adapter, address, "eip1967_beacon", at)
        if beacon:
            out.update(kind="EIP-1967 beacon proxy", beacon=beacon)
            try:
                out["implementation"] = slot_address(await adapter.rpc("eth_call", [{"to": beacon, "data": SEL_IMPLEMENTATION}, at], cache=False))
            except ChainError as exc:
                out["notes"].append(f"The beacon's implementation() could not be read: {_reason(exc)}")
        else:
            for name, kind in (("eip1967_implementation", "EIP-1967 proxy"), ("eip1822_proxiable", "EIP-1822 proxy"),
                               ("oz_legacy_implementation", "OpenZeppelin legacy proxy")):
                found = await _slot(adapter, address, name, at)
                if found:
                    out.update(kind=kind, implementation=found)
                    break
            else:
                out["kind"] = "contract"
    if out["implementation"]:
        out["implementation_code_hash"] = code_hash(await _code(adapter, out["implementation"], at))
        if out["implementation_code_hash"] is None:
            out["notes"].append("The address it forwards to had no code at this block.")
    return out


async def _side(adapter, address: str, at: str) -> dict:
    try:
        return await asyncio.wait_for(version_at(adapter, address, at), SECONDS)
    except asyncio.TimeoutError:
        return {"state": "not read", "reason": "the time limit was reached"}
    except (ChainError, ValueError) as exc:
        return {"state": "not read", "reason": _reason(exc)}


def compare(then: dict, now: dict, upgraded_in_tx: bool) -> tuple[bool | None, list[str]]:
    """Whether the code behind the address is the same now as before the transaction, and what differs."""
    if upgraded_in_tx:
        changes = ["This transaction itself emitted an Upgraded event from this address: the code behind it changed while it ran."]
    else:
        changes = []
    if then.get("state") != "read" or now.get("state") != "read":
        return None, changes + ["Not compared: one of the two states could not be read."]
    if then["code_hash"] is None and now["code_hash"] is not None:
        changes.append("There was no code here before this block; the code was put here in this block or later.")
    elif then["code_hash"] is not None and now["code_hash"] is None:
        changes.append("The code that was here has been removed since.")
    elif then["code_hash"] != now["code_hash"]:
        changes.append("The code at the address is different now.")
    if then["implementation"] != now["implementation"]:
        if then["implementation"] and now["implementation"]:
            changes.append(f"It forwarded calls to {then['implementation']} then and to {now['implementation']} now.")
        elif now["implementation"]:
            changes.append(f"It forwards calls to {now['implementation']} now; it did not forward them then.")
        else:
            changes.append(f"It forwarded calls to {then['implementation']} then; it does not forward them now.")
    elif then["implementation"] and then["implementation_code_hash"] != now["implementation_code_hash"]:
        changes.append("The code of the address it forwards to is different now.")
    same = not any(c for c in changes if not c.startswith("This transaction itself"))
    return same, changes


def _contracts(tx: dict, receipt: dict) -> list[dict]:
    found: dict[str, set] = {}

    def add(address, role):
        if isinstance(address, str) and ADDR_RE.fullmatch(address):
            found.setdefault(address.lower(), set()).add(role)
    add((tx or {}).get("to"), "called")
    add((receipt or {}).get("contractAddress"), "made by this transaction")
    for log in (receipt or {}).get("logs") or []:
        if isinstance(log, dict):
            add(log.get("address"), "emitted events")
    return [{"address": a, "roles": sorted(r)} for a, r in found.items()]


def _upgraded(receipt: dict) -> set[str]:
    out = set()
    for log in (receipt or {}).get("logs") or []:
        topics = log.get("topics") if isinstance(log, dict) else None
        if isinstance(topics, list) and topics and str(topics[0]).lower() in (UPGRADED, BEACON_UPGRADED) and isinstance(log.get("address"), str):
            out.add(log["address"].lower())
    return out


async def contract_versions(network: str, tx_hash: str, adapter=None) -> dict:
    adapter, tx_hash = adapter or smart_account._adapter(network), tx_hash.lower()
    tx, receipt = await asyncio.gather(adapter.rpc("eth_getTransactionByHash", [tx_hash]), adapter.rpc("eth_getTransactionReceipt", [tx_hash]))
    if not isinstance(tx, dict) and not isinstance(receipt, dict):
        raise NotFound("No public node knows this transaction")
    if any(isinstance(x, dict) and str(x.get(k)).lower() != tx_hash for x, k in ((tx, "hash"), (receipt, "transactionHash"))):
        raise SourceUnavailable("The node answered with another transaction")
    raw = (receipt or tx or {}).get("blockNumber")
    try:
        block = int(raw, 16) if isinstance(raw, str) else None
    except ValueError:
        block = None
    if block is None or block < 1:
        raise NotFound("The transaction is not in a block yet")
    every = _contracts(tx, receipt)
    chosen, upgraded = every[:MAX_CONTRACTS], _upgraded(receipt)
    gate = asyncio.Semaphore(PARALLEL)

    async def one(item):
        async with gate:
            then = await _side(adapter, item["address"], hex(block - 1))
            now = await _side(adapter, item["address"], "latest")
        same, changes = compare(then, now, item["address"] in upgraded)
        return {**item, "before_block": then, "latest": now, "same_now": same, "changes": changes}
    rows = await asyncio.gather(*(one(item) for item in chosen))
    return {"title": "Contract versions at the transaction", "report_version": VERSION, "network": network, "tx_hash": tx_hash,
            "block": block, "read_at_block": block - 1, "status": "failed" if str((receipt or {}).get("status")) == "0x0" else "succeeded" if receipt else "unknown",
            "contracts": rows, "contracts_found": len(every), "not_checked": [c["address"] for c in every[MAX_CONTRACTS:]],
            "summary": {"same": sum(r["same_now"] is True for r in rows), "changed": sum(r["same_now"] is False for r in rows),
                        "unknown": sum(r["same_now"] is None for r in rows), "changed_in_transaction": sorted(upgraded & {r["address"] for r in rows})},
            "source": adapter.source_name(), "retrieved_at": now_iso(), "limitations": list(LIMITS)}


@router.get("/{network}/{tx_hash}/contract-versions")
async def transaction_contract_versions(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"), tx_hash: str = Path(pattern=r"^0x[0-9a-fA-F]{64}$"),
                                        user=Depends(get_current_user)):
    from app.intel import governance
    result = await governance._metered(user, lambda: contract_versions(network, tx_hash))
    audit.record_standalone("transaction.contract_versions", actor=user, target_type="transaction", target_id=f"{network}:{result['tx_hash']}",
                            details={"contracts": len(result["contracts"]), **{k: result["summary"][k] for k in ("same", "changed", "unknown")}})
    return result
