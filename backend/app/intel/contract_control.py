"""Contract control-change watching and stablecoin issuer events (roadmap S6.14.06-.07, S5.10.04-.05). Read only.

Watch target "contract_control", for a watched address that is an EVM contract:

* owner(), the proxy implementation, admin and beacon are compared with the last check, and ownership, upgrade,
  pause and AccessControl role events are read for the blocks since then. The first check is a silent baseline.
  A failed read raises ValueError, so the stored state is kept. Each change is one alert.
* Each alert lists the contract's other control changes and already-alerted large outgoing transfers within 24
  hours. That is timing only.
* NFT contracts: an alert when more than MINT_LIMIT mints (transfers from the zero address) were made since the last
  check. When the blocks since then cannot all be read, the number is unknown. ERC-1155 counts events, because one event
  can make many copies. The ERC-2981 royalty (who gets it and how much, asked for token 1) is compared too.
* Roles are named when their number is the usual one (MINTER_ROLE and others); any other role is shown as its number.

Only MAX_WINDOWS x 9,999 blocks are read per check, newest first; ranges left over, or refused by the node, are kept and read
first in the next checks (at most UNREAD_TRIES times), then reported as not read. (ethereum-rpc.publicnode.com refused logs older than about 10,000 blocks on 2026-12-25.)
"""
import json
import re
from datetime import datetime, timedelta, timezone

from app.chains.abi import keccak256
from app.chains.base import ChainError, scaled, ts_iso
from app.chains.registry import get_adapter
from app.intel.contract_forensics import (EVENTS, OWNER_SELECTOR, RPC_LOG_WINDOW, ZERO, _number, _word_address,
                                          decode_event)
from app.intel.mev_proxy import SEL_IMPLEMENTATION, SLOTS, slot_address


def topic(signature: str) -> str:
    return "0x" + keccak256(signature.encode()).hex()


# topic -> (name, what each argument is, in order)
CONTROL_EVENTS = {topic(sig): (sig.split("(")[0], names) for sig, names in (
    ("Paused(address)", ("account",)), ("Unpaused(address)", ("account",)), ("Pause()", ()), ("Unpause()", ()),
    ("RoleGranted(bytes32,address,address)", ("role", "account", "sender")),
    ("RoleRevoked(bytes32,address,address)", ("role", "account", "sender")))}
ROLES = {"0x" + "0" * 64: "DEFAULT_ADMIN_ROLE", **{topic(n): n for n in ("MINTER_ROLE", "PAUSER_ROLE", "UPGRADER_ROLE", "BURNER_ROLE", "OPERATOR_ROLE", "MANAGER_ROLE", "ADMIN_ROLE", "GOVERNOR_ROLE", "GUARDIAN_ROLE",
                                                                      "PROPOSER_ROLE", "EXECUTOR_ROLE", "CANCELLER_ROLE", "TIMELOCK_ADMIN_ROLE", "EMERGENCY_ADMIN_ROLE", "RELAYER_ROLE", "BRIDGE_ROLE")}}
FIELD_OF = {"OwnershipTransferred": "owner", "Upgraded": "implementation", "AdminChanged": "admin", "BeaconUpgraded": "beacon"}
FIELD_LABEL = {"owner": "owner()", "implementation": "proxy implementation", "admin": "proxy admin", "beacon": "proxy beacon", "royalty": "NFT royalty"}
TRANSFER = topic("Transfer(address,address,uint256)")
MINTS_1155 = [topic("TransferSingle(address,address,address,uint256,uint256)"), topic("TransferBatch(address,address,address,uint256[],uint256[])")]
ERC721, ERC1155 = "80ac58cd", "d9b67a26"
MAX_WINDOWS = 10
UNREAD_TRIES, MAX_UNREAD = 3, 3  # S6.14.06: an unread range is tried again in this many later checks; at most this many ranges are kept
MAX_ALERTS = 20
MINT_LIMIT = 100
HISTORY_KEPT = 40
NEAR = timedelta(hours=24)
TIMING_NOTE = "Listed because they are within 24 hours. This is timing, not proof that one caused the other."
NOTE = "A control change is an event to check with the contract's operator. It is not proof of misuse."


