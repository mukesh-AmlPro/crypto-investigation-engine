"""Smart account and signature forensics (roadmap S4.13). Read only; nothing is signed or broadcast.

EIP-7702 (eips.ethereum.org/EIPS/eip-7702): a type 0x04 transaction carries authorizations
[chain_id, address, nonce, y_parity, r, s]; the signer (authority) is recovered from keccak(0x05 || rlp of the first
three); a delegated account's code is exactly 0xef0100 || address. ERC-4337: the roles in a bundle are separated; what each
operation did, who paid and which transfers were signed by one and sent by another is in app.intel.sponsored (S2.14).
"""
from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter, Depends, HTTPException, Path

from app.auth import get_current_user
from app.chains import secp256k1
from app.chains.abi import function_selector, keccak256
from app.chains.base import ChainError, now_iso
from app.chains.evm import EVMChain
from app.chains.evm_config import EVM_CONFIG
from app.chains.registry import ORDER
from app.db import connect

router = APIRouter(prefix="/intel/smart-account", tags=["Smart accounts"])
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
ZERO = "0x" + "0" * 40
MAX_AUTHORIZATIONS = 64      # recovered per transaction
MAX_BLOCK_RECOVERIES = 256   # other authorizations in the same block, checked before saying one took effect
MAX_HISTORY_LOOKUPS = 10
PLAIN = "A normal wallet whose transactions run this contract's code. The wallet's own key still controls it."


def _adapter(network: str) -> EVMChain:
    if network not in EVM_CONFIG or network not in ORDER:
        raise ValueError("Smart account checks are available for enabled EVM networks")
    return EVMChain(network)


def supported(network: str) -> bool:
    return network in EVM_CONFIG and network in ORDER


