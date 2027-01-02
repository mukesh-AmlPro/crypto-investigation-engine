"""Behavioural and multi-event detection for watched wallets (roadmap S6.14).

Single-transfer rules (sanctions, labels, size, new counterparty) live in app.intel.monitoring. This module looks at
patterns across transfers and alerts, using only transfers monitoring already read and alerts it already raised:

  dormant_reactivated   first new transfer after at least AMLPRO_DORMANT_DAYS (default 90) without activity
  velocity_spike        today's transfers reach max(20, 5 x the wallet's average active day over the last 30 days),
                        once at least 7 earlier active days give a baseline
  possible_structuring  3 or more transfers in one check, same direction and fungible asset, each between 80% and 100% of the
                        large-transfer limit that applies to the wallet
  rapid_pass_through    90% to 110% of one incoming transfer leaves in the same asset within 60 minutes
  circular_flow         90% to 110% of an outgoing transfer returns in the same asset within 24 hours, from the same address, or through two
                        other addresses (wallet -> A -> B -> wallet). For the second form one history page of B is read, for at most
                        MAX_LOOP_SENDERS addresses per check and only when the wallet's own transfers already fit. Longer loops need a trace.
                        Both flow rules need a watch that covers both directions and the asset.
  coordinated_wallets   3 or more wallets the same investigator watches sent to, or received from, one address within 24 hours
                        (labelled services and the investigator's own watched wallets are left out)
  correlated_alerts     3 or more different medium-or-higher alert types on the wallet within one hour

Each is labelled a lead, never a finding. Transfers flagged as address-poisoning noise are ignored. Day buckets are
UTC dates of the provider-reported transfer timestamps.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from itertools import groupby

from app.chains.base import one_form_text

NOTE = "Behavioural pattern from observed transfers; a lead for review, not evidence of wrongdoing."


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_behaviour_state (
        watch_id TEXT PRIMARY KEY, last_activity_at TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_daily_activity (
        watch_id TEXT NOT NULL, day TEXT NOT NULL, transfers INTEGER NOT NULL, PRIMARY KEY (watch_id, day))""")


    db.execute("""CREATE TABLE IF NOT EXISTS monitor_recent_flow (
        watch_id TEXT NOT NULL, flow_key TEXT NOT NULL, direction TEXT NOT NULL, asset_key TEXT NOT NULL, amount TEXT NOT NULL,
        counterparty TEXT NOT NULL, tx_hash TEXT NOT NULL, happened_at TEXT NOT NULL, PRIMARY KEY (watch_id, flow_key))""")


PASS_THROUGH_WINDOW = timedelta(minutes=60)
CIRCULAR_WINDOW = timedelta(hours=24)
FLOW_RETENTION = timedelta(days=31)     # for the windows of own rules (M02-02)
PATTERN_SPAN = timedelta(hours=48)       # the patterns below look no further back
SHARE_LOW, SHARE_HIGH = Decimal("0.9"), Decimal("1.1")
# A service wallet always has a matching transfer nearby, so a busy window says nothing.
BUSY_WINDOW_TRANSFERS = 20


def _flow_row(stamp, t) -> dict | None:
    direction, kind, asset, contract = t.get("direction"), t.get("kind"), t.get("asset"), t.get("contract")
    if direction not in ("in", "out") or kind not in ("native", "token") or not t.get("tx_hash"):
        return None
    if not isinstance(asset, str) or not asset.strip() or (kind == "token" and not str(contract or "").strip()):
        return None
    try:
        amount = Decimal(str(t.get("amount")))
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount <= 0:
        return None
    other = str((t.get("from_address") if direction == "in" else t.get("to_address")) or "")
    asset_key = json.dumps([kind, asset, contract if kind == "token" else None])
    return {"direction": direction, "asset_key": asset_key, "amount": amount, "counterparty": other, "tx_hash": t["tx_hash"],
            "at": stamp, "key": json.dumps([t["tx_hash"], direction, asset_key, other, str(amount)])}


