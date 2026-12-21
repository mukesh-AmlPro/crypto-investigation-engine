"""Behavioural and multi-event detection for watched wallets (roadmap S6.14).

Single-transfer rules (sanctions, labels, size, new counterparty) live in app.intel.monitoring. This module looks at
patterns across transfers and alerts, using only transfers monitoring already read and alerts it already raised:

  dormant_reactivated   first new transfer after at least AMLPRO_DORMANT_DAYS (default 90) without activity
  velocity_spike        today's transfers reach max(20, 5 x the wallet's average active day over the last 30 days),
                        once at least 7 earlier active days give a baseline
  possible_structuring  3 or more transfers in one check, same direction and fungible asset, each between 80% and 100% of the
                        investigator's large-transfer threshold
  correlated_alerts     3 or more different medium-or-higher alert types on the wallet within one hour

Each is labelled a lead, never a finding. Transfers flagged as address-poisoning noise are ignored. Day buckets are
UTC dates of the provider-reported transfer timestamps.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

NOTE = "Behavioural pattern from observed transfers; a lead for review, not evidence of wrongdoing."


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_behaviour_state (
        watch_id TEXT PRIMARY KEY, last_activity_at TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_daily_activity (
        watch_id TEXT NOT NULL, day TEXT NOT NULL, transfers INTEGER NOT NULL, PRIMARY KEY (watch_id, day))""")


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


def analyse(db, watch, events: list[tuple[dict, dict]], previous_activity: str | None, threshold, now=None) -> int:
    """events: (transfer, info) pairs for new, non-noise transfers of this check. Returns alerts raised."""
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
        if idle >= timedelta(days=dormant_days()):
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
    if threshold is not None:
        ordered = sorted(events, key=lambda event: _stamp(event[0].get("timestamp")) or now)
        low = Decimal(threshold) * Decimal("0.8")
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
            key = (direction, kind, asset, contract if kind == "token" else None)
            try:
                amount = Decimal(str(t.get("amount")))
            except InvalidOperation:
                continue
            if amount.is_finite() and low <= amount < threshold:
                groups.setdefault(key, []).append(t["tx_hash"])
        for (direction, kind, asset, contract), hashes in groups.items():
            if len(hashes) < 3:
                continue
            raised += _raise_alert(db, watch, "possible_structuring",
                                   f"{len(hashes)} {'incoming' if direction == 'in' else 'outgoing'} {asset} transfers "
                                   f"just under the {threshold} threshold",
                                   {"direction": direction, "asset": asset, "contract": contract, "kind": kind,
                                    "transfer_count": len(hashes), "transfers": hashes[:20],
                                    "threshold": str(threshold), "band": "80% inclusive to 100% exclusive", "note": NOTE},
                                   f"struct:{direction}:{kind}:{asset}:{contract or ''}:{hashes[0]}")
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
