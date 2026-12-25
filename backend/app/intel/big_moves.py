"""Watch targets "bridge" and "entity" (roadmap S6.13). Read only, opt-in, at most one check per watch-target interval.

bridge   For a watched contract: a token transfer into or out of it that is much larger than its own recent transfers of that token in that direction, and a fall
         of what it holds. Pauses, upgrades, owners and roles belong to the target contract_control.
entity   The same for all current labelled addresses of the entity that the watched address belongs to, on the same network, for the issuer-listed USDT and USDC.
         Transfers inside the entity do not count. When labels are added or taken away the list is read again; that is an alert of its own, and the change
         in the total that it causes is not.

The first check is a silent baseline. What could not be read stays unread: nothing is raised from it and the note says so. The network's own coin leaves no event, so
single transfers of it are not seen, only the balance. The limits are fixed and not calibrated.
"""
import re
from statistics import median

from app.chains.base import ChainError, scaled
from app.chains.registry import get_adapter
from app.db import connect
from app.intel.asset_registry import issuer_asset_records
from app.intel.contract_control import MAX_WINDOWS, TRANSFER, _block_time, _latest, _log_base, _windows
from app.intel.contract_forensics import _number
from app.intel.labels import CURRENT_LABEL, ensure_schema, labels_for, norm

KEPT, NEEDED, TIMES, FALL, MAX_TOKENS, HELD_TOKENS, MAX_ADDRESSES, MAX_ALERTS, BASELINE_WINDOWS = 60, 30, 3, 20, 15, 5, 25, 10, 2
RULE = (f"Alerts when one transfer is at least {TIMES} times the largest of the newest {NEEDED} to {KEPT} transfers of the same token in the same direction, and when a holding falls by {FALL}% or more between two checks. "
        "Fixed limits, not calibrated.")
NOTE = "A large move can be ordinary: a customer with much money, a move to a new contract, or a new product. Ask the operator before you draw conclusions."
BALANCE_OF = "0x70a08231"


def pad(address: str) -> str:
    return "0x" + address[2:].lower().rjust(64, "0")


def _address(topic: str) -> str:
    return "0x" + topic[-40:]


async def _transfers(adapter, addresses: set[str], tokens: list[str] | None, start: int, latest: int, limit: int) -> tuple[list[dict], int]:
    """(token transfers that cross the border of ``addresses``, the first block that was read). ChainError when not even the newest blocks could be read."""
    listed, found, read_from = sorted(pad(a) for a in addresses), {}, latest + 1
    for first, last in _windows(start, latest, limit):
        rows = []
        try:
            for topics in ([TRANSFER, listed], [TRANSFER, None, listed]):
                query = {**({"address": tokens} if tokens else {}), "topics": topics, "fromBlock": hex(first), "toBlock": hex(last)}
                logs = await adapter.rpc("eth_getLogs", [query], cache=False)
                if not isinstance(logs, list):
                    raise ValueError("The log search returned an unexpected result")
                rows += logs
        except (ChainError, ValueError):
            if last == latest:
                raise
            break
        for log in rows:
            base = _log_base(log, {str(log.get("address") or "").lower()} if isinstance(log, dict) else set(), first, last)
            if not base or len(base["topics"]) != 3 or not re.fullmatch(r"[0-9a-fA-F]{64}", base["data"]):
                continue  # NFTs have a fourth topic
            sender, receiver, raw = _address(base["topics"][1]), _address(base["topics"][2]), int(base["data"], 16)
            if raw and (sender in addresses) != (receiver in addresses):
                found[base["tx_hash"], base["log_index"]] = {"token": base["contract"], "way": "out" if sender in addresses else "in", "raw": raw, "block": base["block"], "index": base["log_index"],
                                                             "tx_hash": base["tx_hash"], "address": sender if sender in addresses else receiver, "other": receiver if sender in addresses else sender}
        read_from = first
    return sorted(found.values(), key=lambda t: (t["block"], t["index"])), read_from