def _stored_flow(db, watch_id: str, since: datetime | None = None) -> dict[str, dict]:
    out = {}
    for r in db.execute("SELECT * FROM monitor_recent_flow WHERE watch_id=? AND happened_at>=?", (watch_id, since.isoformat() if since else "")):
        key = one_form_text(r["flow_key"])
        out[key] = {"direction": r["direction"], "asset_key": one_form_text(r["asset_key"]), "amount": Decimal(r["amount"]),
                    "counterparty": one_form_text(r["counterparty"]), "tx_hash": r["tx_hash"], "at": _stamp(r["happened_at"]), "key": key}
    return out


def _flow_alerts(db, watch, dated, now) -> int:
    """Transfers are kept, because the two halves of a pattern often arrive in different checks."""
    from app.intel.labels import labels_for
    from app.intel.monitoring import _raise_alert
    from app.intel.risk import SERVICE_CATEGORIES
    fresh = {r["key"]: r for stamp, t, _ in dated if (r := _flow_row(stamp, t))}
    db.execute("DELETE FROM monitor_recent_flow WHERE watch_id NOT IN (SELECT id FROM watchlist)")
    db.execute("DELETE FROM monitor_recent_flow WHERE watch_id=? AND happened_at<?",
               (watch["id"], (now - FLOW_RETENTION).isoformat()))
    rows = {**_stored_flow(db, watch["id"], now - PATTERN_SPAN), **fresh}
    db.executemany("INSERT OR IGNORE INTO monitor_recent_flow VALUES (?,?,?,?,?,?,?,?)", [
        (watch["id"], r["key"], r["direction"], r["asset_key"], str(r["amount"]), r["counterparty"], r["tx_hash"], r["at"].isoformat())
        for r in fresh.values() if r["at"] >= now - FLOW_RETENTION])
    ordered, raised = sorted(rows.values(), key=lambda r: (r["at"], r["key"])), 0

    def details(first, matched, total, **extra):
        kind, asset, contract = json.loads(first["asset_key"])
        return {"asset": asset, "contract": contract, "kind": kind, "first_amount": str(first["amount"]), "first_tx": first["tx_hash"],
                "first_at": first["at"].isoformat(), "matched_amount": str(total), "share_pct": round(float(100 * total / first["amount"]), 1),
                "minutes": round((matched[-1]["at"] - first["at"]).total_seconds() / 60, 1),
                "transfers": [m["tx_hash"] for m in matched][:20], "note": NOTE, **extra}

    for i, first in enumerate(ordered):
        window = PASS_THROUGH_WINDOW if first["direction"] == "in" else CIRCULAR_WINDOW
        later = [r for r in ordered[i + 1:] if first["at"] < r["at"] <= first["at"] + window and r["tx_hash"] != first["tx_hash"]]
        if len(later) > BUSY_WINDOW_TRANSFERS or not (first["key"] in fresh or any(r["key"] in fresh for r in later)):
            continue
        matches = [r for r in later if r["asset_key"] == first["asset_key"] and r["direction"] != first["direction"]]
        if first["direction"] == "in":
            matched, total = [], Decimal(0)
            # Hash order cannot establish which simultaneous outflow happened first.
            for _, simultaneous in groupby(matches, key=lambda r: r["at"]):
                for r in simultaneous:
                    matched.append(r)
                    total += r["amount"]
                if total >= SHARE_LOW * first["amount"]:
                    break
            if matched and SHARE_LOW * first["amount"] <= total <= SHARE_HIGH * first["amount"]:
                info = details(first, matched, total)
                raised += _raise_alert(db, watch, "rapid_pass_through",
                                       f"{info['share_pct']}% of an incoming {info['asset']} transfer left within {info['minutes']} minutes",
                                       {**info, "window_minutes": 60}, first["tx_hash"])
            continue
        if not first["counterparty"]:
            continue
        low, high = SHARE_LOW * first["amount"], SHARE_HIGH * first["amount"]
        returned, total = [], Decimal(0)
        for back in matches:
            if back["counterparty"] != first["counterparty"]:
                continue
            # Prefer a standalone return over combining it with earlier small receipts.
            if low <= back["amount"] <= high:
                returned, total = [back], back["amount"]
                break
            returned.append(back)
            total += back["amount"]
            if low <= total <= high:
                break
        else:
            continue
        labels = labels_for(db, watch["network"], [back["counterparty"]], watch["tenant_id"]).get(back["counterparty"], [])
        if any(label.get("category") in SERVICE_CATEGORIES for label in labels):
            continue  # paying into and out of an exchange, bridge or DeFi contract is ordinary use
        info = details(first, returned, total, counterparty=back["counterparty"])
        raised += _raise_alert(db, watch, "circular_flow",
                               f"{info['share_pct']}% of an outgoing {info['asset']} transfer came back from the same address",
                               {**info, "window_minutes": 1440}, back["tx_hash"])
    return raised


