"""How much a wallet's risk result can mean, given how much history there is (roadmap S7.15.08).

A new or nearly unused wallet has little to assess, so a low score says "little is known", not "safe". This notice never changes
the score. It separates two cases that look alike: a wallet that really is new (complete history was read) and one whose age is
unknown because only recent transfers were read.
"""
from __future__ import annotations

from datetime import datetime, timezone

NEW_DAYS = 30
FEW_TRANSFERS = 5


def _time(value) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def assess(*, transfers: int, first_seen, last_seen, complete_history, now: datetime | None = None) -> dict | None:
    """None when there is enough history for the notice to add nothing."""
    now, first, last = now or datetime.now(timezone.utc), _time(first_seen), _time(last_seen)
    close = " A low score here means little is known, not that the wallet is safe."
    if transfers <= 0:
        if complete_history is True:
            return {"level": "unused", "text": "No transfers were found for this wallet." + close}
        return {"level": "no_history", "text": "No transfers could be read, so the wallet's activity is unknown." + close}
    if complete_history is True:
        age = max(0, (now - first).days) if first else None
        if (age is not None and age < NEW_DAYS) or transfers < FEW_TRANSFERS:
            since = f", the first {_count(age, 'day')} ago" if age is not None else ""
            return {"level": "new_or_little_used", "text": f"The full history is only {_count(transfers, 'transfer')}{since}." + close}
        return None
    span = (last - first).days if first and last else None
    if transfers < FEW_TRANSFERS or span is None or span < NEW_DAYS:
        covers = f" covering {_count(max(span, 0), 'day')}" if span is not None else ""
        return {"level": "age_unknown", "text": f"Only {_count(transfers, 'recent transfer')}{covers} were read and older history may exist, "
                                                "so the wallet's age is unknown. Load more history before relying on the score."}
    return None
