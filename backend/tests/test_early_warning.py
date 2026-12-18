"""S6.17 crime early warning. TEST FIXTURE labels and watches; no provider calls."""
from fastapi.testclient import TestClient

from app.db import connect
from app.intel.labels import add_label
from test_monitoring import INV, INV2, W, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from app.main import app


def _ready():
    as_user(INV)
    client = TestClient(app)
    watch(client)
    client.post("/api/v1/monitoring/run")      # baseline: tb1-old-peer becomes a known counterparty
    return client


def _label(address, category="scam", classification="PUBLICLY REPORTED", tenant_id=None, review_status="approved"):
    with connect() as db:
        return add_label(db, network="bitcoin", address=address, label=f"{category} (test)", category=category,
                         classification=classification, source="TEST FIXTURE", source_url="https://example.test",
                         created_by="analyst@example.test", tenant_id=tenant_id, review_status=review_status)


def test_new_trusted_label_on_a_past_counterparty_alerts_once():
    client = _ready()
    _label("tb1-old-peer", "hack")
    got = [a for a in alerts(client) if a["alert_type"] == "counterparty_flagged_illicit"]
    assert len(got) == 1 and got[0]["severity"] == "high" and got[0]["details"]["counterparty"] == "tb1-old-peer"
    assert got[0]["details"]["source"] == "TEST FIXTURE"


def test_label_on_the_watched_wallet_itself_is_critical():
    client = _ready()
    _label(W, "ransomware", "OFFICIALLY CONFIRMED")
    a = [x for x in alerts(client) if x["alert_type"] == "watched_address_flagged"]
    assert len(a) == 1 and a[0]["severity"] == "critical"


def test_weak_or_unrelated_labels_and_other_tenants_raise_nothing():
    client = _ready()
    _label("tb1-old-peer", "scam", "HEURISTIC")
    _label("tb1-old-peer", "exchange")
    _label("tb1-someone-else", "scam")
    _label("tb1-old-peer", "scam", tenant_id="tenant-b")
    assert [a for a in alerts(client) if a["alert_type"] in ("counterparty_flagged_illicit", "watched_address_flagged")] == []


def test_a_pending_label_alerts_only_when_approved():
    client = _ready()
    row = _label("tb1-old-peer", "scam", review_status="pending")
    assert not [a for a in alerts(client) if a["alert_type"] == "counterparty_flagged_illicit"]
    as_user({"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True})
    r = TestClient(app).post(f"/api/v1/labels/records/{row['id']}/review", json={"decision": "approve", "comment": "checked"})
    assert r.status_code == 200, r.text
    as_user(INV)
    assert len([a for a in alerts(client) if a["alert_type"] == "counterparty_flagged_illicit"]) == 1
