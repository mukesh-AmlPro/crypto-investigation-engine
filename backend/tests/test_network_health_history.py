from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.chains import health
from app.main import app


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
    assert history["last_success_at"] == success_time.isoformat()
    assert len(history["events"]) == 3
    assert history["events"][0]["error_code"] == "provider_error"
    assert history["events"][0]["checks"]["history"] == "failed: provider request failed"
    assert "PRIVATE_SENTINEL" not in repr(latest)
    assert "PRIVATE_SENTINEL" not in repr(history)
    assert "rpc.example" not in repr(history)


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
    response = TestClient(app).get("/api/v1/chains/health/history?network=bitcoin&limit=1")
    assert response.status_code == 200
    payload = response.json()["items"]["bitcoin"]
    assert payload["last_success_at"] is None
    assert len(payload["events"]) == 1
    assert payload["events"][0]["checks"]["history"] == "partial: limited coverage"
