"""Incremental transaction synchronisation (roadmap S2.12.01).

Re-opening a wallet used to read its history pages from the provider again from scratch. This module keeps the
transfers already read for an address (public blockchain data, newest first, at most MAX_ITEMS per address, kept
for AMLPRO_HISTORY_SYNC_DAYS, default 7) and on the next sync reads only from the newest page until it reaches a
transfer it already holds, then merges. A full refresh is forced when the stored copy is older than the retention
window or the provider's newest page shares nothing with it after MAX_NEW_PAGES pages (a gap: the stored copy is
then replaced, never silently joined across a hole).

Provider rows are stored as the adapter normalised them; provider source and URL stay on each row. Nothing here is
tenant data, and nothing is shared beyond what any user could fetch from the same public source.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.auth import get_current_user
from app.chains.base import ChainError
from app.chains.registry import ORDER, get_adapter
from app.db import connect
from app.entitlements import finish as finish_search, reserve as reserve_search

router = APIRouter(prefix="/intel/history-sync", tags=["Data quality"])
MAX_ITEMS = 2000
MAX_NEW_PAGES = 5


def retention_days() -> int:
    try:
        return max(1, min(30, int(os.getenv("AMLPRO_HISTORY_SYNC_DAYS", "7"))))
    except ValueError:
        return 7


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS address_history_sync (
        network TEXT NOT NULL, address TEXT NOT NULL, items_json TEXT NOT NULL, complete INTEGER NOT NULL,
        oldest_cursor TEXT, synced_at TEXT NOT NULL, PRIMARY KEY (network, address))""")


def _key(t: dict) -> tuple:
    return (str(t.get("tx_hash") or "").lower(), t.get("kind") or "native", str(t.get("contract") or "").lower(),
            t.get("direction"), str(t.get("amount")))


async def sync(network: str, address: str, now: datetime | None = None) -> dict:
    adapter = get_adapter(network)
    address = adapter.validate(address)
    now = now or datetime.now(timezone.utc)
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM address_history_sync WHERE network=? AND address=?", (network, address)).fetchone()
    stored, complete, oldest_cursor, mode = [], False, None, "full"
    if row and datetime.fromisoformat(row["synced_at"]) >= now - timedelta(days=retention_days()):
        stored, complete, oldest_cursor, mode = json.loads(row["items_json"]), bool(row["complete"]), row["oldest_cursor"], "incremental"
    known = {_key(t) for t in stored}
    new_items, cursor, pages, reached_known = [], None, 0, False
    while pages < (MAX_NEW_PAGES if mode == "incremental" else 1):
        page = await (adapter.history(address, 50, cursor) if cursor else adapter.history(address, 50))
        pages += 1
        for t in page.get("items", []):
            if _key(t) in known:
                reached_known = True
                break
            new_items.append(t)
        cursor = page.get("next_cursor")
        if mode == "full":
            complete, oldest_cursor = not cursor, cursor
        if reached_known or not cursor:
            break
    gap = mode == "incremental" and not reached_known and bool(cursor)
    if gap:  # the newest pages never met the stored copy: do not join across a hole
        merged, complete, oldest_cursor, mode = new_items, False, cursor, "replaced_after_gap"
    else:
        merged = new_items + stored
    merged = merged[:MAX_ITEMS]
    if len(new_items) + len(stored) > MAX_ITEMS:
        complete = False
    with connect() as db:
        ensure_schema(db)
        db.execute("""INSERT INTO address_history_sync (network, address, items_json, complete, oldest_cursor, synced_at)
                      VALUES (?,?,?,?,?,?) ON CONFLICT(network, address) DO UPDATE SET items_json=excluded.items_json,
                      complete=excluded.complete, oldest_cursor=excluded.oldest_cursor, synced_at=excluded.synced_at""",
                   (network, address, json.dumps(merged), int(complete), oldest_cursor, now.isoformat()))
    return {"network": network, "address": address, "mode": mode, "pages_fetched": pages,
            "new_transfers": len(new_items), "reused_transfers": len(merged) - min(len(new_items), len(merged)),
            "stored_transfers": len(merged), "history_complete": complete, "items": merged,
            "note": "Newest pages are read until a transfer already held is reached; older transfers come from the copy "
                    f"AMLPro read within the last {retention_days()} day(s). A gap replaces the copy instead of joining it."}


@router.get("/{network}/{address}")
async def history_sync(network: str = Path(..., pattern=r"^[a-z0-9-]{2,40}$"),
                       address: str = Path(..., min_length=2, max_length=130),
                       include_items: bool = Query(default=False), user=Depends(get_current_user)):
    if network not in ORDER:
        raise HTTPException(status_code=404, detail="Unknown network")
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await sync(network, address)
    except ChainError:
        finish_search(reservation, False)
        raise
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    if not include_items:
        result = {k: v for k, v in result.items() if k != "items"}
    return result
