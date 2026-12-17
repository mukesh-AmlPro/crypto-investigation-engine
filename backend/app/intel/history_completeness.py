"""Historical data completeness calculator (roadmap S2.16.02).

How much of an address's history did AMLPro actually read? The calculator walks a bounded number of history pages
and compares what it read with the total the provider itself reports for the address, where it reports one (for
example Esplora and other UTXO explorers give a transaction count with the balance).

  COMPLETE          the provider has no further page and either the counts match or no total is reported
  PARTIAL           more pages exist, or fewer transactions were read than the provider reports
  UNVERIFIED        more pages exist and the provider reports no total, so the share read cannot be stated
  INCONSISTENT      more transactions were read than the provider's own total (the sources disagree)

The percentage is transactions read / provider-reported transactions; nothing is estimated when no total exists.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.auth import get_current_user
from app.chains.base import ChainError
from app.chains.registry import ORDER, get_adapter
from app.entitlements import finish as finish_search, reserve as reserve_search

router = APIRouter(prefix="/intel/completeness", tags=["Data quality"])
MAX_PAGES = 10


async def calculate(network: str, address: str, pages: int = 5) -> dict:
    adapter = get_adapter(network)
    address = adapter.validate(address)
    reported, reported_note = None, None
    try:
        bal = await adapter.balance(address)
        value = bal.get("transaction_count")
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            reported = value
    except ChainError as exc:
        reported_note = f"provider total unavailable: {' '.join(str(exc).split())[:160]}"
    hashes, cursor, read_pages, exhausted, earliest, error = set(), None, 0, False, None, None
    seen_cursors = set()
    while read_pages < max(1, min(pages, MAX_PAGES)):
        try:
            page = await adapter.history(address, 50, cursor) if cursor else await adapter.history(address, 50)
        except ChainError as exc:
            error = " ".join(str(exc).split())[:200]
            break
        read_pages += 1
        for t in page.get("items", []):
            if t.get("tx_hash"):
                hashes.add(str(t["tx_hash"]).lower())
            stamp = t.get("timestamp")
            if stamp and (earliest is None or stamp < earliest):
                earliest = stamp
        cursor = page.get("next_cursor")
        if not cursor or cursor in seen_cursors:
            exhausted = not cursor
            break
        seen_cursors.add(cursor)
    read = len(hashes)
    if reported is not None and read > reported:
        status = "INCONSISTENT"
    elif exhausted and (reported is None or read >= reported):
        status = "COMPLETE"
    elif reported is not None:
        status = "PARTIAL"
    else:
        status = "UNVERIFIED"
    share = round(100 * min(read, reported) / reported, 1) if reported else (100.0 if status == "COMPLETE" and read == 0 and reported == 0 else None)
    return {"network": network, "address": address, "status": status, "transactions_read": read,
            "provider_reported_transactions": reported, "percent_read": share, "pages_read": read_pages,
            "history_exhausted": exhausted, "earliest_transfer_seen": earliest, "history_error": error,
            "provider_total_note": reported_note,
            "note": "Counts unique transaction hashes read from the provider's history pages against the total the "
                    "provider reports for the address. Where no total is reported, no percentage is estimated."}


@router.get("/{network}/{address}")
async def completeness(network: str = Path(..., pattern=r"^[a-z0-9-]{2,40}$"),
                       address: str = Path(..., min_length=2, max_length=130),
                       pages: int = Query(default=5, ge=1, le=MAX_PAGES), user=Depends(get_current_user)):
    if network not in ORDER:
        raise HTTPException(status_code=404, detail="Unknown network")
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await calculate(network, address, pages)
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, result["pages_read"] > 0)
    return result
