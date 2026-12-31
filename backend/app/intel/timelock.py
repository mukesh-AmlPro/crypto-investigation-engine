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


# ---------------------------------------------------------------- S5.12.04: every operation of one timelock still waiting
MAX_PENDING = 30
PENDING_NOTE = ("Built from the timelock's own planned, carried-out and cancelled events, then each waiting operation is checked with the "
                "contract. An operation planned in a way that writes no event is not listed. A waiting operation is not proof of misuse.")


async def pending(network: str, address: str, adapter=None) -> dict:
    """Operations of one timelock that were planned and not yet carried out or cancelled, newest first."""
    from app.chains.base import SourceUnavailable
    from app.intel import governance, safe_signers  # governance imports this module
    adapter, address, latest = await governance._contract(network, address, adapter)
    read = await safe_signers._read(adapter, address, 0, latest, tuple(OZ) + tuple(COMPOUND))
    if read["from"] is None:
        raise SourceUnavailable(f"The timelock events could not be read, so its waiting operations are unknown. {read['error'] or ''}".strip())
    ops, unreadable = {}, 0
    def number(value) -> int:
        text = str(value or "0")
        try:
            return int(text, 16) if text.startswith("0x") else int(text)
        except ValueError:
            return 0
    ordered = sorted((log for log in read["logs"] if isinstance(log, dict)),
                     key=lambda log: (number(log.get("blockNumber")), number(log.get("logIndex"))))
    for log in ordered:
        if str(log.get("address") or "").lower() != address:
            continue
        try:
            step = decode(log)
        except (ValueError, TypeError, IndexError, OverflowError):
            unreadable += 1
            continue
        if not step:
            continue
        entry = ops.setdefault((step["operation"], step["style"]), {"operation": step["operation"], "style": step["style"], "calls": [],
                                                                     "last": None, "planned_tx": None, "planned_block": None})
        if step["step"] == "planned":
            if entry["last"] != "planned":
                entry["calls"] = []
            entry.update(last="planned", planned_tx=str(log.get("transactionHash") or "").lower() or None,
                         planned_block=number(log.get("blockNumber")))
            entry["calls"].append({k: step.get(k) for k in ("target", "value_wei", "selector", "function", "arguments", "arguments_cut",
                                                            "delay_seconds", "earliest_at")})
        else:
            entry["last"] = step["step"]
    waiting = sorted((e for e in ops.values() if e["last"] == "planned"), key=lambda e: e["planned_block"], reverse=True)
    shown = waiting[:MAX_PENDING]
    states = await asyncio.gather(*(_state(adapter, address, e["operation"], e["style"]) for e in shown))
    items = [{**{k: e[k] for k in ("operation", "style", "planned_tx", "planned_block")}, "calls": e["calls"][:MAX_STEPS],
              "calls_omitted": max(0, len(e["calls"]) - MAX_STEPS), **state} for e, state in zip(shown, states)]
    notes = []
    if read["from"]:
        notes.append(f"Only blocks from {read['from']} on were read; operations planned earlier are missing.")
    if read.get("error"):
        notes.append(str(read["error"])[:200])
    if unreadable:
        notes.append(f"{unreadable} timelock event(s) could not be read.")
    if len(waiting) > MAX_PENDING:
        notes.append(f"Only the newest {MAX_PENDING} of {len(waiting)} waiting operations are shown.")
    disagree = [i for i in items if i["confirmed"] and not i["state_now"].startswith("waiting")]
    if disagree:
        notes.append(f"For {len(disagree)} operation(s) the contract no longer reports them as waiting; the events and the contract disagree.")
    return {"network": network, "contract": address, "items": items, "waiting_count": len(waiting), "operations_seen": len(ops),
            "complete": not read["from"] and not read.get("error") and not unreadable and len(waiting) <= MAX_PENDING,
            "read_from_block": read["from"], "source": read["source"], "notes": notes, "note": PENDING_NOTE + " " + NOTE}
