"""S1.12.01 named case permissions: share a case with teammates as viewer or editor."""
import sqlite3

from app.auth import get_current_user, hash_password
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "Owner", "role": "investigator",
         "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "Analyst", "role": "investigator",
        "tenant_id": "default", "is_active": True}


def _as(monkeypatch, user):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)


def test_viewer_reads_editor_edits_and_removal_revokes(client, monkeypatch, tmp_path):
    case_id = client.post("/api/v1/cases", json={"title": "Shared case"}).json()["id"]
    _as(monkeypatch, MATE)
    assert client.get(f"/api/v1/cases/{case_id}").status_code == 404
    assert client.post(f"/api/v1/cases/{case_id}/members", json={"email": "analyst@example.test", "access": "editor"}).status_code == 404

    _as(monkeypatch, OWNER)
    r = client.post(f"/api/v1/cases/{case_id}/members", json={"email": "analyst@example.test", "access": "viewer"})
    assert r.status_code == 201 and r.json()["items"][0]["access"] == "viewer"
    assert client.post(f"/api/v1/cases/{case_id}/members", json={"email": "nobody@example.test", "access": "viewer"}).status_code == 400

    _as(monkeypatch, MATE)
    got = client.get(f"/api/v1/cases/{case_id}")
    assert got.status_code == 200 and got.json()["can_edit"] is False
    assert client.get("/api/v1/cases").json()["total"] == 1
    assert client.patch(f"/api/v1/cases/{case_id}", json={"priority": "high"}).status_code == 404
    assert client.post(f"/api/v1/cases/{case_id}/members", json={"email": "analyst@example.test", "access": "editor"}).status_code == 403

    _as(monkeypatch, OWNER)
    client.post(f"/api/v1/cases/{case_id}/members", json={"email": "analyst@example.test", "access": "editor"})
    _as(monkeypatch, MATE)
    assert client.patch(f"/api/v1/cases/{case_id}", json={"priority": "high"}).status_code == 200
    assert client.get(f"/api/v1/cases/{case_id}").json()["can_edit"] is True

    _as(monkeypatch, OWNER)
    assert client.delete(f"/api/v1/cases/{case_id}/members/analyst-1").status_code == 200
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{case_id}/events").json()]
    assert {"member_shared", "member_access_changed", "member_removed"} <= set(events)
    _as(monkeypatch, MATE)
    assert client.get(f"/api/v1/cases/{case_id}").status_code == 404
    assert client.get("/api/v1/cases").json()["total"] == 0


def test_share_never_crosses_tenants(client, monkeypatch, tmp_path):
    import os
    salt, digest = hash_password("Other-Test-Password-2026!")
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) "
                   "VALUES ('other-1','other@example.test','Other',?,?,'investigator',1,'2026-01-01','2026-01-01','tenant-other')", (salt, digest))
    case_id = client.post("/api/v1/cases", json={"title": "Tenant case"}).json()["id"]
    _as(monkeypatch, OWNER)
    assert client.post(f"/api/v1/cases/{case_id}/members", json={"email": "other@example.test", "access": "viewer"}).status_code == 400