MAX_LOOP_SENDERS = 3
LOOP_NOTE = ("The amounts, the asset and the times fit a loop through two other addresses. Coins of one amount look alike, so this does not show that the same "
             "money came back. An exchange, payment service or trading contract without a label can give the same picture.")


def loops_to_check(db, watch, events) -> list[tuple[dict, dict]]:
    """(outgoing, incoming) pairs of the wallet that fit a loop through two other addresses. The transfer between those two is not known yet."""
    from app.intel.burn_addresses import is_burn
    from app.intel.labels import labels_for, norm
    from app.intel.risk import SERVICE_CATEGORIES
    network, own = watch["network"], norm(watch["network"], watch["address"])
    fresh = {r["key"] for t, _ in events if (stamp := _stamp(t.get("timestamp"))) and (r := _flow_row(stamp, t))}
    ordered = sorted(_stored_flow(db, watch["id"]).values(), key=lambda r: (r["at"], r["key"]))
    pairs = []
    for i, first in enumerate(ordered):
        if first["direction"] != "out" or not first["counterparty"]:
            continue
        later = [r for r in ordered[i + 1:] if first["at"] < r["at"] <= first["at"] + CIRCULAR_WINDOW and r["tx_hash"] != first["tx_hash"]]
        if len(later) > BUSY_WINDOW_TRANSFERS:
            continue
        for back in later:
            if (back["direction"] == "in" and back["asset_key"] == first["asset_key"] and back["counterparty"] and (first["key"] in fresh or back["key"] in fresh)
                    and SHARE_LOW * first["amount"] <= back["amount"] <= SHARE_HIGH * first["amount"]
                    and len({own, norm(network, first["counterparty"]), norm(network, back["counterparty"])}) == 3):
                pairs.append((first, back))
    ends = list(dict.fromkeys(r["counterparty"] for pair in pairs for r in pair))
    labels = labels_for(db, network, ends, watch["tenant_id"]) if ends else {}
    left_out = {a for a in ends if is_burn(network, a) or any(x.get("category") in SERVICE_CATEGORIES for x in labels.get(a, []))}
    return [p for p in pairs if not left_out & {p[0]["counterparty"], p[1]["counterparty"]}]


