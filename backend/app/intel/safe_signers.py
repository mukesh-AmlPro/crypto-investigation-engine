"""Signer history of a Safe from its own events (roadmap S5.12.03). Read only, existing providers only.

SafeSetup, AddedOwner, RemovedOwner and ChangedThreshold are read with their block and transaction. An explorer API gives the
full history where one answers. Otherwise a public node gives the newest MAX_WINDOWS x 9,999 blocks at most, and often
fewer. Blocks that were not read are reported as unknown: a list with no change in it never means "no change" for them.

The signers after each change are worked out backwards from getOwners() at the newest block, so an event that is missing
inside the range shows up as a contradiction. Safe contracts before version 1.3.0 do not record their setup.
"""
import asyncio
import re
import time

from app.chains.abi import function_selector
from app.chains.base import ChainError, now_iso, ts_iso
from app.intel.approvals import explorer_apis, fetch_logs
from app.intel.contract_control import MAX_WINDOWS, _block_time, _latest, _log_base, _logs, _windows, topic
from app.intel.contract_forensics import RPC_LOG_WINDOW, _number, _word_address

SETUP = topic("SafeSetup(address,address[],uint256,address,address)")
SIGNER_EVENTS = {SETUP: "setup", topic("AddedOwner(address)"): "owner_added", topic("RemovedOwner(address)"): "owner_removed",
                 topic("ChangedThreshold(uint256)"): "threshold_changed"}
GET_OWNERS, GET_THRESHOLD = function_selector("getOwners()"), function_selector("getThreshold()")
MAX_SHOWN, MAX_TIMES = 200, 20
RETRY_SECONDS = 1
READ_SECONDS = 30  # a person is waiting; blocks not reached in this time are reported as not read
HASH = re.compile(r"0x[0-9a-fA-F]{64}")
NOTE = ("An owner is an address, not an identified person. Modules can move funds without the owners, and are not part of "
        "this history.")


def _words(data) -> list[str]:
    text = str(data or "").removeprefix("0x")
    return ["0x" + text[i:i + 64] for i in range(0, len(text) - 63, 64)]


def _address_list(words: list[str], position: int) -> list[str] | None:
    """The address[] argument whose offset is the word at ``position``. None when it does not fit its data."""
    offset = _number(words[position]) if position < len(words) else None
    if offset is None or offset % 32 or offset // 32 >= len(words):
        return None
    start = offset // 32 + 1
    size = _number(words[start - 1])
    if size is None or size > len(words) - start:
        return None
    found = [_word_address(w) for w in words[start:start + size]]
    return None if None in found else found


def decode_signer_event(log, address: str, start: int, end: int) -> dict | None:
    """One signer event, or None when the record is malformed, out of range or from another contract."""
    if isinstance(log, dict) and isinstance(log.get("topics"), list):  # explorers pad the topic list with null
        log = {**log, "topics": [t for t in log["topics"] if t]}
    base = _log_base(log, {address}, start, end)
    kind = SIGNER_EVENTS.get(base["topics"][0]) if base else None
    if not kind:
        return None
    # AddedOwner and RemovedOwner carry the owner in data before version 1.4 and as a topic since then.
    words = base["topics"][1:] + _words(base["data"])
    try:
        stamp = _number(log.get("timeStamp") or log.get("blockTimestamp") or "")
        when = ts_iso(stamp) if stamp else None
    except (ValueError, OverflowError, OSError):
        when = None
    out = {"event": kind, "block": base["block"], "log_index": base["log_index"], "tx_hash": base["tx_hash"], "timestamp": when}
    if kind == "setup":
        data = _words(base["data"])
        owners, threshold = _address_list(data, 0), _number(data[1]) if len(data) > 1 else None
        return {**out, "owners": owners, "threshold": threshold} if owners and threshold else None
    if not words:
        return None
    if kind == "threshold_changed":
        return {**out, "threshold": _number(words[0])}
    owner = _word_address(words[0])
    return {**out, "owner": owner} if owner else None


