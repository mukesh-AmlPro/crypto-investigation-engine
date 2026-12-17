"""S11.7.01 provider quota exhaustion alerts. Provider answers are TEST FIXTURE data; no network is used."""
import asyncio
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import provider_limits as pl
from app.chains import base
from app.chains.registry import get_adapter
from app.db import connect
from app.main import app


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    pl._LAST_WRITE.clear()
    base._BREAKER.clear()
    base.CACHE.items.clear()
    yield
    base._BREAKER.clear()


def _events():
    with connect() as db:
        pl.ensure_schema(db)
        return [tuple(r) for r in db.execute("SELECT host, kind, count FROM provider_limit_events ORDER BY host, kind")]


def test_events_are_deduplicated_per_minute_and_store_only_the_host():
    t = 1_800_000_000.0
    for _ in range(5):
        pl.record("api.example-provider.test", "rate_limited", t)
    pl.record("api.example-provider.test", "rate_limited", t + 60)
    pl.record("api.example-provider.test", "unknown_kind", t)
    pl.record("", "rate_limited", t)
    assert _events() == [("api.example-provider.test", "rate_limited", 1), ("api.example-provider.test", "rate_limited", 1)]


def test_summary_turns_repeated_rate_limits_into_an_exhausted_alert():
    t = time.time()
    for i in range(pl.RATE_LIMIT_ALERT):
        pl.record("free.provider.test", "rate_limited", t - i * 60)
    pl.record("other.provider.test", "rate_limited", t)
    pl.record("ceiling.provider.test", "budget_exhausted", t)
    pl.record("old.provider.test", "rate_limited", t - 3 * 86400)  # outside the 24-hour window
    s = pl.summary(now=t)
    levels = {(a["host"], a["level"]) for a in s["alerts"]}
    assert ("free.provider.test", "exhausted") in levels and ("other.provider.test", "warning") in levels
    assert ("ceiling.provider.test", "info") in levels
    assert "old.provider.test" not in {h["host"] for h in s["hosts"]}
    assert all("paid" not in a["advice"].lower() or "never" in a["advice"].lower() for a in s["alerts"])


def _adapter_with(monkeypatch, status):
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(status, json={})))
    return get_adapter("bitcoin")


def test_a_provider_429_is_recorded_for_its_host(monkeypatch):
    adapter = _adapter_with(monkeypatch, 429)
    with pytest.raises(base.RateLimited):
        asyncio.run(adapter.request("GET", f"{adapter.base_url}/x", cache=False))
    host = httpx.URL(adapter.base_url).host
    assert (host, "rate_limited", 1) in _events()


def test_circuit_breaker_opening_is_recorded(monkeypatch):
    adapter = _adapter_with(monkeypatch, 503)
    for _ in range(base.BREAKER_THRESHOLD):
        with pytest.raises(base.SourceUnavailable):
            asyncio.run(adapter.request("GET", f"{adapter.base_url}/down", cache=False))
    host = httpx.URL(adapter.base_url).host
    assert (host, "circuit_open", 1) in _events()
    assert any(h["host"] == host and h["circuit_open_now"] for h in pl.summary()["hosts"])


def test_per_request_ceiling_is_recorded_with_the_host(monkeypatch):
    adapter = _adapter_with(monkeypatch, 200)

    async def run():
        base.start_provider_call_budget(1)
        await adapter.request("GET", f"{adapter.base_url}/a", cache=False)
        await adapter.request("GET", f"{adapter.base_url}/b", cache=False)
    with pytest.raises(base.ProviderBudgetExceeded):
        asyncio.run(run())
    assert (httpx.URL(adapter.base_url).host, "budget_exhausted", 1) in _events()


def test_recording_failure_never_breaks_a_provider_call(monkeypatch):
    monkeypatch.setattr(pl, "connect", lambda: (_ for _ in ()).throw(OSError("disk full")))
    adapter = _adapter_with(monkeypatch, 429)
    with pytest.raises(base.RateLimited):
        asyncio.run(adapter.request("GET", f"{adapter.base_url}/y", cache=False))


def test_control_centre_reports_provider_limits(monkeypatch):
    pl.record("free.provider.test", "rate_limited")
    client = TestClient(app)  # default test user is the Super Admin
    direct = client.get("/api/v1/admin/provider-limits")
    assert direct.status_code == 200 and any(h["host"] == "free.provider.test" for h in direct.json()["hosts"])
    from app.entitlements import initialize_entitlements
    from test_control_centre import setup_stores
    setup_stores()
    initialize_entitlements()
    overview = client.get("/api/v1/admin/overview").json()
    assert any(a["host"] == "free.provider.test" for a in overview["provider_limits"]["alerts"])
