"""Flag history rows that look like address-poisoning spam (S3.6 follow-up).

Address poisoning fills a wallet's history with tiny or zero-value transfers from addresses that copy the first and
last characters of a real counterparty, hoping the owner later copies the wrong address. These rows are noise for
an investigation: they create fake "relationships" and hide real deposits.

Two signals, both labelled "possible" because they are heuristics:
- zero_value: the transfer moved nothing (amount 0).
- lookalike_address: the counterparty shares its first 4 and last 4 characters with another counterparty in the same
  page. In each look-alike group the address with the most transfers is treated as the real one; the others are
  flagged. A tie flags none.

Rows are only annotated (``flags``), never removed: the analyst still sees everything. Clustering ignores flagged rows.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation

FLAGS = {"zero_value": "Zero-value transfer (common in address-poisoning spam)",
         "lookalike_address": "Counterparty imitates another counterparty's address (possible address poisoning)"}


def _key(address: str) -> str | None:
    a = address[2:] if address[:2].lower() == "0x" else address
    if len(a) < 16:
        return None
    hexlike = all(c in "0123456789abcdefABCDEF" for c in a)
    a = a.lower() if hexlike else a
    return a[:4] + "…" + a[-4:]


def _is_zero(amount) -> bool:
    try:
        return amount not in (None, "") and Decimal(str(amount)) == 0
    except InvalidOperation:
        return False


def annotate(address: str, items: list[dict]) -> int:
    """Add ``flags`` to suspicious rows in place; return how many rows were flagged."""
    own = (address or "").lower()
    counts: dict[str, int] = defaultdict(int)
    for t in items:
        cp = t.get("to_address") if t.get("direction") == "out" else t.get("from_address")
        if isinstance(cp, str) and cp.lower() != own:
            counts[cp] += 1
    groups: dict[str, list[str]] = defaultdict(list)
    for cp in counts:
        k = _key(cp)
        if k:
            groups[k].append(cp)
    fakes = set()
    for members in groups.values():
        distinct = {m.lower() for m in members}
        if len(distinct) < 2:
            continue
        ranked = sorted(members, key=lambda m: counts[m], reverse=True)
        if counts[ranked[0]] == counts[ranked[1]]:
            continue
        fakes.update(m for m in ranked[1:] if m.lower() != ranked[0].lower())
    flagged = 0
    for t in items:
        cp = t.get("to_address") if t.get("direction") == "out" else t.get("from_address")
        flags = []
        if _is_zero(t.get("amount")):
            flags.append("zero_value")
        if cp in fakes:
            flags.append("lookalike_address")
        if flags:
            t["flags"] = flags
            flagged += 1
    return flagged


def is_flagged(item: dict) -> bool:
    return bool(item.get("flags"))