def loop_alerts(db, watch, pairs: list[tuple[dict, dict]], histories: dict[str, list[dict]]) -> dict:
    """Raise circular_flow where the last address received a fitting amount from the first one in between. Says how many pairs stay unknown."""
    from app.intel.labels import norm
    from app.intel.monitoring import _raise_alert
    from app.intel.poisoning import is_noise
    network, raised, unknown, done = watch["network"], 0, 0, set()
    for first, back in pairs:
        if back["key"] in done:
            continue
        received = histories.get(back["counterparty"])
        if received is None:  # not read: over the limit, or the source failed
            unknown += 1
            continue
        between = [r for t in received if not is_noise(t) and (stamp := _stamp(t.get("timestamp"))) and first["at"] <= stamp <= back["at"] and (r := _flow_row(stamp, t))]
        if len(between) > BUSY_WINDOW_TRANSFERS:
            continue  # an address with this much traffic always has a transfer that fits
        middle = next((r for r in sorted(between, key=lambda r: (r["at"], r["key"])) if r["asset_key"] == first["asset_key"] and r["tx_hash"] != back["tx_hash"]
                       and norm(network, r["counterparty"]) == norm(network, first["counterparty"]) and SHARE_LOW * first["amount"] <= r["amount"] <= SHARE_HIGH * first["amount"]), None)
        if middle is None:
            oldest = min((s for t in received if (s := _stamp(t.get("timestamp")))), default=None)
            unknown += oldest is None or oldest > first["at"]  # the page may not reach back to the start of the loop
            continue
        done.add(back["key"])
        kind, asset, contract = json.loads(first["asset_key"])
        share = round(float(100 * back["amount"] / first["amount"]), 1)
        raised += _raise_alert(db, watch, "circular_flow", f"{share}% of an outgoing {asset} transfer came back through two other addresses", {
            "asset": asset, "contract": contract, "kind": kind, "first_amount": str(first["amount"]), "first_tx": first["tx_hash"], "first_at": first["at"].isoformat(),
            "matched_amount": str(back["amount"]), "share_pct": share, "minutes": round((back["at"] - first["at"]).total_seconds() / 60, 1), "window_minutes": 1440,
            "counterparty": back["counterparty"], "through": [first["counterparty"], back["counterparty"]], "middle_tx": middle["tx_hash"], "middle_amount": str(middle["amount"]),
            "middle_at": middle["at"].isoformat(), "transfers": [middle["tx_hash"], back["tx_hash"]], "note": f"{NOTE} {LOOP_NOTE}"}, back["tx_hash"])
    return {"pairs": len(pairs), "raised": raised, "unknown": unknown}


COORDINATED_WALLETS, COORDINATED_WINDOW = 3, timedelta(hours=24)


def _coordinated_alerts(db, watch, dated) -> int:
    """S6.14.08: several watched wallets using one address at about the same time. Only the same owner's watches are compared."""
    from app.intel.labels import labels_for, norm
    from app.intel.monitoring import _raise_alert
    from app.intel.risk import SERVICE_CATEGORIES
    network, raised = watch["network"], 0
    fresh = {(r["direction"], norm(network, r["counterparty"])): r for stamp, t, _ in dated if (r := _flow_row(stamp, t)) and r["counterparty"]}
    if not fresh:
        return 0
    peers = {w["id"]: w["address"] for w in db.execute("SELECT id, address FROM watchlist WHERE kind='watch' AND owner_user_id=? AND tenant_id=? AND network=?",
                                                       (watch["owner_user_id"], watch["tenant_id"], network))}
    if len(peers) < COORDINATED_WALLETS:
        return 0
    own = {norm(network, a) for a in peers.values()}
    seen: dict[tuple, list] = {}
    marks = ",".join("?" * len(peers))
    for r in db.execute(f"SELECT * FROM monitor_recent_flow WHERE watch_id IN ({marks})", tuple(peers)):
        key = (r["direction"], norm(network, one_form_text(r["counterparty"])))
        at = _stamp(r["happened_at"])
        if key in fresh and at and abs(at - fresh[key]["at"]) <= COORDINATED_WINDOW:
            seen.setdefault(key, []).append((at, r["watch_id"], r["tx_hash"]))
    for (direction, other), rows in seen.items():
        # The busiest 24-hour window that contains this check's transfer.
        now_at = fresh[(direction, other)]["at"]
        best = max(([x for x in rows if start <= x[0] <= start + COORDINATED_WINDOW] for start in {x[0] for x in rows}
                    if start <= now_at <= start + COORDINATED_WINDOW), key=lambda g: len({x[1] for x in g}), default=[])
        wallets = sorted({peers[x[1]] for x in best})
        if len(wallets) < COORDINATED_WALLETS or other in own:
            continue
        address = fresh[(direction, other)]["counterparty"]
        if any(l.get("category") in SERVICE_CATEGORIES for l in labels_for(db, network, [address], watch["tenant_id"]).get(address, [])):
            continue
        # One alert for the group a day, whichever of its wallets is checked last.
        marker = f"coord:{direction}:{other}:{now_at.date().isoformat()}"
        if db.execute("SELECT 1 FROM monitor_alerts WHERE owner_user_id=? AND tenant_id=? AND network=? AND alert_type='coordinated_wallets' AND tx_hash=?",
                      (watch["owner_user_id"], watch["tenant_id"], network, marker)).fetchone():
            continue
        times = [x[0] for x in best]
        raised += _raise_alert(db, watch, "coordinated_wallets",
                               f"{len(wallets)} of your watched wallets {'sent to' if direction == 'out' else 'received from'} one address within 24 hours",
                               {"direction": direction, "counterparty": address, "wallets": wallets[:20], "wallet_count": len(wallets),
                                "first_at": min(times).isoformat(), "last_at": max(times).isoformat(), "transfers": sorted({x[2] for x in best})[:20],
                                "note": NOTE}, marker)
    return raised


