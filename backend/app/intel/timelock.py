"""Timelock steps in a transaction: planned, carried out or cancelled (roadmap S5.12.04). Read only.

A timelock makes a contract change wait. Two common forms are read from the receipt: OpenZeppelin TimelockController and Compound
Timelock. Any contract can emit these events, so each one is also asked for its delay and for the present state of the operation.
"""
import asyncio
import re

from app.chains.abi import function_selector, keccak256
from app.chains.base import ChainError, ts_iso


def _topic(signature: str) -> str:
    return "0x" + keccak256(signature.encode()).hex()


_OLD = "(bytes32,address,uint256,string,bytes,uint256)"
OZ = {_topic("CallScheduled(bytes32,uint256,address,uint256,bytes,bytes32,uint256)"): "planned",
      _topic("CallExecuted(bytes32,uint256,address,uint256,bytes)"): "carried out", _topic("Cancelled(bytes32)"): "cancelled"}
COMPOUND = {_topic("QueueTransaction" + _OLD): "planned", _topic("ExecuteTransaction" + _OLD): "carried out",
            _topic("CancelTransaction" + _OLD): "cancelled"}
MAX_STEPS = 20
NAMES = {function_selector(s): s for s in (
    "transferOwnership(address)", "acceptOwnership()", "renounceOwnership()", "upgradeTo(address)", "upgradeToAndCall(address,bytes)",
    "upgrade(address,address)", "upgradeAndCall(address,address,bytes)", "changeAdmin(address)", "grantRole(bytes32,address)",
    "revokeRole(bytes32,address)", "pause()", "unpause()", "mint(address,uint256)", "transfer(address,uint256)", "approve(address,uint256)",
    "updateDelay(uint256)", "setDelay(uint256)", "setPendingAdmin(address)", "acceptAdmin()", "_setPendingAdmin(address)",
    "_acceptAdmin()", "setOwner(address)", "changeProxyAdmin(address,address)", "setImplementation(address)", "_setImplementation(address)",
    "transferFrom(address,address,uint256)", "safeTransferFrom(address,address,uint256)", "increaseAllowance(address,uint256)",
    "setVotingPeriod(uint256)", "setVotingPeriod(uint32)", "setVotingDelay(uint256)", "setVotingDelay(uint48)", "setProposalThreshold(uint256)",
    "updateQuorumNumerator(uint256)", "updateTimelock(address)", "_setVotingPeriod(uint256)", "_setVotingDelay(uint256)",
    "_setProposalThreshold(uint256)")}
NOTE = ("A timelock shows what was planned and when it may run. It does not show whether the change is good or who is behind it. "
        "Function names come from a short list of known functions; others show only their identifier.")


def _dynamic(raw: bytes, offset: int) -> bytes:
    size = int.from_bytes(raw[offset:offset + 32], "big")
    if offset + 32 > len(raw) or offset + 32 + size > len(raw):
        raise ValueError("cut short")
    return raw[offset + 32:offset + 32 + size]


def _call(data: bytes) -> dict:
    selector = "0x" + data[:4].hex() if len(data) >= 4 else None
    return {"selector": selector, "function": NAMES.get(selector), "arguments": "0x" + data[4:].hex()[:512], "arguments_cut": len(data) > 260}


def decode(log: dict) -> dict | None:
    topics = log.get("topics") or []
    kind = str(topics[0]).lower() if topics else ""
    if kind not in OZ and kind not in COMPOUND:
        return None
    raw = bytes.fromhex(str(log.get("data") or "0x")[2:])
    contract = str(log.get("address") or "").lower()
    if len(topics) < 2 or not re.fullmatch(r"0x[0-9a-fA-F]{64}", str(topics[1])) or not re.fullmatch(r"0x[0-9a-f]{40}", contract):
        raise ValueError("not a timelock event")
    out = {"contract": contract, "operation": str(topics[1]).lower(), "step": (OZ.get(kind) or COMPOUND.get(kind)),
           "style": "OpenZeppelin TimelockController" if kind in OZ else "Compound Timelock", "target": None, "value_wei": None}

    def word(i):
        if len(raw) < 32 * (i + 1):
            raise ValueError("cut short")
        return raw[32 * i:32 * (i + 1)]
    if kind in COMPOUND:
        signature = _dynamic(raw, int.from_bytes(word(1), "big")).decode("utf-8")
        data = _dynamic(raw, int.from_bytes(word(2), "big"))
        call = _call(bytes.fromhex(function_selector(signature)[2:]) + data) if signature else _call(data)
        eta = int.from_bytes(word(3), "big")
        return {**out, "target": "0x" + topics[2][-40:].lower(), "value_wei": str(int.from_bytes(word(0), "big")), **call,
                "function": signature[:200] or call["function"], "earliest_at": ts_iso(eta) if 0 < eta < 1 << 34 else None}
    if out["step"] == "cancelled":
        return out
    out.update(target="0x" + word(0)[12:].hex(), value_wei=str(int.from_bytes(word(1), "big")), **_call(_dynamic(raw, int.from_bytes(word(2), "big"))))
    if out["step"] == "planned":
        out["delay_seconds"] = int.from_bytes(word(4), "big")
    return out


async def _state(adapter, contract: str, operation: str, style: str) -> dict:
    """What the contract says now. "unknown" when it does not answer like a timelock."""
    async def ask(signature, argument=""):
        value = await adapter.rpc("eth_call", [{"to": contract, "data": function_selector(signature) + argument}, "latest"])
        if not re.fullmatch(r"0x[0-9a-fA-F]{64}", str(value)):
            raise ValueError("no answer")
        return int(value, 16)
    oz = style.startswith("OpenZeppelin")
    try:
        delay, now = await asyncio.gather(ask("getMinDelay()" if oz else "delay()"),
                                          ask("getTimestamp(bytes32)" if oz else "queuedTransactions(bytes32)", operation[2:]))
    except (ChainError, ValueError):
        return {"confirmed": False, "state_now": "unknown", "minimum_delay_seconds": None, "ready_at": None}
    state = ("not planned (cancelled, or never planned)", "carried out", "waiting or ready")[min(now, 2)] if oz else \
        "waiting or ready" if now else "not in the queue (carried out, cancelled or never planned)"
    return {"confirmed": True, "state_now": state, "minimum_delay_seconds": delay, "ready_at": ts_iso(now) if oz and 1 < now < 1 << 34 else None}


async def steps(adapter, receipt: dict) -> dict | None:
    """None when the transaction has no timelock event."""
    found, unreadable = [], 0
    for log in receipt.get("logs") or []:
        try:
            step = decode(log) if isinstance(log, dict) else None
        except (ValueError, TypeError, IndexError, OverflowError):
            unreadable += 1
            continue
        if step:
            found.append(step)
    if not found and not unreadable:
        return None
    keys = list(dict.fromkeys((s["contract"], s["operation"], s["style"]) for s in found[:MAX_STEPS]))
    states = dict(zip(keys, await asyncio.gather(*(_state(adapter, *k) for k in keys))))
    return {"items": [{**s, **states[(s["contract"], s["operation"], s["style"])]} for s in found[:MAX_STEPS]],
            "omitted": max(0, len(found) - MAX_STEPS), "unreadable": unreadable, "note": NOTE}