async def _current(adapter, address: str, block: int) -> tuple[list[str] | None, int | None]:
    async def call(selector):
        try:
            return _words(await adapter.rpc("eth_call", [{"to": address, "data": selector}, hex(block)], cache=False))
        except ChainError:
            return []
    owners, threshold = _address_list(await call(GET_OWNERS), 0), await call(GET_THRESHOLD)
    return owners or None, (_number(threshold[0]) or None) if threshold else None


async def _creation(service, adapter, safe: str) -> dict:
    """Creation block and setup event, from the transaction that the Safe Transaction Service names. Empty when not known."""
    try:
        record = await service.creation(safe)
        tx = str((record or {}).get("transactionHash") or "")
        if not HASH.fullmatch(tx):
            return {}
        receipt = await adapter.rpc("eth_getTransactionReceipt", [tx])
        block, logs = _number(receipt.get("blockNumber")), receipt.get("logs")
    except (ChainError, AttributeError):
        return {}
    if block is None or not isinstance(logs, list):
        return {}
    # Only a receipt that shows this address at work counts as its creation: the service's word alone would hide earlier blocks.
    own = [log for log in logs if isinstance(log, dict) and str(log.get("address") or "").lower() == safe.lower()]
    named = safe.lower()[2:] in str(logs).lower()
    if not own and not named:
        return {}
    events = [decode_signer_event(log, safe.lower(), block, block) for log in own]
    return {"block": block, "tx_hash": tx.lower(), "setup": next((e for e in events if e and e["event"] == "setup"), None)}


async def _read(adapter, address: str, first: int, latest: int, events=tuple(SIGNER_EVENTS), explorer: bool = True) -> dict:
    """Events of one contract (signer events unless others are named) and the oldest block read (None when nothing was read)."""
    logs, errors = [], None
    if explorer and explorer_apis(adapter):
        try:
            for topic0 in events:
                rows, found = await fetch_logs(adapter, topic0, address=address, window=RPC_LOG_WINDOW)
                if found["window"] != "full history" or not found["complete"]:
                    logs = None  # refused, or cut at the provider's maximum: read known block ranges instead
                    break
                logs += rows
            if logs is not None:
                return {"logs": logs, "from": 0, "source": found["source"], "error": None}
        except ChainError:
            pass
    logs, read_from = [], None
    deadline = time.monotonic() + READ_SECONDS
    for start, end in _windows(first, latest, MAX_WINDOWS):
        if read_from is not None and time.monotonic() > deadline:
            errors = f"not asked for older blocks: the {READ_SECONDS} second limit was reached"
            break
        try:
            try:
                logs += await _logs(adapter, address, [list(events)], start, end)
            except ChainError:
                if read_from is not None:
                    raise
                await asyncio.sleep(RETRY_SECONDS)  # nodes behind one address differ by a block or two: "beyond current head" (seen live, Arbitrum)
                logs += await _logs(adapter, address, [list(events)], start, end)
        except (ChainError, ValueError) as exc:
            errors = " ".join(str(exc).split())[:200]
            break
        read_from = start
    return {"logs": logs, "from": read_from, "source": f"{adapter.name} JSON-RPC", "error": errors}


def walk_back(events: list[dict], owners: list[str] | None, threshold: int | None) -> tuple[list[dict], dict, bool]:
    """(transactions oldest first with the signers after each, state before the first one, contradiction found)."""
    groups = []
    for e in events:
        if not groups or groups[-1]["tx_hash"] != e["tx_hash"]:
            groups.append({k: e[k] for k in ("block", "tx_hash", "timestamp")} | {"events": []})
        groups[-1]["events"].append({k: v for k, v in e.items() if k in ("event", "owner", "owners", "threshold")})
    held, conflict = set(owners) if owners else None, False
    for group in reversed(groups):
        group["owners_after"] = sorted(held) if held is not None else None
        for e in reversed(group["events"]):
            if held is None:
                break
            if e["event"] == "owner_added":
                conflict |= e["owner"] not in held
                held.discard(e["owner"])
            elif e["event"] == "owner_removed":
                conflict |= e["owner"] in held
                held.add(e["owner"])
            elif e["event"] == "setup":
                conflict |= set(e["owners"]) != held
                held = None
            if conflict:
                held = None
    # Before the first threshold event the threshold is only known when nothing changed it in the whole range.
    level = None if any("threshold" in e for g in groups for e in g["events"]) else threshold
    before = {"owners": sorted(held) if held is not None else None, "threshold": level}
    for group in groups:
        for e in group["events"]:
            level = e.get("threshold", level)
        group["threshold_after"] = level
    if threshold is not None and level is not None and level != threshold:
        conflict = True
    if conflict:
        before = {"owners": None, "threshold": None}
        for group in groups:
            group["owners_after"] = group["threshold_after"] = None
    return groups, before, conflict


