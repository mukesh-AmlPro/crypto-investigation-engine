import asyncio
import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest

from app.auth import get_current_user
from app.chains import health
from app.db import connect
from app.main import app


def test_observation_age_is_utc_clamped_and_reports_unknown_timestamps():
    observed = datetime(2026, 12, 12, 0, 0, 30, tzinfo=timezone.utc)
    assert health._age_seconds("2026-12-12T00:00:00Z", observed) == 30
    assert health._age_seconds("2026-12-12T00:00:00", observed) == 30
    assert health._age_seconds("2026-12-12T00:01:00+00:00", observed) == 0
    assert health._age_seconds("not-a-timestamp", observed) is None
    assert health._age_seconds(None, observed) is None


def test_health_job_history_is_bounded_and_contains_only_coarse_summary():
    results = [{"status": state} for state in ("LIVE", "PARTIAL", "DEGRADED", "OFFLINE")]
    health.record_job_run(
        kind="scheduled_full", status="completed",
        started_at="2026-12-12T00:00:00+00:00", finished_at="2026-12-12T00:00:01+00:00",
        duration_ms=1000, results=results,
    )
    first = health.load_job_history(1)[0]
    assert first["network_count"] == 4
    assert (first["live_count"], first["partial_count"], first["degraded_count"], first["offline_count"]) == (1, 1, 1, 1)
    assert "network_names" not in first and "raw_error" not in first

    for index in range(101):
        health.record_job_run(
            kind="scheduled_offline_recheck", status="failed",
            started_at=f"2026-12-12T00:{index // 60:02d}:{index % 60:02d}+00:00",
            finished_at=f"2026-12-12T00:{index // 60:02d}:{index % 60:02d}+00:00",
            duration_ms=25, target_count=1, error_code="https://rpc.invalid/?token=PRIVATE_SENTINEL",
        )
    with connect() as db:
        count = db.execute("SELECT COUNT(*) FROM network_health_job_history").fetchone()[0]
    rows = health.load_job_history(50)
    assert count == 100 and len(rows) == 50
    assert rows[0]["error_code"] is None
    assert "PRIVATE_SENTINEL" not in repr(rows) and "rpc.invalid" not in repr(rows)


def test_run_check_job_records_completed_and_failed_attempts_without_raw_errors(monkeypatch):
    async def succeeds(*args, **kwargs):
        return [{"network": "bitcoin", "status": "LIVE"}, {"network": "ethereum", "status": "DEGRADED"}]

    monkeypatch.setattr(health, "check_all", succeeds)
    result = asyncio.run(health.run_check_job("scheduled_full"))
    assert len(result) == 2
    job = health.load_job_history(1)[0]
    assert job["status"] == "completed" and job["network_count"] == 2
    assert (job["live_count"], job["degraded_count"]) == (1, 1)

    async def fails(*args, **kwargs):
        raise RuntimeError("https://rpc.invalid/?token=PRIVATE_SENTINEL")

    monkeypatch.setattr(health, "check_all", fails)
    with pytest.raises(RuntimeError):
        asyncio.run(health.run_check_job("scheduled_offline_recheck", ["bitcoin"]))
    job = health.load_job_history(1)[0]
    assert job["status"] == "failed" and job["error_code"] == "internal_error"
    assert job["network_count"] == 1
    assert "PRIVATE_SENTINEL" not in repr(job) and "rpc.invalid" not in repr(job)


def test_health_schema_migration_backfills_and_redacts_legacy_live_result():
    with connect() as db:
        db.execute("DROP TABLE IF EXISTS network_health_history")
        db.execute("DROP TABLE IF EXISTS network_health")
        db.execute("""CREATE TABLE network_health (
            network TEXT PRIMARY KEY, status TEXT NOT NULL, latest_block TEXT, checked_at TEXT NOT NULL,
            latency_ms INTEGER, checks_json TEXT NOT NULL DEFAULT '{}', error TEXT)""")
        db.execute("""INSERT INTO network_health
                      (network,status,latest_block,checked_at,latency_ms,checks_json,error)
                      VALUES (?,?,?,?,?,?,?)""",
                   ("ethereum", "LIVE", "100", "2026-12-11T00:00:00+00:00", 100,
                    json.dumps({"status": "failed: https://rpc.example/?token=PRIVATE_SENTINEL"}),
                    "https://rpc.example/?token=PRIVATE_SENTINEL"))
        health.ensure_health_schema(db)
        migrated = db.execute(
            "SELECT last_success_at, checks_json, error FROM network_health WHERE network='ethereum'"
        ).fetchone()
    assert migrated["last_success_at"] == "2026-12-11T00:00:00+00:00"
    assert "PRIVATE_SENTINEL" not in migrated["checks_json"]
    assert "PRIVATE_SENTINEL" not in migrated["error"]
    assert migrated["error"] == "provider_error"


