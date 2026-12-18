"""S7.22 private entity groups, dashboard and confidence history (TEST FIXTURE data)."""
from app.auth import get_current_user
from app.db import connect
from app.intel.labels import add_label
from app.main import app
from test_case_management import client  # noqa: F401

A = "0x" + "a" * 40
B = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
OTHER = {"id": "x-1", "email": "x@other.test", "display_name": "X", "role": "investigator", "tenant_id": "other", "is_active": True}


def test_groups_dashboard_privacy_and_profile_hook(client, monkeypatch):
    c = client
    assert c.post("/api/v1/workspace/entity-groups", json={"name": "TEST FIXTURE ring", "kind": "nope"}).status_code == 400
    gid = c.post("/api/v1/workspace/entity-groups", json={"name": "TEST FIXTURE ring", "kind": "suspected operation"}).json()["id"]
    assert c.post(f"/api/v1/workspace/entity-groups/{gid}/members", json={"network": "ethereum", "address": "bad", "basis": "TEST FIXTURE"}).status_code == 400
    c.post(f"/api/v1/workspace/entity-groups/{gid}/members", json={"network": "ethereum", "address": A, "basis": "TEST FIXTURE shared deposit"})
    c.post(f"/api/v1/workspace/entity-groups/{gid}/members", json={"network": "bitcoin", "address": B, "basis": "TEST FIXTURE same victim"})
    with connect() as db:
        add_label(db, network="ethereum", address=A, label="TEST FIXTURE scam", category="scam", classification="PUBLICLY REPORTED",
                  source="test", evidence_reference="x")
        add_label(db, network="bitcoin", address=B, label="TEST FIXTURE exchange", category="exchange", classification="PUBLICLY REPORTED",
                  source="test", evidence_reference="x")
        from app.intel.entity_groups import groups_for
        assert [g["name"] for g in groups_for(db, "default", "ethereum", A)] == ["TEST FIXTURE ring"]
    d = c.get(f"/api/v1/workspace/entity-groups/{gid}").json()
    assert d["summary"]["members"] == 2 and d["summary"]["networks"] == ["bitcoin", "ethereum"] and d["source_conflicts"]
    assert c.get("/api/v1/workspace/entity-groups").json()["groups"][0]["members"] == 2
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert c.get(f"/api/v1/workspace/entity-groups/{gid}").status_code == 404 and c.get("/api/v1/workspace/entity-groups").json()["groups"] == []


def test_confidence_history_from_versions(client):
    with connect() as db:
        row = add_label(db, network="ethereum", address=A, label="TEST FIXTURE", category="scam", classification="PUBLICLY REPORTED",
                        source="test", evidence_reference="x", confidence="low")
    r = client.get(f"/api/v1/labels/records/{row['id']}/history").json()
    assert "confidence_history" in r