async def history(adapter, service, safe: str) -> dict | None:
    """The signer history of one Safe, or None when there is no contract at the address."""
    address = safe.lower()
    latest = await _latest(adapter)
    code = await adapter.rpc("eth_getCode", [address, hex(latest)], cache=False)
    if code in (None, "", "0x", "0x0"):
        return None
    owners, threshold = await _current(adapter, address, latest)
    created = await _creation(service, adapter, safe)
    first = created.get("block") or 0
    read = await _read(adapter, address, first, latest)
    start = read["from"]
    decoded = [decode_signer_event(log, address, start, latest) for log in read["logs"]] if start is not None else []
    events = sorted({(e["block"], e["log_index"]): e for e in decoded if e}.values(), key=lambda e: (e["block"], e["log_index"]))
    changes, before, conflict = walk_back(events, owners, threshold)
    malformed = decoded.count(None)

    unread = [] if start is not None and start <= first else [
        {"from_block": first, "to_block": latest if start is None else start - 1, "status": "unknown"}]
    setup, notes = created.get("setup"), []
    if owners is None or threshold is None:
        notes.append("The current owners or threshold could not be read, so the events could not be checked against them. This may "
                     "not be a Safe.")
    if start is None:
        notes.append(f"The events could not be read, so the signer history is unknown. {read['error'] or ''}".strip())
    elif unread:
        notes.append(f"Blocks {unread[0]['from_block']}-{unread[0]['to_block']} were not read. Whether the signers changed there is "
                     "unknown." + (f" Reason: {read['error']}." if read["error"] else ""))
    if malformed:
        notes.append(f"{malformed} records were malformed and are not shown, so changes may be missing.")
    if conflict:
        notes.append("The events do not add up to the current signers, so some are missing. The signers after each change are not shown.")
    if unread and setup:  # the setup lies in the unread part and was read from its own transaction
        same = None if before["owners"] is None else False if set(setup["owners"]) != set(before["owners"]) else \
            None if before["threshold"] is None else setup["threshold"] == before["threshold"]
        notes.append("The setup was read from the creation transaction." + (
            " The signers were different by the first block read, so at least one change is in the blocks that were not read."
            if same is False else " The signers were the same by the first block read, but changes that were undone in between "
            "would not show." if same else ""))
        changes.insert(0, {"block": setup["block"], "tx_hash": setup["tx_hash"], "timestamp": setup["timestamp"],
                           "events": [{k: setup[k] for k in ("event", "owners", "threshold")}],
                           "owners_after": sorted(setup["owners"]), "threshold_after": setup["threshold"]})
    elif start is not None and not unread and not any(e["event"] == "setup" for e in events):
        notes.append("No setup event was found. Safe contracts before version 1.3.0 do not record one.")
    shown = changes[-MAX_SHOWN:]
    missing = list(dict.fromkeys(c["block"] for c in reversed(shown) if not c["timestamp"]))
    times = {block: await _block_time(adapter, block) for block in missing[:MAX_TIMES]}
    for change in shown:
        change["timestamp"] = change["timestamp"] or times.get(change["block"])
    problems = unread or malformed or conflict or owners is None or threshold is None
    return {"network": adapter.id, "safe": safe, "state": "unavailable" if start is None and not changes else "incomplete" if problems else "complete",
            "latest_block": latest, "created_block": created.get("block"),
            "read": None if start is None else {"from_block": max(start, first), "to_block": latest}, "unread": unread,
            "current": {"owners": owners, "threshold": threshold}, "at_start": before,
            "changes": shown, "changes_omitted": len(changes) - len(shown), "source": read["source"], "retrieved_at": now_iso(),
            "notes": notes + [NOTE]}