async def _holdings(adapter, addresses: list[str], tokens: list[str], block: int) -> dict[str, dict[str, str | None]]:
    """token or "" (own coin) -> address -> raw balance, None where it could not be read."""
    out: dict[str, dict[str, str | None]] = {}
    for a in addresses:
        try:
            value = _number(await adapter.rpc("eth_getBalance", [a, hex(block)], cache=False))
        except ChainError:
            value = None
        out.setdefault("", {})[a] = None if value is None else str(value)
    for t in tokens:
        for a in addresses:
            try:
                word = await adapter.rpc("eth_call", [{"to": t, "data": BALANCE_OF + pad(a)[2:]}, hex(block)], cache=False)
                value = str(int(word, 16)) if isinstance(word, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", word) else None
            except ChainError:
                value = None
            out.setdefault(t, {})[a] = value
    return out


def unusual(raw: int, earlier: list[int]) -> bool:
    return len(earlier) >= NEEDED and raw >= TIMES * max(earlier)


async def _compare(adapter, watch, state: dict, addresses: list[str], tokens: list[str] | None, kind: str, who: str) -> tuple[dict, list[tuple]]:
    latest = await _latest(adapter)
    first_time = "block" not in state
    if not first_time and latest <= state["block"]:
        return state, []
    start = max(0, latest - 9_999 * BASELINE_WINDOWS) if first_time else state["block"] + 1
    moves, read_from = await _transfers(adapter, set(addresses), tokens, start, latest, BASELINE_WINDOWS if first_time else MAX_WINDOWS)
    samples = {k: [int(v) for v in xs] for k, xs in state.get("samples", {}).items()}
    big, active = [], {}
    for m in moves:
        key = f"{m['token']}:{m['way']}"
        earlier = samples.setdefault(key, [])
        if not first_time and unusual(m["raw"], earlier):
            big.append({**m, "largest": max(earlier), "middle": median(earlier), "compared": len(earlier)})
        earlier.append(m["raw"])
        del earlier[:-KEPT]
        active[m["token"]] = active.get(m["token"], 0) + 1
    order = sorted({k.split(":")[0] for k in samples}, key=lambda t: (-sum(len(samples.get(f"{t}:{w}", [])) for w in ("in", "out")), t))[:MAX_TOKENS]
    samples = {k: v for k, v in samples.items() if k.split(":")[0] in order}
    held_tokens = tokens or state.get("held_tokens") or order[:HELD_TOKENS]
    held = await _holdings(adapter, addresses, held_tokens, latest)
    alerts, names, gaps = [], {}, []

    async def shown(token, raw):
        if token not in names:
            names[token] = (adapter.symbol, 18) if not token else await adapter._token_meta(token)
        symbol, decimals = names[token]
        return scaled(raw, decimals) if decimals is not None else None, symbol or "token without a name"
    if read_from > start:
        gaps.append(f"Blocks {start}-{read_from - 1} were not read, so transfers there are missing.")
    for m in sorted(big, key=lambda m: -m["raw"] / m["largest"])[:MAX_ALERTS]:
        amount, symbol = await shown(m["token"], m["raw"])
        largest, middle = (await shown(m["token"], m["largest"]))[0], (await shown(m["token"], int(m["middle"])))[0]
        alerts.append((f"{kind}_large_transfer", f"Unusually large {symbol} transfer {'out of' if m['way'] == 'out' else 'into'} {who}",
                       {"token": m["token"], "asset": symbol, "amount": amount, "direction": m["way"], "address": m["address"], "counterparty": m["other"], "largest_before": largest, "middle_before": middle,
                        "compared_with": m["compared"], "block": m["block"], "tx_hash": m["tx_hash"], "timestamp": await _block_time(adapter, m["block"]), "rule": RULE, "note": NOTE}, f"{kind}:{m['tx_hash']}:{m['index']}"))
    before = state.get("held", {})
    for token, now in held.items():
        same = [a for a in now if now[a] is not None and before.get(token, {}).get(a) is not None]  # a new address, or one that was not read, is no change
        old, new = (sum(int(x[a]) for a in same) for x in (before.get(token, {}), now))
        if unread := sum(v is None for v in now.values()):
            gaps.append(f"{unread} balance(s) of {(await shown(token, 0))[1]} were not read.")
        if not first_time and old and (old - new) * 100 >= FALL * old:
            (was, symbol), (is_now, _) = await shown(token, old), await shown(token, new)
            alerts.append((f"{kind}_holdings_fell", f"{symbol} held by {who} fell by {(old - new) * 100 // old}%",
                           {"token": token or None, "asset": symbol, "before": was, "now": is_now, "fell_percent": str(round((old - new) * 100 / old, 1)), "addresses_compared": len(same), "from_block": state["block"], "to_block": latest,
                            "rule": RULE, "note": NOTE + " The own coin of the network can also be spent on fees."}, f"{kind}:held:{token}:{latest}"))
        for a in now:  # an unread balance keeps the last reading
            now[a] = now[a] if now[a] is not None else before.get(token, {}).get(a)
    ready = sorted({k.split(":")[0] for k, v in samples.items() if len(v) >= NEEDED})
    note = " ".join(gaps + [f"{len(ready)} token(s) have enough earlier transfers to compare."])
    return {**state, "block": latest, "samples": {k: [str(v) for v in xs] for k, xs in samples.items()}, "held": held, "held_tokens": held_tokens, "note": note}, alerts


async def bridge(watch, state: dict) -> tuple[dict, list[tuple]]:
    adapter, address = get_adapter(watch["network"]), watch["address"].lower()
    code = await adapter.rpc("eth_getCode", [address, "latest"], cache=False)
    if not isinstance(code, str) or not code.startswith("0x"):
        raise ValueError("The contract code could not be read")
    if code in ("0x", "0x0") or code.lower().startswith("0xef0100"):
        if "block" in state:
            raise ValueError("No contract code was returned this time; the earlier reading is kept")
        return {"note": "Not applicable: this address is a wallet, not a contract."}, []
    with connect() as db:
        named = next((x["label"] for x in labels_for(db, watch["network"], [address], watch["tenant_id"]).get(address, []) if x["category"] == "bridge"), None)
    new, alerts = await _compare(adapter, watch, state, [address], None, "bridge", named or "this contract")
    return {**new, "note": ("" if named else "AMLPro has no bridge label for this contract. ") + new["note"]}, alerts


def members(db, watch) -> tuple[str | None, list[str]]:
    """(entity, its current labelled addresses on this network). The watched address first."""
    ensure_schema(db)
    address, tenant = norm(watch["network"], watch["address"]), watch["tenant_id"]
    current = f"{CURRENT_LABEL} AND network=? AND entity<>'' AND review_status='approved' AND (tenant_id IS NULL OR tenant_id=?)"
    row = db.execute(f"SELECT entity FROM address_labels WHERE {current} AND address=? ORDER BY tenant_id IS NULL, entity LIMIT 1", (watch["network"], tenant, address)).fetchone()
    if row is None:
        return None, []
    rows = db.execute(f"SELECT DISTINCT address FROM address_labels WHERE {current} AND entity=? ORDER BY address<>?, address", (watch["network"], tenant, row["entity"], address)).fetchall()
    return row["entity"], [r["address"].lower() for r in rows]


async def entity(watch, state: dict) -> tuple[dict, list[tuple]]:
    with connect() as db:
        name, everyone = members(db, watch)
    if name is None:
        if state.get("entity"):
            raise ValueError("The label that named the entity is gone; the earlier reading is kept")
        return {"note": "Not applicable: no approved label names the entity of this address."}, []
    adapter, addresses = get_adapter(watch["network"]), everyone[:MAX_ADDRESSES]
    if state.get("entity") not in (None, name):  # another entity: start again
        state = {}
    coins = sorted(r["identifier"].lower() for r in issuer_asset_records() if r["network"] == watch["network"] and r["symbol"] in ("USDT", "USDC"))
    if not coins:
        raise ValueError("No issuer-listed USDT or USDC is known on this network")
    alerts, before = [], state.get("addresses")
    if before is not None and set(before) != set(everyone):
        added, gone = sorted(set(everyone) - set(before)), sorted(set(before) - set(everyone))
        alerts.append(("entity_addresses_changed", f"The labelled addresses of {name} changed", {"entity": name, "added": added[:50], "removed": gone[:50], "added_total": len(added), "removed_total": len(gone), "addresses_now": len(everyone),
                       "note": "The labels in AMLPro changed. That does not show when the entity began or stopped using an address."}, f"entity:set:{len(everyone)}:{hash_of(everyone)}"))
    new, more = await _compare(adapter, watch, state, addresses, coins, "entity", name)
    extra = f" {len(everyone) - len(addresses)} more labelled addresses are above the limit of {MAX_ADDRESSES} and are not watched." if len(everyone) > len(addresses) else ""
    return {**new, "entity": name, "addresses": everyone, "note": f"{len(addresses)} labelled address(es) of {name} are watched.{extra} {new['note']}"}, alerts + more


def hash_of(addresses: list[str]) -> str:
    import hashlib
    return hashlib.sha256("\n".join(sorted(addresses)).encode()).hexdigest()[:16]
