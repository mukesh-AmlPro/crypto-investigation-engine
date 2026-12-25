"""Where to start reading a wallet's history when only a past period is wanted (S2.12, S3.7).

Every source lists the newest transfers first, and a trace or a download reads a few pages. A wallet that became busy later (thieves' wallets collect
thousands of spam transfers) then shows nothing of the period that was asked for. EVM explorers and TronGrid can start at an older point, so they do.
"""
import asyncio
from datetime import datetime, time, timezone

from app.chains.base import ChainError

SECONDS = 20
CANNOT = ("This network's source can only be read from the newest transfer backwards. For a busy wallet, transfers inside the chosen period can be missing.")
NOT_FOUND = "The block of the end date could not be found, so histories were read from the newest transfer backwards. Transfers inside the chosen period can be missing."


def end_of(value: str | None) -> datetime | None:
    """The last moment of a period: a bare date means the whole day."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if len(value.strip()) == 10:
        moment = datetime.combine(moment.date(), time(23, 59, 59))
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment.astimezone(timezone.utc)


async def start(adapter, date_to: str | None) -> dict:
    """{"cursor": where every history starts or None, "note": what to tell the user or None}."""
    moment = end_of(date_to)
    if moment is None or moment >= datetime.now(timezone.utc):
        return {"cursor": None, "block": None, "note": None}
    day = moment.strftime("%Y-%m-%d %H:%M UTC")
    if hasattr(adapter, "cursor_until"):
        return {"cursor": adapter.cursor_until(moment), "block": None, "note": f"Each history was read backwards from {day}. Newer transfers were not read."}
    if not hasattr(adapter, "cursor_before"):
        return {"cursor": None, "block": None, "note": CANNOT}
    from app.intel.historical_balance import _latest, _Reader, block_at  # here, because that module needs parts of the wallet page
    try:
        async def find():
            return await block_at(_Reader(adapter), int(moment.timestamp()), await _latest(adapter))
        block = (await asyncio.wait_for(find(), SECONDS))["block"]
    except (ChainError, ValueError, TypeError, KeyError, asyncio.TimeoutError):
        return {"cursor": None, "block": None, "note": NOT_FOUND}
    return {"cursor": adapter.cursor_before(block), "block": block, "note": f"Each history was read backwards from block {block} ({day}). Newer transfers were not read."}
