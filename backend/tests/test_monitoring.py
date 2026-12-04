"""Monitoring and alerts (section 28). All chain data here is TEST FIXTURE data."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import ChainAdapter, transfer
from app.db import connect
from app.intel import monitoring
from app.main import app

W = "tb1-watched"
SUPER = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
INV2 = {"id": "inv-2", "email": "inv2@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


class FakeChain(ChainAdapter):
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test data"}]
    rows: list = []
    pending_rows: list = []

    def validate(self, a):
        return a

    async def history(self, address, limit=50, cursor=None):
        items = [transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC", timestamp="2026-01-01T00:00:00+00:00",
                          source="TEST FIXTURE", address=address) for h, f, t, a in FakeChain.rows]
        return self.history_result(address, items, complete=None)

    async def pending(self, address, limit=50):
        items = [transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC",
                          status="pending", source="TEST MEMPOOL", address=address)
                 for h, f, t, a in FakeChain.pending_rows[:limit]]
        return {"items": items, "source": "TEST MEMPOOL", "observed_at": "2026-01-01T00:00:00+00:00",
                "complete": False, "limitations": ["Fixture snapshot only"]}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    monkeypatch.setattr(monitoring, "get_adapter", lambda n: FakeChain())
    monkeypatch.setattr("app.intel.workspace.validate", lambda n, a: a)
    FakeChain.rows = [("old1", "tb1-old-peer", W, "1")]
    FakeChain.pending_rows = []
    with connect() as db:
        for u in (INV, INV2):
            db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                       "VALUES (?,?,?,'x','x','investigator',1,'2026','2026')", (u["id"], u["email"], u["id"]))
    yield


def as_user(u):
    app.dependency_overrides[get_current_user] = lambda: u


def watch(client):
    r = client.post("/api/v1/workspace/watchlist", json={"network": "bitcoin", "address": W, "kind": "watch"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def alerts(client, **params):
    return client.get("/api/v1/monitoring/alerts", params=params).json()["items"]


def test_baseline_then_new_counterparty_and_large_transfer():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"large_threshold": "5"}).status_code == 200
    first = client.post("/api/v1/monitoring/run").json()
    assert first["results"][0]["status"] == "baseline" and alerts(client) == []  # no alerts on existing history
    FakeChain.rows.append(("new1", W, "tb1-new-peer", "7.5"))
    second = client.post("/api/v1/monitoring/run").json()
    assert second["alerts"] == 2
    types = {a["alert_type"] for a in alerts(client)}
    assert types == {"new_counterparty", "large_transaction"}
    # Running again does not duplicate alerts.
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0



def test_opt_in_pending_mempool_alert_baselines_and_deduplicates():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_pending_activity": True}).status_code == 200
    FakeChain.pending_rows = [("pending-old", "tb1-old-sender", W, "0.2")]
    first = client.post("/api/v1/monitoring/run").json()
    assert first["results"][0]["status"] == "baseline"
    assert first["results"][0]["pending_transactions_seen"] == 1
    assert alerts(client) == []  # existing pending activity is baselined, not alerted

    FakeChain.pending_rows.append(("pending-new", W, "tb1-new-recipient", "0.7"))
    second = client.post("/api/v1/monitoring/run").json()
    assert second["alerts"] == 1
    alert = alerts(client)[0]
    assert alert["alert_type"] == "pending_activity" and alert["severity"] == "low"
    assert alert["tx_hash"] == "pending-new"
    assert alert["details"]["status"] == "pending"
    assert alert["details"]["source"] == "TEST MEMPOOL"
    assert alert["details"]["complete"] is False
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0

def test_pending_mempool_rule_rejected_for_unsupported_network():
    as_user(INV)
    client = TestClient(app)
    r = client.post("/api/v1/workspace/watchlist", json={"network": "dogecoin", "address": "D-test-wallet", "kind": "watch"})
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    response = client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_pending_activity": True})
    assert response.status_code == 422
    assert "Bitcoin and Litecoin" in response.json()["detail"]


def test_direction_and_asset_filters():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"direction": "in", "assets": "USDT"})
    client.post("/api/v1/monitoring/run")
    FakeChain.rows.append(("in-btc", "tb1-sender", W, "1"))
    client.post("/api/v1/monitoring/run")
    assert alerts(client) == []  # BTC filtered out by the asset filter


def test_high_risk_and_sanctions_alerts():
    from app.intel.labels import add_label
    as_user(INV)
    client = TestClient(app)
    watch(client)
    client.post("/api/v1/monitoring/run")
    with connect() as db:
        add_label(db, network="bitcoin", address="tb1-scammer", label="Scam wallet (test)", category="scam",
                  classification="PUBLICLY REPORTED", source="TEST FIXTURE", source_url="https://example.test",
                  created_by="test", tenant_id="default")
    FakeChain.rows.append(("scam1", W, "tb1-scammer", "0.5"))
    client.post("/api/v1/monitoring/run")
    a = {x["alert_type"]: x for x in alerts(client)}
    assert a["high_risk_counterparty"]["severity"] == "high"
    assert a["high_risk_counterparty"]["details"]["labels"][0]["source"] == "TEST FIXTURE"


def test_alert_workflow_privacy_and_case_creation():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_activity": True})
    client.post("/api/v1/monitoring/run")
    FakeChain.rows.append(("act1", "tb1-old-peer", W, "2"))
    client.post("/api/v1/monitoring/run")
    alert = alerts(client)[0]
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"status": "acknowledged"}).json()["status"] == "acknowledged"
    # Investigators can assign only to themselves.
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"assigned_to": "inv2@example.test"}).status_code == 403
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"assigned_to": "inv@example.test"}).status_code == 200
    made = client.post(f"/api/v1/monitoring/alerts/{alert['id']}/case")
    assert made.status_code == 201, made.text
    case = client.get(f"/api/v1/cases/{made.json()['case_id']}").json()
    assert case["subject_address"] == W and "Monitoring alert" in case["notes"][0]["body"]
    assert client.post(f"/api/v1/monitoring/alerts/{alert['id']}/case").status_code == 409
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"status": "resolved"}).json()["resolved_at"]
    # Another investigator cannot see or change this alert or its rules.
    as_user(INV2)
    assert alerts(client) == []
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"status": "open"}).status_code == 404
    assert client.get(f"/api/v1/monitoring/rules/{wid}").status_code == 404
    # The Super Admin sees every alert and can assign it to anyone.
    as_user(SUPER)
    assert len(alerts(client)) == 1
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"assigned_to": "inv2@example.test"}).status_code == 200
    as_user(INV2)
    assert len(alerts(client)) == 1  # now visible to the assignee


def test_rules_validation_status_and_preferences():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"large_threshold": "-1"}).status_code == 422
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"direction": "sideways"}).status_code == 422
    st = client.get("/api/v1/monitoring/status").json()
    assert st["real_time"] is False and "not real-time" in st["coverage"]
    prefs = client.put("/api/v1/monitoring/preferences", json={"email_enabled": True, "min_severity": "critical"}).json()
    assert prefs["email_enabled"] is True and prefs["email_configured_on_server"] is False
    assert "not configured" in prefs["note"]


def test_source_errors_are_recorded_not_alerted(monkeypatch):
    from app.chains.base import ChainError

    class Broken(FakeChain):
        async def history(self, *a, **k):
            raise ChainError("TEST FIXTURE outage")

    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    monkeypatch.setattr(monitoring, "get_adapter", lambda n: Broken())
    r = client.post("/api/v1/monitoring/run").json()
    assert r["errors"] == 1 and r["results"][0]["error"] == "TEST FIXTURE outage"
    assert client.get(f"/api/v1/monitoring/rules/{wid}").json()["last_error"] == "TEST FIXTURE outage"


def test_background_run_covers_all_users():
    as_user(INV)
    client = TestClient(app)
    watch(client)
    as_user(INV2)
    watch(client)
    result = asyncio.run(monitoring.run_monitoring())
    assert result["checked"] == 2 and monitoring.STATE["last_run_at"]