async def _latest(adapter) -> int:
    number = _number(await adapter.rpc("eth_blockNumber", [], cache=False))
    if number is None or number < 0:
        raise ValueError("The latest block number could not be read")
    return number


async def _logs(adapter, address, topics: list, start: int, end: int) -> list:
    logs = await adapter.rpc("eth_getLogs", [{"address": address, "topics": topics, "fromBlock": hex(start),
                                              "toBlock": hex(end)}], cache=False)
    if not isinstance(logs, list):
        raise ValueError("The log search returned an unexpected result")
    return logs


def _windows(start: int, end: int, limit: int):
    """(first, last) block ranges, newest first."""
    for _ in range(limit):
        if end < start:
            return
        first = max(start, end - RPC_LOG_WINDOW + 1)
        yield first, end
        end = first - 1


async def _block_time(adapter, block: int) -> str | None:
    try:
        data = await adapter.rpc("eth_getBlockByNumber", [hex(block), False])
        stamp = _number((data or {}).get("timestamp"))
        return ts_iso(stamp) if stamp else None
    except (ChainError, ValueError, AttributeError, OverflowError, OSError):
        return None


def _log_base(log, emitters, start: int, end: int) -> dict | None:
    if not isinstance(log, dict) or log.get("removed") is True:
        return None
    emitter, tx = str(log.get("address") or "").lower(), str(log.get("transactionHash") or "")
    block, topics = _number(log.get("blockNumber")), log.get("topics")
    if emitter not in emitters or block is None or not start <= block <= end \
            or not re.fullmatch(r"0x[0-9a-fA-F]{64}", tx) or not isinstance(topics, list) or not topics \
            or not all(isinstance(t, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", t) for t in topics):
        return None
    return {"contract": emitter, "block": block, "log_index": _number(log.get("logIndex")) or 0,
            "tx_hash": tx.lower(), "topics": [t.lower() for t in topics],
            "data": str(log.get("data") or "0x")[2:]}


def decode_control(log, emitters, start: int, end: int) -> dict | None:
    """One control event, or None when the record is malformed, out of range or from another contract."""
    base = _log_base(log, emitters, start, end)
    if base is None:
        return None
    topics, data = base.pop("topics"), base.pop("data")
    if topics[0] in EVENTS:
        found = decode_event(log, base["contract"])
        return {**base, "event": found["event"], "from": found["from"], "to": found["to"]} if found else None
    if topics[0] not in CONTROL_EVENTS:
        return None
    name, names = CONTROL_EVENTS[topics[0]]
    words = topics[1:] + ["0x" + data[i:i + 64] for i in range(0, len(data) - 63, 64)]
    if len(words) < len(names):
        return None
    out = {**base, "event": name}
    for label, word in zip(names, words):
        value = word if label == "role" else _word_address(word)
        if value is None or not re.fullmatch(r"0x[0-9a-fA-F]+", value):
            return None
        out[label] = value.lower()
    return out


async def _read_state(adapter, address: str, block: int) -> dict:
    """Current controls at one block. None means unknown; an empty string means the proxy slot is not set."""
    at = hex(block)
    slots = {}
    for name in ("eip1967_implementation", "eip1822_proxiable", "oz_legacy_implementation", "eip1967_admin",
                 "oz_legacy_admin", "eip1967_beacon"):
        word = await adapter.rpc("eth_getStorageAt", [address, SLOTS[name], at], cache=False)
        if not isinstance(word, str) or not re.fullmatch(r"0x[0-9a-fA-F]{0,64}", word):
            raise ValueError("A storage slot could not be read")
        slots[name] = slot_address(word) or ""
    state = {"admin": slots["eip1967_admin"] or slots["oz_legacy_admin"], "beacon": slots["eip1967_beacon"],
             "implementation": slots["eip1967_implementation"] or slots["eip1822_proxiable"] or slots["oz_legacy_implementation"]}
    if state["beacon"]:
        state["implementation"] = await _read_address(adapter, state["beacon"], SEL_IMPLEMENTATION, at)
    state["owner"] = await _read_address(adapter, address, OWNER_SELECTOR, at)
    return state


async def _read_address(adapter, address: str, selector: str, at: str) -> str | None:
    try:
        return _word_address(await adapter.rpc("eth_call", [{"to": address, "data": selector}, at], cache=False))
    except ChainError:  # a contract without this function answers with a revert
        return None


async def _royalty(adapter, address: str) -> str | None:
    """What royaltyInfo answers for token 1 and a price of 10,000: receiver and share. None when the contract has no such answer."""
    try:
        word = await adapter.rpc("eth_call", [{"to": address, "data": "0x2a55205a" + f"{1:064x}{10_000:064x}"}, "latest"], cache=False)
    except ChainError:
        return None
    if not isinstance(word, str) or not re.fullmatch(r"0x[0-9a-fA-F]{128}", word) or int(word[2:66], 16) >> 160 or int(word[66:], 16) > 10_000:
        return None
    return f"0x{word[26:66].lower()} at {int(word[66:], 16) / 100:g}%"


async def _supports(adapter, address: str, interface: str) -> bool | None:
    try:
        word = await adapter.rpc("eth_call", [{"to": address, "data": "0x01ffc9a7" + interface.ljust(64, "0")}, "latest"],
                                 cache=False)
    except ChainError:
        return None
    return int(word, 16) == 1 if isinstance(word, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", word) else None


async def _count_mints(adapter, address: str, start: int, end: int, erc1155: bool = False) -> int | None:
    """Mints in the whole range, or None when any part of it could not be read."""
    if end - start + 1 > RPC_LOG_WINDOW * MAX_WINDOWS:
        return None
    seen = set()
    for first, last in _windows(start, end, MAX_WINDOWS):
        try:
            logs = await _logs(adapter, address, [MINTS_1155, None, "0x" + "0" * 64] if erc1155 else [TRANSFER, "0x" + "0" * 64], first, last)
        except (ChainError, ValueError):
            return None
        for log in logs:
            base = _log_base(log, {address}, first, last)
            if base is None:
                return None
            if len(base["topics"]) == 4:  # ERC-721: the token id is indexed
                seen.add((base["tx_hash"], base["log_index"]))
    return len(seen)


def _time(value) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _outgoing(db, watch_id: str) -> list[dict]:
    """Large outgoing transfers monitoring already alerted on. Nothing new is fetched."""
    out = []
    for row in db.execute("SELECT details_json, tx_hash FROM monitor_alerts WHERE watch_id=? AND alert_type='large_transaction' "
                          "ORDER BY created_at DESC LIMIT 200", (watch_id,)):
        d = json.loads(row["details_json"] or "{}")
        if d.get("direction") == "out" and _time(d.get("timestamp")):
            out.append({k: d.get(k) for k in ("asset", "amount", "counterparty", "timestamp")} | {"tx_hash": row["tx_hash"]})
    return out


LIMIT_BASIS = {
    True: "Large outgoing transfers are those that this watch's large-transfer limit already alerted on.",
    False: "No large-transfer limit applies to this watch, so large outgoing transfers are not known here, not absent. Set one in the watch rules.",
    None: "Whether a large-transfer limit applies to this watch could not be read, so large outgoing transfers may be missing.",
}


def _limit_set(db, watch) -> bool | None:
    """S6.14.07: does any large-transfer limit (wallet, customer or default) apply to this watch?"""
    try:
        from app.intel import customer_limits, monitoring
        lines = customer_limits.effective(db, watch, monitoring._rules(db, watch["id"]))
    except Exception:  # noqa: BLE001 - the alert still goes out, with the basis marked unknown
        return None
    return any(x["field"] == customer_limits.AMOUNT and x["value"] for x in lines)


def _correlate(change: dict, others: list[dict], transfers: list[dict], limit_set: bool | None = True) -> dict:
    when = _time(change.get("timestamp") or change.get("seen_at"))
    near = lambda value: _time(value) is not None and abs(_time(value) - when) <= NEAR
    return {"nearby_changes": [{k: o.get(k) for k in ("what", "block", "timestamp", "seen_at", "tx_hash")}
                               for o in others if near(o.get("timestamp") or o.get("seen_at"))][:10],
            "nearby_large_outgoing": [t for t in transfers if near(t["timestamp"])][:10], "timing_note": TIMING_NOTE,
            "large_outgoing_known": limit_set, "large_outgoing_basis": LIMIT_BASIS[limit_set]}


async def check(watch, state: dict, connect) -> tuple[dict, list[tuple]]:
    """The contract_control watch target: (new state, alerts)."""
    adapter = get_adapter(watch["network"])
    address = watch["address"].lower()
    latest = await _latest(adapter)
    code = await adapter.rpc("eth_getCode", [address, hex(latest)], cache=False)
    if not isinstance(code, str) or not code.startswith("0x"):
        raise ValueError("The contract code could not be read")
    if code in ("0x", "0x0") or code.lower().startswith("0xef0100"):
        if "block" in state:
            raise ValueError("No contract code was returned this time; the earlier reading is kept")
        return {"note": "Not applicable: this address is a wallet, not a contract. No contract alerts are raised."}, []
    if "block" in state and latest <= state["block"]:
        return state, []
    current = await _read_state(adapter, address, latest)
    erc721 = await _supports(adapter, address, ERC721)
    erc1155 = None if erc721 else await _supports(adapter, address, ERC1155)
    nft = erc721 or erc1155 or bool(state.get("erc721") or state.get("erc1155"))
    current["royalty"] = await _royalty(adapter, address) if nft else None
    now = datetime.now(timezone.utc).isoformat()
    merged = {k: v if v is not None else state.get(k) for k, v in current.items()}
    new_state = {**merged, "block": latest, "erc721": erc721 if erc721 is not None else state.get("erc721"), "erc1155": erc1155 if erc1155 is not None else state.get("erc1155"),
                 "history": state.get("history", []), "note": None}
    if "block" not in state:
        return new_state, []

    start, read_from = state["block"] + 1, latest + 1
    emitters = {address} | {b for b in (state.get("beacon"), merged.get("beacon")) if b}
    found = {}
    malformed, used = 0, 0

    def take(logs, first, last):
        nonlocal malformed
        for log in logs:
            event = decode_control(log, emitters, first, last)
            if event:
                found[(event["tx_hash"], event["log_index"])] = event
            else:
                malformed += 1
    refused = False
    for first, last in _windows(start, latest, MAX_WINDOWS):
        try:
            logs = await _logs(adapter, sorted(emitters), [list(EVENTS) + list(CONTROL_EVENTS)], first, last)
        except (ChainError, ValueError):
            if last == latest:  # nothing was read: a failed check, so the state is kept
                raise
            refused = True  # public nodes refuse older ("archive") ranges: kept for the next checks
            break
        used += 1
        take(logs, first, last)
        read_from = first
    # S6.14.06: ranges an earlier check could not read are tried again with the windows left over, newest first.
    backlog = [r for r in state.get("unread") or [] if isinstance(r, list) and len(r) == 2 and all(isinstance(b, int) for b in r) and r[0] <= r[1] < start]
    if read_from > start:
        backlog.append([start, read_from - 1])
    tries = int(state.get("unread_tries", 0))
    for span in sorted(backlog, key=lambda r: -r[1]):
        for first, last in _windows(span[0], span[1], MAX_WINDOWS - used):
            if refused:
                break
            try:
                logs = await _logs(adapter, sorted(emitters), [list(EVENTS) + list(CONTROL_EVENTS)], first, last)
            except (ChainError, ValueError):
                refused = True
                break
            used += 1
            take(logs, first, last)
            span[1] = first - 1
    backlog = sorted(([lo, hi] for lo, hi in backlog if lo <= hi), key=lambda r: r[0])
    events = sorted(found.values(), key=lambda e: (e["block"], e["log_index"]))
    gaps = []
    tries = tries + 1 if backlog else 0
    if backlog and (tries >= UNREAD_TRIES or len(backlog) > MAX_UNREAD):
        gaps.append("Blocks " + ", ".join(f"{lo}-{hi}" for lo, hi in backlog) + f" could not be read in {UNREAD_TRIES} checks, "
                    "so events there are missing.")
        backlog, tries = [], 0
    elif backlog:
        gaps.append("Blocks " + ", ".join(f"{lo}-{hi}" for lo, hi in backlog) + " were not read yet; the next check tries again.")
    new_state["unread"], new_state["unread_tries"] = backlog, tries
    if malformed:
        gaps.append(f"{malformed} log records were malformed and were skipped.")
    coverage = "Incomplete. " + " ".join(gaps) if gaps else f"Blocks {start}-{latest} were read."

    mints = None
    if nft:
        mints = await _count_mints(adapter, address, start, latest, not new_state["erc721"])
    notes = gaps + (["Mints since the last check: unknown."] if nft and mints is None else [])
    new_state["note"] = " ".join(notes) or None

    changes = []
    for e in events[-MAX_ALERTS:]:
        name = e["event"]
        field = FIELD_OF.get(name)
        what = f"Contract {FIELD_LABEL[field]} changed ({name})" if field else f"Contract event: {name}"
        if e.get("role") in ROLES:
            what += f" ({ROLES[e['role']]})"
        if e["contract"] != address:
            what += " on its beacon"
        changes.append({**{k: e[k] for k in ("contract", "block", "tx_hash", "from", "to", "role", "account", "sender") if k in e},
                        "what": what, "timestamp": await _block_time(adapter, e["block"]), "seen_at": now,
                        "key": f"control:{e['tx_hash']}:{e['log_index']}"})
    seq = int(state.get("seq", 0))
    for field, label in FIELD_LABEL.items():
        old, new = state.get(field), current[field]
        if old is None or new is None or old == new:
            continue
        explained = any(FIELD_OF.get(e["event"]) == field and e.get("to") == (new or ZERO)
                        and (e["contract"] == address or field == "implementation") for e in events)
        if not explained:
            seq += 1
            changes.append({"contract": address, "what": f"Contract {label} changed", "from": old or "not set",
                            "to": new or "not set", "timestamp": None, "seen_at": now,
                            "time_note": "No matching event was read; the change happened between the last two checks.",
                            "key": f"control:{field}:{seq}"})
    new_state["seq"] = seq
    changes = changes[-MAX_ALERTS:]
    if len(events) > MAX_ALERTS:
        coverage += f" {len(events) - MAX_ALERTS} older events in this range have no alert of their own."

    with connect() as db:
        transfers = _outgoing(db, watch["id"])
        limit_set = _limit_set(db, watch)
    past = state.get("history", [])
    alerts = []
    for change in changes:
        others = [c for c in past + changes if c is not change]
        details = {k: v for k, v in change.items() if k not in ("key", "what")}
        details.update(change=change["what"], log_coverage=coverage, note=NOTE, **_correlate(change, others, transfers, limit_set))
        if nft:
            details["mints_since_last_check"] = "unknown" if mints is None else mints
        alerts.append(("contract_control_changed", change["what"], details, change["key"]))
    new_state["history"] = (past + [{k: c.get(k) for k in ("what", "block", "timestamp", "seen_at", "tx_hash")}
                                    for c in changes])[-HISTORY_KEPT:]
    if mints is not None and mints > MINT_LIMIT:
        alerts.append(("contract_mint_spike", f"{mints} NFT mints since the last check",
                       {"mints": mints, "limit": MINT_LIMIT, "standard": "ERC-721" if new_state["erc721"] else "ERC-1155 (events; one can make many copies)", "from_block": start, "to_block": latest,
                        "note": "A fixed limit, not a judgement about this collection. A planned sale mints many tokens too."},
                       f"control:mints:{start}"))
    return new_state, alerts


# ------------------------------------------------------------------ stablecoin issuer control events (S5.10.04)

# signature, argument shown as "address", argument shown as "amount" (positions among all arguments)
ISSUER_EVENTS = {
    "USDT": (("AddedBlackList(address)", 0, None), ("RemovedBlackList(address)", 0, None),
             ("DestroyedBlackFunds(address,uint256)", 0, 1), ("Issue(uint256)", None, 0), ("Redeem(uint256)", None, 0),
             ("Pause()", None, None), ("Unpause()", None, None)),
    "USDC": (("Blacklisted(address)", 0, None), ("UnBlacklisted(address)", 0, None), ("Mint(address,address,uint256)", 1, 2),
             ("Burn(address,uint256)", 0, 1), ("Pause()", None, None), ("Unpause()", None, None),
             ("MasterMinterChanged(address)", 0, None), ("BlacklisterChanged(address)", 0, None),
             ("PauserChanged(address)", 0, None)),
}
ISSUER_EVENTS["EURC"] = ISSUER_EVENTS["USDC"]  # the same Circle contract code
ISSUER_WINDOWS = 5
ISSUER_PER_EVENT = 10
ISSUER_SHOWN = 40


def issuer_symbol(network: str, address: str) -> str | None:
    from app.intel.stablecoin_freeze import CONTRACTS
    if network != "ethereum":
        return None
    return next((c["token"] for c in CONTRACTS.get(network, []) if c["contract"].lower() == address.lower()), None)


async def issuer_events(adapter, address: str, symbol: str) -> dict:
    """Recent issuer control events, newest first. Always a limited range, so never "complete"."""
    address = address.lower()
    specs = {topic(sig): (sig.split("(")[0], who, amount) for sig, who, amount in ISSUER_EVENTS[symbol]}
    out = {"token": symbol, "state": "unavailable", "from_block": None, "to_block": None, "events": [], "omitted": 0,
           "note": None}
    rows, errors, malformed = {}, None, 0
    try:
        latest = await _latest(adapter)
        for first, last in _windows(0, latest, ISSUER_WINDOWS):
            for log in await _logs(adapter, address, [list(specs)], first, last):
                base = _log_base(log, {address}, first, last)
                spec = specs.get(base["topics"][0]) if base else None
                words = []
                if spec:
                    data = base["data"]
                    words = base["topics"][1:] + ["0x" + data[i:i + 64] for i in range(0, len(data) - 63, 64)]
                name, who, amount = spec or (None, None, None)
                account = _word_address(words[who]) if who is not None and who < len(words) else None
                value = _number(words[amount]) if amount is not None and amount < len(words) else None
                if not spec or (who is not None and account is None) or (amount is not None and value is None):
                    malformed += 1
                    continue
                stamp = _number(log.get("blockTimestamp")) if log.get("blockTimestamp") else None
                rows[(base["tx_hash"], base["log_index"])] = {
                    "event": name, "block": base["block"], "log_index": base["log_index"], "tx_hash": base["tx_hash"],
                    "address": account, "amount": None if value is None else scaled(value, 6),
                    "timestamp": ts_iso(stamp) if stamp and stamp < 2 ** 33 else None}
            out.update(from_block=first, to_block=latest)
    except (ChainError, ValueError) as exc:
        errors = " ".join(str(exc).split())[:200]
    if out["from_block"] is None:
        return {**out, "note": f"The events could not be read, so they are unknown. {errors or ''}".strip()}
    shown, counts = [], {}
    for row in sorted(rows.values(), key=lambda r: (r["block"], r["log_index"]), reverse=True):
        counts[row["event"]] = counts.get(row["event"], 0) + 1
        if counts[row["event"]] <= ISSUER_PER_EVENT and len(shown) < ISSUER_SHOWN:
            shown.append(row)
    times = {}
    for row in shown:
        if row["timestamp"] is None:
            if row["block"] not in times:
                times[row["block"]] = await _block_time(adapter, row["block"])
            row["timestamp"] = times[row["block"]]
    note = (f"Only blocks {out['from_block']}-{out['to_block']} were read. Earlier events are not shown. At most "
            f"{ISSUER_PER_EVENT} of each kind and {ISSUER_SHOWN} in total are listed.")
    if errors:
        note += " An older part of the range could not be read."
    if malformed:
        note += f" {malformed} malformed records were skipped."
    return {**out, "state": "incomplete", "events": shown, "omitted": len(rows) - len(shown), "note": note}
