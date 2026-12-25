"""S6.13 expanded watch targets: stablecoin freezes and risky approvals. TEST FIXTURE reads; nothing is signed."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import approvals, stablecoin_freeze, watch_targets as wt
from test_monitoring import INV, INV2, alerts, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from app.main import app

ETH = "0x742d35cc6634c0532925a3b844bc454e4438f44e"


def _eth_watch():
    as_user(INV)
    client = TestClient(app)
    r = client.post("/api/v1/workspace/watchlist", json={"network": "ethereum", "address": ETH, "kind": "watch"})
    assert r.status_code == 201, r.text
    return client, r.json()["id"]


def _freeze_reads(monkeypatch, sequence):
    calls = iter(sequence)

    async def fake(network, address, adapter=None):
        frozen = next(calls)
        checks = [{"token": "USDT", "frozen": frozen}, {"token": "USDC", "frozen": False}]
        return {"frozen_tokens": ["USDT"] if frozen else [], "checks": checks, "note": "TEST FIXTURE read"}
    monkeypatch.setattr(stablecoin_freeze, "freeze_status", fake)


def test_targets_are_opt_in_owner_only_and_network_aware():
    client, wid = _eth_watch()
    t = client.get(f"/api/v1/monitoring/watches/{wid}/targets").json()
    assert set(t["available"]) == {"stablecoin_freeze", "approvals", "stablecoin_anomaly", "delegation", "contract_control", "governance", "bridge", "entity"} and not t["targets"]["approvals"]["enabled"]
    on = client.put(f"/api/v1/monitoring/watches/{wid}/targets", json={"stablecoin_freeze": True}).json()
    assert on["targets"]["stablecoin_freeze"]["enabled"] is True
    as_user(INV2)
    assert TestClient(app).get(f"/api/v1/monitoring/watches/{wid}/targets").status_code == 404


def test_freeze_alerts_once_and_an_unknown_read_keeps_the_state(monkeypatch):
    client, wid = _eth_watch()
    client.put(f"/api/v1/monitoring/watches/{wid}/targets", json={"stablecoin_freeze": True})
    _freeze_reads(monkeypatch, [False, True, None, True, False])
    for _ in range(5):
        asyncio.run(wt.check_targets(wid, force=True))
    kinds = [a["alert_type"] for a in alerts(client)]
    assert kinds.count("stablecoin_frozen") == 1 and kinds.count("stablecoin_unfrozen") == 1
    frozen = next(a for a in alerts(client) if a["alert_type"] == "stablecoin_frozen")
    assert frozen["severity"] == "critical" and frozen["details"]["token"] == "USDT"


def test_targets_respect_the_interval_unless_forced(monkeypatch):
    client, wid = _eth_watch()
    client.put(f"/api/v1/monitoring/watches/{wid}/targets", json={"stablecoin_freeze": True})
    calls = []

    async def fake(network, address, adapter=None):
        calls.append(1)
        return {"frozen_tokens": [], "checks": [], "note": "n"}
    monkeypatch.setattr(stablecoin_freeze, "freeze_status", fake)
    asyncio.run(wt.check_targets(wid))
    asyncio.run(wt.check_targets(wid))
    assert len(calls) == 1


def test_new_unlimited_or_risky_approvals_alert_after_the_baseline(monkeypatch):
    client, wid = _eth_watch()
    client.put(f"/api/v1/monitoring/watches/{wid}/targets", json={"approvals": True})
    old = {"kind": "erc20", "token": "0xT1", "token_symbol": "USDT", "spender": "0xS1", "unlimited": True,
           "state_from_events": "active", "spender_labels": []}
    limited_plain = {**old, "token": "0xT2", "spender": "0xS2", "unlimited": False}
    risky = {**old, "token": "0xT3", "spender": "0xS3", "unlimited": False,
             "spender_labels": [{"label": "Drainer (test)", "category": "drainer"}]}
    unlimited_new = {**old, "token": "0xT4", "spender": "0xS4"}
    revoked = {**old, "token": "0xT5", "spender": "0xS5", "state_from_events": "revoked"}
    pages = iter([[old], [old, limited_plain, risky, unlimited_new, revoked], [old, risky, unlimited_new]])

    async def fake(network, address, tenant_id="default"):
        return {"approvals": next(pages)}
    monkeypatch.setattr(approvals, "investigate", fake)
    for _ in range(3):
        asyncio.run(wt.check_targets(wid, force=True))
    got = sorted(a["details"]["spender"] for a in alerts(client) if a["alert_type"] == "new_risky_approval")
    assert got == ["0xS3", "0xS4"]          # baseline (0xS1), plain limited (0xS2) and revoked (0xS5) raise nothing


def test_unavailable_target_is_refused_on_other_networks():
    as_user(INV)
    client = TestClient(app)
    wid = client.post("/api/v1/workspace/watchlist", json={"network": "bitcoin", "address": "tb1-watched", "kind": "watch"}).json()["id"]
    assert client.put(f"/api/v1/monitoring/watches/{wid}/targets", json={"approvals": True}).status_code == 422