def test_health_history_keeps_last_success_and_redacts_provider_details():
    success_time = datetime(2026, 12, 12, tzinfo=timezone.utc)
    records = [{
        "network": "ethereum",
        "status": "LIVE",
        "latest_block": "100",
        "checked_at": success_time.isoformat(),
        "latency_ms": 120,
        "checks": {"status": "ok", "balance": "ok", "history": "ok"},
        "error": None,
    }]
    for index in range(101):
        checked = success_time + timedelta(minutes=index + 1)
        records.append({
            "network": "ethereum",
            "status": "DEGRADED",
            "latest_block": "100",
            "checked_at": checked.isoformat(),
            "latency_ms": 500,
            "checks": {
                "status": "ok",
                "balance": "ok",
                "history": "failed: provider URL https://rpc.example/?token=PRIVATE_SENTINEL",
            },
            "error": "provider URL https://rpc.example/?token=PRIVATE_SENTINEL",
        })

    health.store(records)

    latest = health.load()["ethereum"]
    history = health.load_history("ethereum", limit=3)["ethereum"]
    assert latest["status"] == "DEGRADED"
    assert latest["last_success_at"] == success_time.isoformat()
    assert isinstance(latest["check_age_seconds"], int) and latest["check_age_seconds"] >= 0
    assert isinstance(latest["last_success_age_seconds"], int) and latest["last_success_age_seconds"] >= 0
    assert history["last_success_at"] == success_time.isoformat()
    assert isinstance(history["check_age_seconds"], int) and history["check_age_seconds"] >= 0
    assert isinstance(history["last_success_age_seconds"], int) and history["last_success_age_seconds"] >= 0
    assert len(history["events"]) == 3
    assert history["events"][0]["error_code"] == "provider_error"
    assert history["events"][0]["checks"]["history"] == "failed: provider request failed"
    assert "PRIVATE_SENTINEL" not in repr(latest)
    assert "PRIVATE_SENTINEL" not in repr(history)
    assert "rpc.example" not in repr(history)
    with connect() as db:
        stored = db.execute(
            "SELECT COUNT(*) FROM network_health_history WHERE network='ethereum'"
        ).fetchone()[0]
    assert stored == 100


def test_authenticated_health_history_endpoint_returns_bounded_summary():
    health.store([{
        "network": "bitcoin",
        "status": "PARTIAL",
        "latest_block": "10",
        "checked_at": "2026-12-12T00:00:00+00:00",
        "latency_ms": 80,
        "checks": {"status": "ok", "history": "partial: source returned limited records"},
        "error": None,
    }])
    health.record_job_run(
        kind="admin_manual", status="completed",
        started_at="2026-12-12T00:00:00+00:00", finished_at="2026-12-12T00:00:01+00:00",
        duration_ms=1000, results=[{"network": "bitcoin", "status": "PARTIAL"}],
    )
    client = TestClient(app)
    response = client.get("/api/v1/chains/health/history?network=bitcoin&limit=1")
    assert response.status_code == 200
    payload = response.json()["items"]["bitcoin"]
    assert payload["last_success_at"] is None
    assert payload["check_age_seconds"] is not None
    assert payload["last_success_age_seconds"] is None
    assert len(payload["events"]) == 1
    assert payload["events"][0]["checks"]["history"] == "partial: limited coverage"
    assert response.json()["jobs"][0]["kind"] == "admin_manual"
    assert response.json()["jobs"][0]["status"] == "completed"
    assert client.get("/api/v1/chains/health/history?network=not-a-network").status_code == 404
    # Registered networks remain queryable even when switched off by default.
    assert client.get("/api/v1/chains/health/history?network=monero").status_code == 200
    assert client.get("/api/v1/chains/health/history?limit=0").status_code == 422
    assert client.get("/api/v1/chains/health/history?limit=51").status_code == 422


def test_health_history_endpoint_requires_authentication():
    saved = app.dependency_overrides.pop(get_current_user, None)
    try:
        response = TestClient(app).get("/api/v1/chains/health/history")
    finally:
        if saved is not None:
            app.dependency_overrides[get_current_user] = saved
    assert response.status_code == 401


def test_source_identity_requires_explicit_declared_name_and_origin():
    class Adapter:
        family = "UTXO"
        sources = [{"name": "Esplora", "url": "https://blockstream.info/api", "type": "public API"}]

    adapter = Adapter()
    valid = {"source": "Esplora", "source_url": "https://blockstream.info/api/address/example?token=PRIVATE_SENTINEL"}
    assert health._source_identity(adapter, valid, "balance") == ("esplora", "Esplora")
    assert health._source_identity(adapter, {**valid, "source_url": "https://attacker.example/?key=PRIVATE_SENTINEL"}, "balance") == ("unknown", None)
    assert health._source_identity(adapter, {**valid, "source": "Unknown"}, "balance") == ("unknown", None)
    assert "PRIVATE_SENTINEL" not in repr(health._source_identity(adapter, valid, "balance"))


def test_source_observations_store_unknown_without_urls_and_preserve_success():
    health.store([{
        "network": "bitcoin", "status": "LIVE", "latest_block": "1",
        "checked_at": "2026-12-12T00:00:00+00:00", "latency_ms": 50,
        "checks": {"status": "ok"}, "error": None,
        "source_observations": [{
            "capability": "history", "source_id": "esplora", "source_name": "Esplora",
            "attribution": "identified", "status": "ok", "checked_at": "2026-12-12T00:00:00+00:00",
            "latency_ms": 42, "error_code": None,
        }],
    }, {
        "network": "bitcoin", "status": "DEGRADED", "latest_block": "1",
        "checked_at": "2026-12-12T00:05:00+00:00", "latency_ms": 100,
        "checks": {"status": "ok"}, "error": None,
        "source_observations": [{
            "capability": "history", "source_id": "unknown", "source_name": None,
            "attribution": "unknown", "status": "failed", "checked_at": "2026-12-12T00:05:00+00:00",
            "latency_ms": 50, "error_code": "provider_error",
        }],
    }])
    sources = health.load_history("bitcoin")["bitcoin"]["sources"]["history"]
    by_id = {item["source_id"]: item for item in sources}
    assert by_id["esplora"]["last_success_at"] == "2026-12-12T00:00:00+00:00"
    assert isinstance(by_id["esplora"]["check_age_seconds"], int)
    assert isinstance(by_id["esplora"]["last_success_age_seconds"], int)
    assert by_id["unknown"]["attribution"] == "unknown"
    assert "source_url" not in repr(sources) and "PRIVATE_SENTINEL" not in repr(sources)