def dormant_days() -> int:
    try:
        return max(7, int(os.getenv("AMLPRO_DORMANT_DAYS", "90")))
    except ValueError:
        return 90


def _stamp(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
        return stamp.astimezone(timezone.utc) if stamp and stamp.tzinfo else None
    except (ValueError, OverflowError):
        return None


def note_activity(db, watch_id: str, items: list[dict]) -> str | None:
    """Remember the newest transfer time (also during the baseline); return the previous value."""
    ensure_schema(db)
    row = db.execute("SELECT last_activity_at FROM monitor_behaviour_state WHERE watch_id=?", (watch_id,)).fetchone()
    previous = row["last_activity_at"] if row else None
    stamps = [s for s in (_stamp(t.get("timestamp")) for t in items) if s]
    if previous and _stamp(previous):
        stamps.append(_stamp(previous))
    if stamps:
        db.execute("INSERT INTO monitor_behaviour_state (watch_id, last_activity_at) VALUES (?,?) "
                   "ON CONFLICT(watch_id) DO UPDATE SET last_activity_at=excluded.last_activity_at",
                   (watch_id, max(stamps).isoformat()))
    return previous


def _unread_since(db, watch_id: str, since: datetime) -> bool:
    """Is there a check of this watch, later than this time, that could not read everything and has not been read again?"""
    return any((stamp := _stamp(r[0])) and stamp >= since for r in db.execute(
        "SELECT created_at FROM monitor_alerts WHERE watch_id=? AND alert_type='coverage_gap' AND status!='resolved'", (watch_id,)))


def analyse(db, watch, events: list[tuple[dict, dict]], previous_activity: str | None, threshold, now=None, gap: bool = False) -> int:
    """events: (transfer, info) pairs for new, non-noise transfers of this check. gap: this check did not read everything. Returns alerts raised."""
    from app.intel.monitoring import _raise_alert
    ensure_schema(db)
    raised = 0
    now = now or datetime.now(timezone.utc)
    # Only dated evidence can support elapsed time or UTC daily counts.
    dated = sorted(((stamp, t, info) for t, info in events if (stamp := _stamp(t.get("timestamp")))),
                   key=lambda event: event[0])
    previous = _stamp(previous_activity)
    if dated and previous:
        first_at, first, info = dated[0]
        idle = first_at - previous
        # Transfers that were missed look like a quiet time, so nothing is claimed while a gap is open (S6.14.02).
        if idle >= timedelta(days=dormant_days()) and not gap and not _unread_since(db, watch["id"], previous):
            raised += _raise_alert(db, watch, "dormant_reactivated",
                                   f"Wallet active again after {idle.days} days between observed transfers",
                                   {**info, "idle_days": idle.days, "minimum_idle_days": dormant_days(), "previous_activity": previous_activity, "note": NOTE},
                                   first["tx_hash"])
    per_day: dict[str, int] = {}
    for stamp, _, _ in dated:
        day = stamp.date().isoformat()
        per_day[day] = per_day.get(day, 0) + 1
    for day, count in per_day.items():
        db.execute("INSERT INTO monitor_daily_activity (watch_id, day, transfers) VALUES (?,?,?) "
                   "ON CONFLICT(watch_id, day) DO UPDATE SET transfers=transfers+excluded.transfers",
                   (watch["id"], day, count))
        history = [r[0] for r in db.execute(
            "SELECT transfers FROM monitor_daily_activity WHERE watch_id=? AND day<? AND day>=? ORDER BY day DESC",
            (watch["id"], day, (datetime.fromisoformat(day) - timedelta(days=30)).date().isoformat()))]
        total = db.execute("SELECT transfers FROM monitor_daily_activity WHERE watch_id=? AND day=?",
                           (watch["id"], day)).fetchone()[0]
        if len(history) >= 7:
            average = sum(history) / len(history)
            limit = max(20, 5 * average)
            if total >= limit:
                raised += _raise_alert(db, watch, "velocity_spike", f"Unusual activity: {total} transfers on {day}",
                                       {"day": day, "transfers": total, "average_active_day": round(average, 1),
                                        "limit": round(limit, 1), "baseline_days": len(history), "note": NOTE}, f"velocity:{day}")
    if threshold is not None:     # one amount for every asset, or a function that gives the amount for a transfer
        ordered = sorted(events, key=lambda event: _stamp(event[0].get("timestamp")) or now)
        groups = {}
        for t, _ in ordered:
            direction, kind = t.get("direction"), t.get("kind")
            asset, contract = t.get("asset"), t.get("contract")
            if direction not in ("in", "out") or kind not in ("native", "token"):
                continue
            if not isinstance(asset, str) or not asset.strip():
                continue
            if kind == "token" and (not isinstance(contract, str) or not contract.strip()):
                continue
            # Token symbols can be shared by unrelated contracts. Preserve case on non-EVM chains.
            limit = threshold(t) if callable(threshold) else threshold
            if limit is None:
                continue
            low = Decimal(limit) * Decimal("0.8")
            key = (direction, kind, asset, contract if kind == "token" else None, limit)
            try:
                amount = Decimal(str(t.get("amount")))
            except InvalidOperation:
                continue
            if amount.is_finite() and low <= amount < limit:
                groups.setdefault(key, []).append(t["tx_hash"])
        for (direction, kind, asset, contract, limit), hashes in groups.items():
            if len(hashes) < 3:
                continue
            raised += _raise_alert(db, watch, "possible_structuring",
                                   f"{len(hashes)} {'incoming' if direction == 'in' else 'outgoing'} {asset} transfers "
                                   f"just under the {limit} threshold",
                                   {"direction": direction, "asset": asset, "contract": contract, "kind": kind,
                                    "transfer_count": len(hashes), "transfers": hashes[:20],
                                    "threshold": str(limit), "band": "80% inclusive to 100% exclusive", "note": NOTE},
                                   f"struct:{direction}:{kind}:{asset}:{contract or ''}:{hashes[0]}")
    raised += _flow_alerts(db, watch, dated, now)
    raised += _coordinated_alerts(db, watch, dated)
    hour_ago = (now - timedelta(hours=1)).isoformat()
    # Low-severity alerts (activity, new counterparty) are routine and never count towards a correlation.
    types = [r[0] for r in db.execute(
        "SELECT DISTINCT alert_type FROM monitor_alerts WHERE watch_id=? AND created_at>=? AND severity<>'low' "
        "AND alert_type NOT IN ('coverage_gap','correlated_alerts')", (watch["id"], hour_ago))]
    if len(types) >= 3:
        raised += _raise_alert(db, watch, "correlated_alerts", f"{len(types)} different alert types within one hour",
                               {"alert_types": sorted(types), "window": "60 minutes", "note": NOTE},
                               "corr:" + now.strftime("%Y-%m-%dT%H"))
    return raised
