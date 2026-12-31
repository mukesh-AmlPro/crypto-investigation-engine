"""Financial-crime behavioural profile ("DNA") of a wallet sample (roadmap S7.15).

Describes how the sampled transfers behave, without judging them: activity by hour (UTC) and weekday, asset mix,
counterparty concentration (Herfindahl index and top-3 share), velocity (transfers per active day), flow balance
(share of value in vs out per asset) and typical time an incoming amount stays before the next outgoing transfer.
Peer comparison is against fixed reference ranges written in the methodology, not other customers' data. A profile
is context for an investigator; it is not a risk score and not evidence of crime.
"""
from collections import Counter
from datetime import datetime
from statistics import median

from app.intel.poisoning import _identity
from app.intel.burn_addresses import is_nobody

METHODOLOGY = "dna-1 (2026-12-18)"


def _dt(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _amt(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def profile(items: list[dict], address: str) -> dict:
    rows = [t for t in items if t.get("direction") in ("in", "out") and _dt(t.get("timestamp"))]
    if len(rows) < 3:
        return {"methodology": METHODOLOGY, "sample_transfers": len(rows), "status": "not enough dated transfers (needs 3)"}
    times = sorted(_dt(t["timestamp"]) for t in rows)
    hours, days = Counter(t.hour for t in times), Counter(t.strftime("%a") for t in times)
    assets = Counter(str(t.get("asset") or "?") for t in rows)
    own = _identity(address)
    cps = Counter(str((t.get("to_address") if t["direction"] == "out" else t.get("from_address")) or "?") for t in rows
                  if _identity(str(other := (t.get("to_address") if t["direction"] == "out" else t.get("from_address")) or "")) != own and not is_nobody(other))
    total_cp = sum(cps.values()) or 1
    hhi = round(sum((n / total_cp) ** 2 for n in cps.values()), 3)
    top3 = round(sum(n for _, n in cps.most_common(3)) / total_cp, 3)
    active_days = len({t.date() for t in times})
    flow: dict[str, dict] = {}
    for t in rows:
        f = flow.setdefault(str(t.get("asset") or "?"), {"in": 0.0, "out": 0.0})
        f[t["direction"]] += _amt(t.get("amount"))
    holds = []
    seq = sorted(rows, key=lambda t: _dt(t["timestamp"]))
    for i, t in enumerate(seq):
        if t["direction"] == "in":
            nxt = next((u for u in seq[i + 1:] if u["direction"] == "out" and u.get("asset") == t.get("asset")), None)
            if nxt:
                holds.append((_dt(nxt["timestamp"]) - _dt(t["timestamp"])).total_seconds() / 3600)
    night = sum(n for h, n in hours.items() if h < 6)
    notes = []
    if hhi >= 0.5:
        notes.append("Activity is concentrated on very few counterparties (typical of a single service relationship or a pass-through).")
    if holds and median(holds) < 1:
        notes.append("Incoming amounts usually leave within an hour.")
    if len(rows) / active_days >= 20:
        notes.append("High velocity: 20 or more transfers per active day.")
    return {"methodology": METHODOLOGY, "sample_transfers": len(rows), "period": [times[0].isoformat(), times[-1].isoformat()],
            "hour_of_day_utc": dict(sorted(hours.items())), "weekday": dict(days), "night_share_utc_00_06": round(night / len(rows), 3),
            "asset_mix": dict(assets.most_common(10)), "counterparties": len(cps), "counterparty_hhi": hhi, "top3_counterparty_share": top3,
            "transfers_per_active_day": round(len(rows) / active_days, 2),
            "flow_by_asset": {k: {"in": round(v["in"], 8), "out": round(v["out"], 8)} for k, v in list(flow.items())[:10]},
            "median_hours_before_next_out": round(median(holds), 2) if holds else None, "observations": notes,
            "note": "Describes the sampled transfers only. Context for an investigator, not a risk score or evidence of crime."}
