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
    from app.intel import issuer_freezes, uk_sanctions
    monkeypatch.setattr(uk_sanctions, "refresh_due", lambda now_dt=None: False)
    monkeypatch.setattr(issuer_freezes, "refresh_due", lambda: False)

    async def run():
        task = asyncio.create_task(sanctions.background_loop(first_delay=0, tick_minutes=0.0005))
        await asyncio.sleep(0.3)
        task.cancel()
    asyncio.run(run())
    assert len(calls) == 2  # failed once, retried, succeeded, then stopped (not due)


def test_list_info_names_the_version_and_warns_when_old_or_failed():
    from app import case_report
    now = datetime.now(timezone.utc)
    _set_last(None)
    with connect() as db:
        info = sanctions.list_info(db)
    assert info["last_successful_sync"] is None and "could not run" in info["warning"]
    assert "none synced" in case_report.list_line(info)
    _set_last((now - timedelta(hours=3)).isoformat())
    with connect() as db:
        info = sanctions.list_info(db)
    assert info["version_id"] == "v-test" and info["warning"] is None and 2.5 < info["age_hours"] < 3.5
    assert case_report.list_line(info).startswith("Screened against OFAC SDN List, last successful sync")
    with connect() as db:
        db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,sha256,status,error) VALUES (?,?,?,?,?,'failed',?)",
                   ("v-fail", "OFAC", "u", now.isoformat(), "", "timeout"))
        info = sanctions.list_info(db)
    assert info["last_failed_sync"] and "latest sync attempt failed" in info["warning"]
    _set_last((now - timedelta(hours=60)).isoformat())
    with connect() as db:
        db.execute("DELETE FROM sanctions_versions WHERE status='failed'")
        info = sanctions.list_info(db)
    assert "more than 48 h" in info["warning"] and "Warning:" in case_report.list_line(info)


def test_failure_visible_before_first_success_and_alongside_staleness():
    from app import case_report
    now = datetime.now(timezone.utc)
    for hours in (None, 60, 1):
        _set_last((now - timedelta(hours=hours)).isoformat() if hours else None)
        failed_at = (now - timedelta(hours=2)).isoformat()
        with connect() as db:
            db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,sha256,status,error) VALUES (?,?,?,?,?,'failed',?)",
                       ("failed", "OFAC", "u", failed_at, "", "private provider detail"))
            info = sanctions.list_info(db, now=now)
        report = case_report.list_line(info)
        assert "private provider detail" not in str(info) + report
        if hours == 1:
            assert info["last_failed_sync"] is None and info["warning"] is None
            assert "failed" not in report
        else:
            assert info["last_failed_sync"] == failed_at
            assert "latest sync attempt failed" in info["warning"]
            assert "latest sync attempt failed" in report.lower()
            assert ("more than 48 h" if hours else "could not run") in report
