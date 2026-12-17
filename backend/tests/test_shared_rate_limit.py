"""S1.16 scraping limit: one client cannot multiply the API limit by spreading requests across worker processes."""
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import hardening, shared_rate_limit


def _app(limit):
    mini = FastAPI()
    mini.add_middleware(hardening.RateLimitMiddleware, limit_per_minute=limit)

    @mini.get("/api/ping")
    def ping():
        return {"ok": True}
    return mini


def test_shared_mode_turns_on_with_several_workers_or_explicitly(monkeypatch):
    monkeypatch.delenv("AMLPRO_RATE_LIMIT_SHARED", raising=False)
    monkeypatch.setenv("WEB_CONCURRENCY", "1")
    assert shared_rate_limit.enabled() is False
    monkeypatch.setenv("WEB_CONCURRENCY", "3")
    assert shared_rate_limit.enabled() is True
    monkeypatch.setenv("AMLPRO_RATE_LIMIT_SHARED", "0")
    assert shared_rate_limit.enabled() is False
    monkeypatch.setenv("WEB_CONCURRENCY", "1")
    monkeypatch.setenv("AMLPRO_RATE_LIMIT_SHARED", "1")
    assert shared_rate_limit.enabled() is True


def test_two_worker_processes_share_one_allowance(monkeypatch):
    """Two middleware instances stand in for two workers: separately each allows 3, together the client gets 3."""
    monkeypatch.setenv("AMLPRO_RATE_LIMIT_SHARED", "1")
    worker_a, worker_b = TestClient(_app(3)), TestClient(_app(3))
    codes = [worker_a.get("/api/ping").status_code, worker_b.get("/api/ping").status_code,
             worker_a.get("/api/ping").status_code, worker_b.get("/api/ping").status_code]
    assert codes == [200, 200, 200, 429]


def test_windows_reset_each_minute_and_clients_are_separate(monkeypatch):
    t = 1_800_000_000.0
    assert [shared_rate_limit.hit("10.0.0.1", 2, t) for _ in range(3)] == [True, True, False]
    assert shared_rate_limit.hit("10.0.0.2", 2, t) is True
    assert shared_rate_limit.hit("10.0.0.1", 2, t + 60) is True


def test_store_keeps_only_hashed_addresses_and_prunes_old_windows():
    t = 1_800_000_000.0 - (1_800_000_000.0 % 120)  # an even window, when pruning runs
    shared_rate_limit.hit("203.0.113.9", 5, t - 600)
    shared_rate_limit.hit("203.0.113.9", 5, t)
    with sqlite3.connect(shared_rate_limit.store_path()) as db:
        rows = db.execute("SELECT client, window FROM api_hits").fetchall()
    assert all("203.0.113.9" not in client for client, _ in rows)
    assert {w for _, w in rows} == {int(t // 60)}


def test_storage_error_never_blocks_requests(monkeypatch, tmp_path):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x")
    monkeypatch.setattr(shared_rate_limit, "store_path", lambda: blocker / "rate.sqlite3")
    assert shared_rate_limit.hit("10.0.0.9", 1) is True
