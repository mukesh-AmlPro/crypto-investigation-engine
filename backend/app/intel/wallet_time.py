"""A wallet's relationships over time, and its newest activity against its own past (roadmap S3.18.01 and S7.15.09).

Computed from the history that was already read; nothing is requested. Everything is measured from the wallet's newest transfer, not from
today, so a quiet wallet is not described as having ended all its relationships. Spam rows are left out. The limits are design choices that
have not been calibrated. A lead for an investigator, never a risk score.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from statistics import median

from app.intel.poisoning import _identity, is_noise

RECENT = timedelta(days=30)
MIN_PAST = timedelta(days=14)     # the earlier part must cover at least this
MIN_ROWS = 10                     # dated transfers needed in each part
CHANGE = 3                        # a figure is named when it is this many times higher or lower
MAX_SHOWN = 25
NOTE = ("Measured from the wallet's newest transfer in the history that was read. An address is not a person, and contact does not show control "
        "or intent. A change can have ordinary reasons. The limits are design choices, not calibrated.")
PARTIAL = "Only part of the history was read, so an earlier or later contact may exist."


def _when(value):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _amount(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and number > 0 else None
    except (InvalidOperation, ValueError):
        return None


def _rows(items: list[dict], address: str) -> list[tuple]:
    out = []
    for t in items:
        at, direction = _when(t.get("timestamp")), t.get("direction")
        if at is None or direction not in ("in", "out") or is_noise(t):
            continue
        other = t.get("from_address") if direction == "in" else t.get("to_address")
        out.append((at, direction, other if other and other != "coinbase" else None, t))
    return sorted(out, key=lambda r: r[0])


def relationships(rows: list[tuple], complete: bool) -> dict:
    newest, oldest = rows[-1][0], rows[0][0]
    groups = defaultdict(list)
    for row in rows:
        if row[2]:
            groups[row[2]].append(row)
    out = []
    for other, found in groups.items():
        first, last = found[0][0], found[-1][0]
        gaps = [b[0] - a[0] for a, b in zip(found, found[1:])]
        if len(found) == 1:
            phase = "single contact"
        elif first > newest - RECENT and newest - oldest > RECENT:
            phase = "new"
        elif last < newest - RECENT:
            phase = "ended"
        else:
            phase = "current"
        out.append({"address": other, "phase": phase, "first_at": first.isoformat(), "last_at": last.isoformat(), "days": (last - first).days,
                    "transfers": len(found), "in_count": sum(r[1] == "in" for r in found), "out_count": sum(r[1] == "out" for r in found),
                    "started_with": "received" if found[0][1] == "in" else "sent", "longest_pause_days": max(gaps).days if gaps else None})
    counts = defaultdict(int)
    for r in out:
        counts[r["phase"]] += 1
    order = {"new": 0, "ended": 1, "current": 2, "single contact": 3}
    out.sort(key=lambda r: (order[r["phase"]], -r["transfers"], r["address"]))
    return {"counts": dict(counts), "items": out[:MAX_SHOWN], "omitted": max(0, len(out) - MAX_SHOWN), "warning": None if complete else PARTIAL}


def _measures(rows: list[tuple], days: float, known: set | None) -> dict:
    asset_rows = defaultdict(list)
    for _, _, _, t in rows:
        amount = _amount(t.get("amount"))
        if amount is not None:
            asset_rows[(str(t.get("asset") or "?"), _identity(str(t.get("contract") or "")))].append(amount)
    others = {r[2] for r in rows if r[2]}
    return {"transfers": len(rows), "days": round(days, 1), "per_day": round(len(rows) / days, 3),
            "sent_share": round(sum(r[1] == "out" for r in rows) / len(rows), 3), "addresses": len(others),
            "new_address_share": round(len(others - known) / len(others), 3) if known is not None and others else None,
            "night_share": round(sum(r[0].hour < 6 for r in rows) / len(rows), 3), "assets": asset_rows}


def baseline(rows: list[tuple]) -> dict:
    newest, oldest = rows[-1][0], rows[0][0]
    cut = newest - RECENT
    past, recent = [r for r in rows if r[0] <= cut], [r for r in rows if r[0] > cut]
    if cut - oldest < MIN_PAST or len(past) < MIN_ROWS or len(recent) < MIN_ROWS:
        return {"available": False, "reason": f"Needs at least {MIN_ROWS} transfers in the newest {RECENT.days} days and {MIN_ROWS} spread over at least "
                                              f"{MIN_PAST.days} days before. Read: {len(recent)} and {len(past)}, over {(newest - oldest).days} days."}
    before = _measures(past, (cut - oldest).total_seconds() / 86400, None)
    now = _measures(recent, RECENT.days, {r[2] for r in past if r[2]})
    old_assets, new_assets = before.pop("assets"), now.pop("assets")
    changes = []

    def compare(what, old, new, unit=""):
        if old and new and (new >= CHANGE * old or old >= CHANGE * new):
            higher = new > old
            changes.append({"what": what, "before": str(old), "now": str(new), "unit": unit, "times": str(round(new / old if higher else old / new, 1)),
                            "direction": "higher" if higher else "lower"})
    compare("transfers a day", before["per_day"], now["per_day"])
    for key in sorted(set(old_assets) & set(new_assets), key=lambda k: -len(new_assets[k])):
        if min(len(old_assets[key]), len(new_assets[key])) >= 5:
            compare("usual (median) amount", median(old_assets[key]), median(new_assets[key]), key[0][:40])
    if now["new_address_share"] is not None and now["new_address_share"] >= 0.8 and now["addresses"] >= 5:
        changes.append({"what": "addresses not seen before", "before": None, "now": f"{round(now['new_address_share'] * 100)}%", "unit": "", "times": None,
                        "direction": "higher"})
    if abs(before["night_share"] - now["night_share"]) >= 0.5:
        changes.append({"what": "share of transfers between 00:00 and 06:00 UTC", "before": f"{round(before['night_share'] * 100)}%",
                        "now": f"{round(now['night_share'] * 100)}%", "unit": "", "times": None,
                        "direction": "higher" if now["night_share"] > before["night_share"] else "lower"})
    return {"available": True, "split_at": cut.isoformat(), "before": before, "now": now, "changes": changes[:8]}


def view(items: list[dict], address: str, complete: bool) -> dict:
    rows = _rows(items, address)
    if not rows:
        return {"available": False, "reason": "No dated transfers were read.", "note": NOTE}
    return {"available": True, "from": rows[0][0].isoformat(), "to": rows[-1][0].isoformat(), "transfers": len(rows), "complete_history": complete,
            "relationships": relationships(rows, complete), "baseline": baseline(rows), "note": NOTE}
