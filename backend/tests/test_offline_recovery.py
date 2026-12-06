import asyncio

import pytest

from app.chains import account, health
from app.chains.base import SourceUnavailable


def test_xrp_falls_back_to_the_next_public_server(monkeypatch):
    monkeypatch.delenv("AMLPRO_SOURCE_XRP_URL", raising=False)
    chain = account.XRPLedger()
    tried = []

    async def fake_request(method, url, **kw):
        tried.append(url)
        if url == chain.base_url:
            raise SourceUnavailable("first server down")
        return {"result": {"status": "success", "info": {"validated_ledger": {"seq": 123}}}}

    monkeypatch.setattr(chain, "request", fake_request)
    assert asyncio.run(chain.status())["latest_block"] == 123
    assert tried[0] == chain.base_url and tried[1] == account.XRPLedger.FALLBACK_URLS[0]
    assert chain.served_url == account.XRPLedger.FALLBACK_URLS[0]


def test_xrp_operator_url_has_no_fallback(monkeypatch):
    monkeypatch.setenv("AMLPRO_SOURCE_XRP_URL", "https://my-rippled.example")
    chain = account.XRPLedger()

    async def fake_request(method, url, **kw):
        raise SourceUnavailable("down")

    monkeypatch.setattr(chain, "request", fake_request)
    with pytest.raises(SourceUnavailable):
        asyncio.run(chain.status())


def test_check_all_rechecks_offline_networks_once(monkeypatch):
    calls = {}

    async def fake_check(network, deep=True):
        calls[network] = calls.get(network, 0) + 1
        status = "OFFLINE" if network == "xrp-ledger" and calls[network] == 1 else "LIVE"
        return {"network": network, "status": status, "latest_block": 1, "checked_at": "2026-12-06T00:00:00+00:00",
                "latency_ms": 1, "checks": {"status": "ok"}, "error": None}

    stored = []
    monkeypatch.setattr(health, "check", fake_check)
    monkeypatch.setattr(health, "store", lambda r: stored.extend(r))
    out = asyncio.run(health.check_all(["bitcoin", "xrp-ledger"], retry_offline=True, retry_delay=0))
    assert [r["status"] for r in out] == ["LIVE", "LIVE"]
    assert calls == {"bitcoin": 1, "xrp-ledger": 2} and out[1]["checks"]["retried"]
    assert len(stored) == 2


def test_loop_rechecks_only_offline_networks_between_full_runs(monkeypatch):
    calls = []

    async def fake_check_all(networks=None, **kw):
        calls.append(networks)

    async def fake_sleep(seconds):
        if seconds > 0:
            raise asyncio.CancelledError

    monkeypatch.setenv("AMLPRO_HEALTH_INTERVAL_HOURS", "6")
    monkeypatch.setattr(health, "check_all", fake_check_all)
    monkeypatch.setattr(health, "_latest_check_age_hours", lambda: 1.0)
    monkeypatch.setattr(health, "_offline_due", lambda: ["xrp-ledger"])
    monkeypatch.setattr(health.asyncio, "sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(health.background_loop(first_delay=0))
    assert calls == [["xrp-ledger"]]


def test_offline_due_uses_stored_age(monkeypatch):
    rows = {"xrp-ledger": {"status": "OFFLINE", "checked_at": "2020-01-01T00:00:00+00:00"},
            "bitcoin": {"status": "LIVE", "checked_at": "2020-01-01T00:00:00+00:00"}}
    monkeypatch.setattr(health, "load", lambda: rows)
    monkeypatch.setattr(health, "ORDER", ["bitcoin", "xrp-ledger", "sui"])
    assert health._offline_due() == ["sui", "xrp-ledger"]  # never checked first, then stale OFFLINE