# ---------------------------------------------------------------- delegation now
def parse_code(code) -> tuple[str, str | None]:
    """(state, delegate): none, delegated, contract or unknown, from an eth_getCode answer."""
    if not isinstance(code, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", code):
        return "unknown", None
    code = code.lower()
    if code == "0x":
        return "none", None
    if len(code) == 48 and code.startswith("0xef0100"):
        return "delegated", "0x" + code[8:]
    return "contract", None


def delegate_facts(network: str, delegate: str, tenant_id: str) -> dict:
    """Stored labels and the sanctions list for a delegate contract."""
    from app.intel import sanctions
    from app.intel.labels import labels_for
    from app.intel.watch_targets import RISKY_CATEGORIES
    with connect() as db:
        labels = labels_for(db, network, [delegate], tenant_id).get(delegate, [])
        screen = sanctions.screen_address(db, network, delegate)
    bad = [l for l in labels if l.get("category") in RISKY_CATEGORIES]
    listed = bool(screen["confirmed"] or screen["potential"])
    reasons = [f"Labelled {l['category']}: {l['label']} ({l['source']})" for l in bad]
    if listed:
        reasons.append("Sanctions list: " + screen["classification"])
    return {"labels": [{k: l.get(k) for k in ("label", "category", "classification", "source", "source_url")} for l in labels],
            "sanctions": screen["classification"], "warning": reasons}


async def delegation(network: str, address: str, tenant_id: str = "default", adapter: EVMChain | None = None) -> dict:
    if not ADDRESS_RE.fullmatch(address or ""):
        raise ValueError("Enter an EVM address")
    adapter = adapter or _adapter(network)
    address, error = address.lower(), None
    try:
        code = await adapter.rpc("eth_getCode", [address, "latest"], cache=False)
    except ChainError as exc:
        code, error = None, " ".join(str(exc).split())[:200]
    state, delegate = parse_code(code)
    out = {"network": network, "address": address, "state": state, "delegate": delegate, "error": error,
           "checked_at": now_iso(), "source": adapter.source_name(),
           "note": {"delegated": PLAIN, "none": "No delegation now. This does not show whether there was one before.",
                    "contract": "This address is a contract, not a wallet with a delegation.",
                    "unknown": "The account code could not be read, so delegation is unknown."}[state]}
    if delegate:
        out.update(delegate_facts(network, delegate, tenant_id))
    return out


# ---------------------------------------------------------------- authorizations
def _rlp_bytes(raw: bytes) -> bytes:
    if len(raw) == 1 and raw[0] < 0x80:
        return raw
    return bytes([0x80 + len(raw)]) + raw  # every field here is under 56 bytes


def authorization_digest(chain_id: int, address: str, nonce: int) -> bytes:
    number = lambda n: n.to_bytes((n.bit_length() + 7) // 8, "big")
    payload = b"".join(map(_rlp_bytes, (number(chain_id), bytes.fromhex(address[2:]), number(nonce))))
    head = bytes([0xc0 + len(payload)]) if len(payload) < 56 else bytes([0xf8, len(payload)])
    return keccak256(b"\x05" + head + payload)


def read_authorization(item) -> dict:
    """One entry of a transaction's authorizationList: its fields and recovered signer, or why it is not valid."""
    def number(value, bits):
        if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,64}", value) or int(value, 16) >= 1 << bits:
            raise ValueError
        return int(value, 16)
    try:
        chain_id, nonce = number(item["chainId"], 256), number(item["nonce"], 64)
        parity = number(item["yParity"] if "yParity" in item else item["v"], 8)
        r, s = number(item["r"], 256), number(item["s"], 256)
        delegate = item["address"]
        if not isinstance(delegate, str) or not ADDRESS_RE.fullmatch(delegate):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return {"valid": False, "problem": "malformed authorization", "authority": None, "delegate": None,
                "chain_id": None, "nonce": None}
    delegate = delegate.lower()
    out = {"valid": False, "problem": "invalid signature", "authority": None, "delegate": delegate,
           "chain_id": str(chain_id), "nonce": str(nonce)}
    if s <= secp256k1.N // 2:  # the EIP rejects the high-s twin of a signature
        authority = secp256k1.recover_address(authorization_digest(chain_id, delegate, nonce), parity, r, s)
        if authority:
            out.update(valid=True, problem=None, authority=authority)
    return out


async def _others_in_block(adapter, block: str, tx_hash: str) -> set | None:
    """(authority, delegate) pairs signed in the block's other transactions; None when that cannot be checked."""
    data = await adapter.rpc("eth_getBlockByNumber", [block, True])
    txs = data.get("transactions") if isinstance(data, dict) else None
    if not isinstance(txs, list) or not all(isinstance(t, dict) for t in txs):
        return None
    items = [a for t in txs if str(t.get("hash") or "").lower() != tx_hash for a in (t.get("authorizationList") or [])]
    if len(items) > MAX_BLOCK_RECOVERIES:
        return None
    read = await asyncio.to_thread(lambda: [read_authorization(a) for a in items])
    return {(a["authority"], a["delegate"]) for a in read if a["valid"]}


async def _effect(adapter, auth: dict, block: int, twins: int, others: set | None) -> tuple[str, str]:
    """Did a valid authorization take effect? Only what the chain state shows conclusively."""
    authority, delegate, nonce = auth["authority"], auth["delegate"], int(auth["nonce"])
    try:
        before_count, after_count = [int(await adapter.rpc("eth_getTransactionCount", [authority, hex(b)]), 16)
                                     for b in (block - 1, block)]
        if nonce < before_count:
            return "skipped", "Its nonce had already been used before this block."
        if nonce >= after_count:
            return "skipped", "The signer's nonce did not reach it in this block."
        before, after = [await adapter.rpc("eth_getCode", [authority, hex(b)]) for b in (block - 1, block)]
    except (ChainError, TypeError, ValueError):
        return "not confirmed", "The signer's state at that block could not be read (older state is often not kept)."
    if parse_code(before)[0] == "unknown" or parse_code(after)[0] == "unknown":
        return "not confirmed", "The signer's code at that block could not be read."
    expected = "0x" if delegate == ZERO else "0xef0100" + delegate[2:]
    alone = twins == 1 and others is not None and (authority, delegate) not in others
    if alone and after.lower() == expected and before.lower() != expected:
        return "took effect", "The signer's code changed to match it in this block."
    return "not confirmed", "The signer's code before and after this block does not show which signature set it."


async def authorizations(adapter, tx: dict) -> dict:
    items = tx.get("authorizationList")
    if not isinstance(items, list):
        return {"items": [], "error": "The node did not return this transaction's authorizations.", "truncated": False}
    read = await asyncio.to_thread(lambda: [read_authorization(a) for a in items[:MAX_AUTHORIZATIONS]])
    block = int(tx["blockNumber"], 16) if tx.get("blockNumber") else None
    others = None
    if block and any(a["valid"] for a in read):
        try:
            others = await _others_in_block(adapter, hex(block), str(tx.get("hash") or "").lower())
        except ChainError:
            others = None
    chain = str(adapter.chain_id)
    for a in read:
        if not a["valid"]:
            a["effect"], a["basis"] = "skipped", "The chain ignores an authorization that is not validly signed."
        elif a["chain_id"] not in ("0", chain):
            a["effect"], a["basis"] = "skipped", f"It was signed for chain {a['chain_id']}, not this one ({chain})."
        elif block is None:
            a["effect"], a["basis"] = "not confirmed", "The transaction is not in a block yet."
        else:
            twins = sum(1 for b in read if (b["authority"], b["delegate"]) == (a["authority"], a["delegate"]))
            a["effect"], a["basis"] = await _effect(adapter, a, block, twins, others)
        a["clears"] = a["delegate"] == ZERO
        a["sponsored"] = a["authority"] != str(tx.get("from") or "").lower() if a["valid"] and tx.get("from") else None  # somebody else paid for it
    return {"items": read, "error": None, "truncated": len(items) > MAX_AUTHORIZATIONS}


# ---------------------------------------------------------------- ERC-4337 roles
ENTRY_POINTS = {"0x5ff137d4b0fdcd49dca30c7cf57e578a026d2789": "v0.6",
                "0x0000000071727de22e5e9d8baf0edac6f37da032": "v0.7",
                "0x4337084d9e255ff0702461cf8895ce9e3b5ff108": "v0.8",  # both answer eip712Domain() with "ERC4337", version 1 (read on Ethereum, 2026-12-25)
                "0x433709009b8330fda32311df1c2afa402ed8d009": "v0.9"}
_OPS = {"v0.6": "(address,uint256,bytes,bytes,uint256,uint256,uint256,uint256,uint256,bytes,bytes)",
        "v0.7": "(address,uint256,bytes,bytes,bytes32,uint256,bytes32,bytes,bytes)"}
_OPS["v0.8"] = _OPS["v0.9"] = _OPS["v0.7"]
HANDLE_OPS = {version: {function_selector(f"handleOps({op}[],address)"),
                        function_selector(f"handleAggregatedOps(({op}[],address,bytes)[],address)")}
              for version, op in _OPS.items()}
USER_OP_TOPIC = "0x" + keccak256(b"UserOperationEvent(bytes32,address,address,uint256,bool,uint256,uint256)").hex()


def beneficiary_from(tx: dict, entry_point: str) -> str | None:
    """The beneficiary argument of a direct handleOps call to this known EntryPoint."""
    data = str(tx.get("input") or "").lower()
    if str(tx.get("to") or "").lower() != entry_point or data[:10] not in HANDLE_OPS.get(ENTRY_POINTS.get(entry_point), ()):
        return None
    word = data[74:138]  # second argument: after the selector and the array offset
    return "0x" + word[24:] if re.fullmatch("0{24}[0-9a-f]{40}", word) else None


async def user_operations(adapter, tx: dict, receipt: dict, places: list | None = None) -> list[dict]:
    from app.intel.defi import MAX_LOGS, decode_log
    out, code = [], {}
    for place, log in enumerate((receipt.get("logs") or [])[:MAX_LOGS]):
        if not isinstance(log, dict) or str((log.get("topics") or [""])[0]).lower() != USER_OP_TOPIC:
            continue
        event = decode_log(log)
        if not event:
            continue
        emitter, f = event["contract"], event["fields"]
        version = ENTRY_POINTS.get(emitter)
        if version and emitter not in code:
            try:
                code[emitter] = parse_code(await adapter.rpc("eth_getCode", [emitter, "latest"]))[0] == "contract"
            except ChainError:
                code[emitter] = False
        verified = bool(version and code.get(emitter))
        out.append({"entry_point": emitter, "entry_point_version": version if verified else None, "verified": verified,
                    "account": f["sender"], "paymaster": f["paymaster"] if int(f["paymaster"], 16) else None,
                    "bundler": str(tx.get("from") or "").lower() or None,
                    "beneficiary": beneficiary_from(tx, emitter) if verified else None,
                    "success": f["success"], "user_op_hash": f["user_op_hash"], "gas_cost_wei": f["actual_gas_cost"]})
        if places is not None:
            places.append((place, out[-1]))
    return out


async def transaction_view(network: str, tx_hash: str, adapter: EVMChain | None = None, tenant_id: str = "default") -> dict:
    if not HASH_RE.fullmatch(tx_hash or ""):
        raise ValueError("Enter a transaction hash")
    adapter = adapter or _adapter(network)
    tx = await adapter.rpc("eth_getTransactionByHash", [tx_hash.lower()])
    if not isinstance(tx, dict):
        raise ChainError("The node did not return this transaction")
    try:
        receipt = await adapter.rpc("eth_getTransactionReceipt", [tx_hash.lower()])
    except ChainError:
        receipt = None
    from app.intel import sponsored, timelock
    is_7702, places = str(tx.get("type") or "").lower() == "0x4", []
    operations = await user_operations(adapter, tx, receipt, places) if isinstance(receipt, dict) else None
    return {"network": network, "tx_hash": tx_hash.lower(), "paid_by": str(tx.get("from") or "").lower() or None,
            "authorizations": await authorizations(adapter, tx) if is_7702 else None,
            "user_operations": operations,
            "sponsored": await sponsored.explain(adapter, network, tx, receipt, places, tenant_id) if isinstance(receipt, dict) else None,
            "timelock": await timelock.steps(adapter, receipt) if isinstance(receipt, dict) else None,
            "retrieved_at": now_iso(), "source": adapter.source_name()}


# ---------------------------------------------------------------- history
async def history(network: str, address: str, adapter: EVMChain | None = None) -> dict:
    """Authorizations signed by this address in the type 4 transactions the explorer lists for it (one page)."""
    if not ADDRESS_RE.fullmatch(address or ""):
        raise ValueError("Enter an EVM address")
    adapter = adapter or _adapter(network)
    address = address.lower()
    out = {"network": network, "address": address, "available": False, "items": [], "retrieved_at": now_iso()}
    base = next((url for kind, url in adapter.history_candidates() if kind == "blockscout"), None)
    if not base:
        return {**out, "note": "Delegation history is not available: this network's explorer does not list it."}
    try:
        key = {"apikey": adapter.blockscout_key} if "api.blockscout.com" in base else None
        page = await adapter.request("GET", f"{base}/addresses/{address}/transactions", params=key,
                                     not_found_ok=True, source="Blockscout") or {}
    except ChainError:
        return {**out, "note": "Delegation history is not available: the explorer did not answer."}
    rows = [t for t in page.get("items") or [] if isinstance(t, dict)]
    if rows and not any("type" in t for t in rows):
        return {**out, "note": "Delegation history is not available: the explorer does not say which transactions set one."}
    wanted = [t.get("hash") for t in rows if str(t.get("type")) == "4" and HASH_RE.fullmatch(str(t.get("hash") or ""))]
    unread = max(0, len(wanted) - MAX_HISTORY_LOOKUPS)
    items = []
    for tx_hash in wanted[:MAX_HISTORY_LOOKUPS]:
        try:
            tx = await adapter.rpc("eth_getTransactionByHash", [tx_hash])
        except ChainError:
            tx = None
        if not isinstance(tx, dict) or not isinstance(tx.get("authorizationList"), list):
            unread += 1
            continue
        for a in (read_authorization(x) for x in tx["authorizationList"][:MAX_AUTHORIZATIONS]):
            if a["valid"] and a["authority"] == address:
                items.append({"tx_hash": tx_hash.lower(), "block": int(tx.get("blockNumber") or "0x0", 16) or None,
                              "delegate": a["delegate"], "clears": a["delegate"] == ZERO,
                              "chain_id": a["chain_id"], "nonce": a["nonce"]})
    note = ("Not a complete history: only the newest page of transactions the explorer lists for this address was "
            "read. Authorizations sent in other people's transactions are usually not listed.")
    if unread:
        note += f" {unread} type 4 transaction(s) were not read."
    return {**out, "available": True, "items": items, "note": note, "source": "Blockscout"}


async def _answer(run):
    try:
        return await run
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ChainError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


NET = Path(..., pattern=r"^[a-z0-9-]{2,40}$")


@router.get("/{network}/address/{address}/delegation")
async def address_delegation(network: str = NET, address: str = Path(..., min_length=42, max_length=42),
                             user=Depends(get_current_user)):
    return await _answer(delegation(network, address, user.get("tenant_id", "default")))


@router.get("/{network}/address/{address}/history")
async def address_delegation_history(network: str = NET, address: str = Path(..., min_length=42, max_length=42),
                                     user=Depends(get_current_user)):
    return await _answer(history(network, address))


@router.get("/{network}/tx/{tx_hash}")
async def smart_transaction(network: str = NET, tx_hash: str = Path(..., min_length=66, max_length=66),
                            user=Depends(get_current_user)):
    return await _answer(transaction_view(network, tx_hash, tenant_id=user.get("tenant_id", "default")))
