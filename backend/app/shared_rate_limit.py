"""Rate limit shared by every worker process (roadmap S1.16 scraping limits).

The in-memory limit in app.hardening counts per process, so with WEB_CONCURRENCY workers one client could make
up to that many times the configured requests per minute. When more than one worker runs (or
AMLPRO_RATE_LIMIT_SHARED=1) every /api request is also counted in a small SQLite file next to the case database,
in fixed one-minute windows keyed by client address. The file holds only a hash of the address and a count,
rows older than two minutes are deleted, and a storage error never blocks a request (the per-process limit
still applies).
"""
from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from app.db import database_path

log = logging.getLogger("amlpro.ratelimit")


def enabled() -> bool:
    flag = os.getenv("AMLPRO_RATE_LIMIT_SHARED", "").strip().lower()
    if flag in {"1", "true", "yes"}:
        return True
    if flag in {"0", "false", "no"}:
        return False
    workers = os.getenv("WEB_CONCURRENCY", "").strip()
    return workers.isdigit() and int(workers) > 1


def store_path() -> Path:
    return database_path().with_name("amlpro_rate_limit.sqlite3")


def _client_key(client: str) -> str:
    return hashlib.sha256(("amlpro-rate:" + (client or "unknown")).encode()).hexdigest()[:32]


def hit(client: str, limit: int, now: float | None = None) -> bool:
    """Count one request; return False when the client is over the limit in the current minute."""
    now = time.time() if now is None else now
    window = int(now // 60)
    path = store_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(str(path), timeout=2)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA busy_timeout=2000")
            db.execute("CREATE TABLE IF NOT EXISTS api_hits (client TEXT NOT NULL, window INTEGER NOT NULL, "
                       "count INTEGER NOT NULL, PRIMARY KEY (client, window)) WITHOUT ROWID")
            with db:
                db.execute("INSERT INTO api_hits(client, window, count) VALUES (?,?,1) "
                           "ON CONFLICT(client, window) DO UPDATE SET count=count+1", (_client_key(client), window))
                count = db.execute("SELECT count FROM api_hits WHERE client=? AND window=?",
                                   (_client_key(client), window)).fetchone()[0]
                if window % 2 == 0:
                    db.execute("DELETE FROM api_hits WHERE window < ?", (window - 1,))
        return count <= limit
    except (sqlite3.Error, OSError) as exc:
        log.warning("shared rate limit unavailable: %s", type(exc).__name__)
        return True
