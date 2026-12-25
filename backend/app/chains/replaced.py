"""Rows of a replaced (reorganised) block in an explorer's address history (roadmap S2.12).

Seen live on Routescan: one transaction is listed in two blocks, once with another amount, so sums are too high. A transaction is in one block
only. The receipt that a node gives names it, and rows of another block are dropped where the same list also has rows of the real one. Several
transfers of one transaction in one block are normal and stay. Without an answer nothing is dropped: the rows are marked and the note says so.
"""
import asyncio
from collections import defaultdict

from app.chains.base import ChainError, ts_iso

MAX_ASKED, SECONDS = 6, 5.0  # transactions per call, and seconds for all of them together
FIELD = "block_unconfirmed"  # the mark on a transfer


async def _real(adapter, tx: str, places: set) -> tuple | None:
    """(block, time) of a transaction as a node has it; None when that is not one of ``places``."""
    receipt = await adapter.rpc("eth_getTransactionReceipt", [tx])
    if str(receipt["transactionHash"]).lower() != tx:
        return None
    here = {p for p in places if p[0] == int(receipt["blockNumber"], 16)}
    if len(here) > 1:  # two blocks of one height: only the time tells them apart
        header = await adapter.rpc("eth_getBlockByNumber", [receipt["blockNumber"], False])
        here = {p for p in here if p[1] == ts_iso(int(header["timestamp"], 16))}
    return next(iter(here), None)


async def settle(adapter, rows: list, where, seconds: float = SECONDS) -> tuple[list, dict]:
    """(rows to keep, what was found). ``where(row)`` gives (list, transaction, block, time)."""
    placed, seen = [], defaultdict(set)
    for row in rows:
        kind, tx, block, when = where(row)
        try:
            place = (int(block), ts_iso(when)) if tx and when and block not in (None, "") else None
        except (TypeError, ValueError, OverflowError, OSError):
            place = None
        placed.append((row, (kind, str(tx).lower()), place))
        if place:
            seen[str(tx).lower()].add(place)
    twice = {tx: places for tx, places in seen.items() if len(places) > 1}
    if not twice:
        return rows, {"dropped": 0, "settled": [], "open": []}
    tasks = {tx: asyncio.create_task(_real(adapter, tx, twice[tx])) for tx in list(twice)[:MAX_ASKED]}
    try:
        await asyncio.wait(tasks.values(), timeout=max(0.0, seconds))
    finally:
        for task in tasks.values():
            task.cancel()
    real = {}
    for tx, answer in zip(tasks, await asyncio.gather(*tasks.values(), return_exceptions=True)):
        if isinstance(answer, tuple):
            real[tx] = answer
        elif isinstance(answer, Exception) and not isinstance(answer, (ChainError, KeyError, TypeError, ValueError, OverflowError, OSError)):
            raise answer
    has_real = {key for _, key, place in placed if place and real.get(key[1]) == place}
    kept = [(row, key[1], place) for row, key, place in placed if key[1] not in real or place in (None, real[key[1]]) or key not in has_real]
    unsettled = {tx for _, tx, place in kept if tx in twice and (tx not in real or place != real[tx])}
    return [row for row, _, _ in kept], {"dropped": len(rows) - len(kept), "settled": sorted(set(real) - unsettled), "open": sorted(unsettled)}


def text(found: dict) -> str:
    """The sentences for the coverage note; empty when nothing was found."""
    out, opened = "", found["open"]
    if found["dropped"]:
        out = (f"{found['dropped']} row(s) of a replaced block (chain reorganisation) were left out: the source listed the same transaction in two "
               "blocks, and a node's receipt named the real one.")
    if opened:
        out += (f" The source lists {len(opened)} transaction(s) with two different blocks or times, and it could not be settled which rows are real. "
                f"All are kept and marked, so sums can be too high: {', '.join(opened[:5])}{' and more' if len(opened) > 5 else ''}.")
    return out.strip()


def mark(items: list, found: dict) -> None:
    for t in items:
        if str(t.get("tx_hash")).lower() in found["open"]:
            t[FIELD] = True
        else:
            t.pop(FIELD, None)


async def settle_pages(adapter, items: list, pages: list, note: str | None, seconds: float = SECONDS) -> tuple[list, dict, str | None]:
    """The same for a history of several pages, where the two blocks can be on two pages: (items, what was found in all, coverage note)."""
    before = [p["replaced_blocks"] for p in pages if p.get("replaced_blocks")]
    across = {"dropped": 0, "settled": [], "open": []}
    if getattr(adapter, "family", None) == "EVM" and (len(pages) > 1 or not before):
        items, across = await settle(adapter, items, lambda t: (t.get("kind"), t.get("tx_hash"), t.get("block"), t.get("timestamp")), seconds)
        mark(items, across)
    else:
        across["open"] = [tx for b in before for tx in b["open"]]
    for b in before:
        note = (note or "").replace(text(b), "").strip() if text(b) else note
    found = {"dropped": across["dropped"] + sum(b["dropped"] for b in before), "open": across["open"], "across_pages": across["dropped"],
             "settled": sorted({tx for b in [*before, across] for tx in b["settled"]} - set(across["open"]))}
    return items, found, " ".join(x for x in (note, text(found)) if x) or note
