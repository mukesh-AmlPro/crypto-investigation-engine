"""Slow whole-table counts for Super Admin pages: show the last result at once, count again in the background.

Counting millions of rows takes tens of seconds when the disk is cold. The last result is kept in memory and in the database, so a page
opens immediately, also after a restart. A result older than its refresh time is still shown while one background thread counts again.
Results older than MAX_STALE are not shown. VERSION must be raised when the shape of a stored result changes.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time

from app.db import connect

VERSION = 1
MAX_STALE = 7 * 24 * 3600
memory: dict = {}
refreshing: set = set()
_lock = threading.Lock()
log = logging.getLogger("amlpro.counts")


def _load(key: str):
    try:
        with connect() as db:
            row = db.execute("SELECT stored_at, value_json FROM count_cache WHERE key=? AND version=?", (key, VERSION)).fetchone()
        return (row["stored_at"], json.loads(row["value_json"])) if row else None
    except (sqlite3.Error, ValueError):      # no table yet, or an unreadable value: count normally
        return None


def store(key: str, value):
    at = time.time()
    memory[key] = (at, value)
    try:
        with connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS count_cache (key TEXT PRIMARY KEY, version INTEGER NOT NULL, stored_at REAL NOT NULL, value_json TEXT NOT NULL)")
            db.execute("INSERT OR REPLACE INTO count_cache VALUES (?,?,?,?)", (key, VERSION, at, json.dumps(value)))
    except (sqlite3.Error, TypeError, ValueError) as exc:
        log.warning("count %s was not saved: %s", key, type(exc).__name__)
    return value


def _refresh(key: str, fn) -> None:
    try:
        store(key, fn())
    except Exception as exc:  # noqa: BLE001  the older value stays, and the next request tries again
        log.warning("count %s failed: %s", key, type(exc).__name__)
    finally:
        refreshing.discard(key)


def start(key: str, fn) -> bool:
    """Count in the background unless this count is already running."""
    with _lock:
        if key in refreshing:
            return False
        refreshing.add(key)
    threading.Thread(target=_refresh, args=(key, fn), daemon=True, name="count-refresh").start()
    return True


def cached(key: str, seconds: float, fn, *, wait: bool = True):
    """The last result, or a new one. With wait=False a missing result is counted in the background and None is returned: use it for
    counts that can outlast a web request."""
    hit = memory.get(key)
    if hit is None and (hit := _load(key)):
        memory[key] = hit
    age = time.time() - hit[0] if hit else None
    if hit and age < seconds:
        return hit[1]
    if hit and age < MAX_STALE:
        start(key, fn)
        return hit[1]
    if not wait:
        start(key, fn)
        return None
    return store(key, fn())
