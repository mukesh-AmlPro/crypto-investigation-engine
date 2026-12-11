"""Scheduled OFAC refresh: due when never loaded or older than the interval (TEST DATA)."""
import asyncio
from datetime import datetime, timedelta, timezone

from app.db import connect
from app.intel import sanctions


def _set_last(retrieved_at):
    with connect() as db:
        sanctions.ensure_schema(db)
        db.execute("DELETE FROM sanctions_versions")
        if retrieved_at:
            cols = [r[1] for r in db.execute("PRAGMA table_info(sanctions_versions)")]
            row = {c: "" for c in cols}
            row.update({"id": "v-test", "status": "success", "retrieved_at": retrieved_at})
            for c in cols:
                if c not in ("id", "status", "retrieved_at"):
                    row[c] = 0 if c in ("records", "addresses", "added", "removed", "amended") else "x"
            db.execute(f"INSERT INTO sanctions_versions ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [row[c] for c in cols])


def test_due_when_never_loaded_or_stale(monkeypatch):
    monkeypatch.setenv("AMLPRO_SANCTIONS_REFRESH_HOURS", "24")
    _set_last(None)
    assert sanctions.refresh_due() is True
    now = datetime.now(timezone.utc)
    _set_last((now - timedelta(hours=2)).isoformat())
    assert sanctions.refresh_due() is False
    _set_last((now - timedelta(hours=25)).isoformat())
    assert sanctions.refresh_due() is True
    monkeypatch.setenv("AMLPRO_SANCTIONS_REFRESH_HOURS", "0")
    assert sanctions.refresh_due() is False


def test_loop_refreshes_and_survives_failures(monkeypatch):
    monkeypatch.setenv("AMLPRO_SANCTIONS_REFRESH_HOURS", "24")
    calls = []
    outcomes = [RuntimeError("OFAC down"), {"addresses": 3, "added": 3, "removed": 0, "amended": 0}]

    def fake_update():
        calls.append(1)
        out = outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out
    monkeypatch.setattr(sanctions, "update_from_source", fake_update)
    monkeypatch.setattr(sanctions, "refresh_due", lambda now=None: bool(outcomes))

    async def run():
        task = asyncio.create_task(sanctions.background_loop(first_delay=0, tick_minutes=0.0005))
        await asyncio.sleep(0.3)
        task.cancel()
    asyncio.run(run())
    assert len(calls) == 2  # failed once, retried, succeeded, then stopped (not due)
