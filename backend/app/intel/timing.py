"""Wallet timing workbench: 7×24 UTC activity and gap statistics, per transfer or per transaction (roadmap S3.18.02; IOC T01, T03).

Works on the transfer sample the wallet page has already read; it asks no provider. Two grains are kept apart, because one
transaction can carry several transfers: "transfer" counts every dated movement, "transaction" counts each transaction hash once
(at its earliest time). Times are converted to UTC whatever time zone the input or the host uses; a time without a zone is read as UTC.

Gap statistics are over the gaps between consecutive events, sorted by time: minimum, maximum, mean, median (the true median, so the
mean of the two middle values for an even count) and P90 (nearest rank: the smallest gap with at least 90% of gaps at or below it).
With one event there is no gap, so every statistic is "not available", never 0. A zero cell of the grid means no event in the
sample that was read, not that the wallet was quiet: the history read may be incomplete, which the note says.

Timing describes a sample. It says nothing about where a person lives, their nationality or common control.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from statistics import mean, median

METHODOLOGY = "timing-1 (2027-01-01)"
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
NOTE = ("Counts of the transfers that were read, in UTC. A zero means no event in this sample, not a quiet wallet; the history read may be "
        "incomplete. Timing does not show where someone lives, who they are or that wallets are controlled together.")


def utc(value) -> datetime | None:
    """A UTC datetime from an ISO text, a datetime or Unix seconds; None when it cannot be read."""
    try:
        if isinstance(value, datetime):
            moment = value
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            moment = datetime.fromtimestamp(value, timezone.utc)
        else:
            moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return (moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment).astimezone(timezone.utc)


def p90(values: list[float]) -> float | None:
    """Nearest-rank 90th percentile of the values; None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(1, math.ceil(0.9 * len(ordered))) - 1]


def gap_stats(moments: list[datetime]) -> dict:
    ordered = sorted(moments)
    gaps = [(b - a).total_seconds() for a, b in zip(ordered, ordered[1:])]
    base = {"events": len(ordered), "gaps": len(gaps), "unit": "seconds",
            "first_activity": ordered[0].isoformat() if ordered else None, "last_activity": ordered[-1].isoformat() if ordered else None}
    if not gaps:
        return {**base, "min": None, "max": None, "mean": None, "median": None, "p90": None,
                "not_available": "Fewer than two events, so there is no gap to measure."}
    return {**base, "min": min(gaps), "max": max(gaps), "mean": round(mean(gaps), 3), "median": median(gaps), "p90": p90(gaps), "not_available": None}


def grid(moments: list[datetime]) -> dict:
    cells = [[0] * 24 for _ in WEEKDAYS]
    for moment in moments:
        cells[moment.weekday()][moment.hour] += 1
    return {"weekdays": list(WEEKDAYS), "hours": list(range(24)), "counts": cells, "denominator": len(moments)}


def view(items: list[dict]) -> dict:
    """Both grains for a list of transfer records (each with timestamp and tx_hash)."""
    transfers, first_by_tx, undated = [], {}, 0
    for item in items or []:
        moment = utc(item.get("timestamp")) if isinstance(item, dict) else None
        if moment is None:
            undated += 1
            continue
        transfers.append(moment)
        tx = str(item.get("tx_hash") or "").strip().lower()
        if tx:
            first_by_tx[tx] = min(first_by_tx.get(tx, moment), moment)
    transactions = list(first_by_tx.values())
    return {"methodology": METHODOLOGY, "note": NOTE, "undated_records_left_out": undated,
            "transfer": {"grid": grid(transfers), "gaps": gap_stats(transfers)},
            "transaction": {"grid": grid(transactions), "gaps": gap_stats(transactions),
                            "without_hash_left_out": len(transfers) - sum(1 for i in items or [] if isinstance(i, dict) and utc(i.get("timestamp")) and str(i.get("tx_hash") or "").strip())}}
