"""S1.16 zero-spend ceiling: one API request cannot make unbounded provider calls, retries included."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.chains import base
from app.chains.registry import get_adapter
from app.main import app

BLOCK = [{"height": 8, "id": "ab" * 32, "previousblockhash": "cd" * 32, "timestamp": 1700000000, "tx_count": 1}]


@pytest.fixture()
def provider(monkeypatch):
    calls = []

    def install(handler):
        def wrapped(request):
            calls.append(str(request.url))
            return handler(request)
        monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(wrapped))
        base.CACHE.items.clear()
        base._BREAKER.clear()
        return calls
    yield install
    base.CACHE.items.clear()
    base._BREAKER.clear()


def _run_with_budget(limit, coro_factory):
    async def runner():
        budget = base.start_provider_call_budget(limit)
        try:
            return await coro_factory(), budget
        except base.ChainError as exc:
            return exc, budget
    return asyncio.run(runner())


def test_exhausted_budget_stops_before_sending_and_does_not_trip_the_breaker(provider):
    calls = provider(lambda r: httpx.Response(200, json={"ok": True}))
    adapter = get_adapter("bitcoin")
    urls = [f"{adapter.base_url}/probe/{i}" for i in range(3)]

    async def three_calls():
        for url in urls:
            await adapter.request("GET", url, cache=False)

    result, budget = _run_with_budget(2, three_calls)
    assert isinstance(result, base.ProviderBudgetExceeded)
    assert result.code == "provider_budget_exhausted" and result.status_code == 503
    assert "Nothing was billed" in str(result)
    assert len(calls) == 2 and budget.used == 2
    assert base.breaker_state() == {}


def test_retries_count_against_the_budget(provider):
    calls = provider(lambda r: httpx.Response(500, json={}))
    adapter = get_adapter("bitcoin")
    result, budget = _run_with_budget(2, lambda: adapter.request("GET", f"{adapter.base_url}/flaky", cache=False))
    assert isinstance(result, base.ProviderBudgetExceeded)
    assert len(calls) == 2 and budget.used == 2  # the third retry was never sent


def test_cache_hits_are_free(provider):
    calls = provider(lambda r: httpx.Response(200, json={"ok": True}))
    adapter = get_adapter("bitcoin")
    url = f"{adapter.base_url}/cached"

    async def twice():
        await adapter.request("GET", url)
        return await adapter.request("GET", url)

    result, budget = _run_with_budget(1, twice)
    assert result == {"ok": True} and len(calls) == 1 and budget.used == 1


def test_parallel_tasks_share_one_budget(provider):
    calls = provider(lambda r: httpx.Response(200, json={"ok": True}))
    adapter = get_adapter("bitcoin")

    async def fan_out():
        return await asyncio.gather(*(adapter.request("GET", f"{adapter.base_url}/p/{i}", cache=False)
                                      for i in range(5)), return_exceptions=True)

    results, budget = _run_with_budget(3, fan_out)
    assert sum(isinstance(r, base.ProviderBudgetExceeded) for r in results) == 2
    assert len(calls) == 3 and budget.used == 3


def test_api_request_reports_usage_and_fails_closed(provider, monkeypatch):
    calls = provider(lambda r: httpx.Response(200, json=BLOCK))
    client = TestClient(app)
    ok = client.get("/api/v1/chains/bitcoin/block/8")
    assert ok.status_code == 200 and ok.headers["X-AMLPro-Provider-Calls"] == f"3/{base.DEFAULT_PROVIDER_CALL_BUDGET}"  # the block, the newest block and the one before

    base.CACHE.items.clear()
    monkeypatch.setattr(base, "provider_call_budget_limit", lambda: 0 or 1)
    monkeypatch.setattr(base.ProviderCallBudget, "consume", lambda self, name, host=None: (_ for _ in ()).throw(
        base.ProviderBudgetExceeded("limit reached")))
    refused = client.get("/api/v1/chains/bitcoin/block/8")
    assert refused.status_code == 503
    assert len(calls) == 3  # the refused request sent nothing


def test_budget_limit_setting_is_bounded(monkeypatch):
    monkeypatch.setenv("AMLPRO_PROVIDER_CALL_BUDGET_PER_REQUEST", "50")
    assert base.provider_call_budget_limit() == 50
    monkeypatch.setenv("AMLPRO_PROVIDER_CALL_BUDGET_PER_REQUEST", "0")
    assert base.provider_call_budget_limit() == 1
    monkeypatch.setenv("AMLPRO_PROVIDER_CALL_BUDGET_PER_REQUEST", "10000000")
    assert base.provider_call_budget_limit() == 20000
    monkeypatch.setenv("AMLPRO_PROVIDER_CALL_BUDGET_PER_REQUEST", "lots")
    assert base.provider_call_budget_limit() == base.DEFAULT_PROVIDER_CALL_BUDGET
