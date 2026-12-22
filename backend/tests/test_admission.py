"""S11.7.02 admission control: heavy requests beyond the per-worker limit are refused early, light ones never wait."""
import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import admission


@pytest.fixture(autouse=True)
def fresh_slots(monkeypatch):
    monkeypatch.setattr(admission, "SLOTS", admission._Slots())
    yield


@pytest.mark.parametrize("method,path,heavy", [
    ("POST", "/api/v1/intel/trace", True), ("POST", "/api/v1/intel/crosschain", True),
    ("POST", "/api/v1/intel/flow/ethereum/0xabc", True), ("POST", "/api/v1/intel/history/export", True),
    ("POST", "/api/v1/intel/reports/wallet", True), ("POST", "/api/v1/tokens/trace", True),
    ("GET", "/api/v1/cases/abc/report", True),
    ("POST", "/api/v1/cases/abc/report/release", True),
    ("GET", "/api/v1/intel/trace", False), ("GET", "/api/v1/cases/abc", False), ("POST", "/api/v1/auth/login", False),
    ("GET", "/api/v1/chains", False), ("GET", "/api/v1/intel/history/downloads", False),
])
def test_only_heavy_routes_are_admission_controlled(method, path, heavy):
    assert admission.is_heavy(method, path) is heavy


def _app():
    mini = FastAPI()
    mini.add_middleware(admission.AdmissionMiddleware)
    release = asyncio.Event()

    @mini.post("/api/v1/intel/trace")
    async def trace():
        await asyncio.sleep(0.3)
        return {"ok": True}

    @mini.get("/api/v1/chains")
    async def light():
        return {"ok": True}
    return mini


def test_burst_beyond_the_limit_is_refused_with_retry_after(monkeypatch):
    monkeypatch.setenv("AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS", "2")
    monkeypatch.setenv("AMLPRO_HEAVY_QUEUE_SECONDS", "0")
    import httpx

    async def burst():
        transport = httpx.ASGITransport(app=_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            heavy = [client.post("/api/v1/intel/trace") for _ in range(4)]
            light = [client.get("/api/v1/chains") for _ in range(3)]
            return await asyncio.gather(*heavy, *light)

    responses = asyncio.run(burst())
    heavy, light = responses[:4], responses[4:]
    assert sorted(r.status_code for r in heavy) == [200, 200, 503, 503]
    refused = next(r for r in heavy if r.status_code == 503)
    assert refused.headers["Retry-After"] == "15" and refused.json()["detail"]["code"] == "server_busy"
    assert all(r.status_code == 200 for r in light)          # light requests never queue
    s = admission.status()
    assert s["refused_since_start"] == 2 and s["admitted_since_start"] == 2 and s["in_flight"] == 0


def test_a_short_queue_lets_waiting_requests_through(monkeypatch):
    monkeypatch.setenv("AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS", "1")
    monkeypatch.setenv("AMLPRO_HEAVY_QUEUE_SECONDS", "5")
    import httpx

    async def burst():
        transport = httpx.ASGITransport(app=_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return await asyncio.gather(*(client.post("/api/v1/intel/trace") for _ in range(3)))

    assert [r.status_code for r in asyncio.run(burst())] == [200, 200, 200]
    assert admission.status()["refused_since_start"] == 0


def test_slot_is_released_when_the_route_fails(monkeypatch):
    monkeypatch.setenv("AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS", "1")
    mini = FastAPI()
    mini.add_middleware(admission.AdmissionMiddleware)

    @mini.post("/api/v1/intel/trace")
    def boom():
        raise RuntimeError("provider exploded")
    client = TestClient(mini, raise_server_exceptions=False)
    assert client.post("/api/v1/intel/trace").status_code == 500
    assert admission.SLOTS.in_flight == 0


def test_settings_are_bounded(monkeypatch):
    monkeypatch.setenv("AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS", "0")
    assert admission.limit() == 1
    monkeypatch.setenv("AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS", "999")
    assert admission.limit() == 64
    monkeypatch.setenv("AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS", "many")
    assert admission.limit() == 4
