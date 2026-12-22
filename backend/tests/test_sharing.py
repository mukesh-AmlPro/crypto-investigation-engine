"""Shared investigations (section 29). Investigation content here is TEST FIXTURE data."""
import sqlite3
import os
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import app

OWNER = {"id": "inv-1", "email": "inv@example.test", "display_name": "Inv One", "role": "investigator", "tenant_id": "default"}
OTHER = {"id": "inv-2", "email": "inv2@example.test", "display_name": "Inv Two", "role": "investigator", "tenant_id": "default"}
SUPER = {"id": "admin-1", "email": "admin@example.test", "display_name": "Admin", "role": "super_admin", "tenant_id": "default"}


def as_user(u):
    app.dependency_overrides[get_current_user] = lambda: u


def anonymous():
    app.dependency_overrides.pop(get_current_user, None)


def saved_investigation(client):
    r = client.post("/api/v1/workspace/investigations", json={
        "title": "TEST FIXTURE trace", "network": "bitcoin", "address": "tb1-seed", "notes": "PRIVATE investigator note",
        "case_id": "AML-PRIVATE-CASE", "snapshot": {"trace_summary": {"addresses": 2}, "exposures": []},
        "graph": {"nodes": [{"address": "tb1-seed", "hop": 0, "role": "seed", "labels": [{"label": "Seed"}]},
                            {"address": "tb1-dest", "hop": 1, "flagged": True}],
                  "edges": [{"from": "tb1-seed", "to": "tb1-dest", "tx_hash": "h1", "asset": "BTC", "amount": "1"}]}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def view(client, token, password=None):
    return client.post("/api/v1/public/share/view", json={"token": token, **({"password": password} if password else {})})


def test_create_view_watermark_and_privacy():
    as_user(OWNER)
    client = TestClient(app)
    iid = saved_investigation(client)
    share = client.post("/api/v1/shares", json={"investigation_id": iid, "expires_in_hours": 24}).json()
    assert share["path"].startswith("/dashboard/share.html#") and share["token"] in share["path"]
    anonymous()
    r = view(TestClient(app), share["token"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["title"] == "TEST FIXTURE trace" and len(d["graph"]["nodes"]) == 2 and d["graph"]["edges"][0]["tx_hash"] == "h1"
    assert "read-only" in d["watermark"] and "Inv One" in d["watermark"]
    body = r.text
    assert "AML-PRIVATE-CASE" not in body and "PRIVATE investigator note" not in body and d["notes"] is None
    # Only the hash of the token is stored.
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        stored = db.execute("SELECT token_hash, view_count FROM investigation_shares").fetchone()
    assert share["token"] not in stored[0] and stored[1] == 1


def test_notes_only_when_owner_includes_them():
    as_user(OWNER)
    client = TestClient(app)
    iid = saved_investigation(client)
    token = client.post("/api/v1/shares", json={"investigation_id": iid, "include_notes": True}).json()["token"]
    anonymous()
    assert view(TestClient(app), token).json()["notes"] == "PRIVATE investigator note"


def test_password_required_and_locked_after_failures():
    as_user(OWNER)
    client = TestClient(app)
    iid = saved_investigation(client)
    token = client.post("/api/v1/shares", json={"investigation_id": iid, "password": "Share-Pass-2026"}).json()["token"]
    anonymous()
    c = TestClient(app)
    assert view(c, token).json()["detail"]["code"] == "password_required"
    for _ in range(5):
        assert view(c, token, "wrong-password").status_code == 401
    assert view(c, token, "Share-Pass-2026").status_code == 429  # locked even with the right password


def test_invalid_expired_revoked_and_unknown_links_match_while_pending_delete_preserves_evidence():
    as_user(OWNER)
    client = TestClient(app)
    iid = saved_investigation(client)
    t1 = client.post("/api/v1/shares", json={"investigation_id": iid}).json()
    t2 = client.post("/api/v1/shares", json={"investigation_id": iid}).json()
    t3 = client.post("/api/v1/shares", json={"investigation_id": iid}).json()
    assert client.delete(f"/api/v1/shares/{t1['id']}").json()["active"] is False
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        db.execute("UPDATE investigation_shares SET expires_at='2000-01-01' WHERE id=?", (t2["id"],))
    # Retention has not expired, so DELETE cannot purge the investigation or invalidate its share.
    pending = client.delete(f"/api/v1/workspace/investigations/{iid}")
    assert pending.status_code == 409
    anonymous()
    c = TestClient(app)
    invalid_answers = {view(c, t["token"]).text for t in (t1, t2)} | {view(c, "x" * 43).text}
    assert len(invalid_answers) == 1
    assert "invalid, expired or has been revoked" in invalid_answers.pop()
    retained = view(c, t3["token"])
    assert retained.status_code == 200
    assert retained.json()["investigation_id"] == iid


def test_only_owner_can_share_and_super_admin_can_revoke():
    as_user(OWNER)
    client = TestClient(app)
    iid = saved_investigation(client)
    share = client.post("/api/v1/shares", json={"investigation_id": iid}).json()
    as_user(OTHER)
    assert client.post("/api/v1/shares", json={"investigation_id": iid}).status_code == 404
    assert client.get("/api/v1/shares").json()["items"] == []
    assert client.delete(f"/api/v1/shares/{share['id']}").status_code == 404
    as_user(SUPER)
    assert len(client.get("/api/v1/shares").json()["items"]) == 1
    assert client.delete(f"/api/v1/shares/{share['id']}").json()["revoked_by"] == "admin@example.test"


def test_public_access_ends_at_exact_expiry(monkeypatch):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    monkeypatch.setattr("app.sharing._now", lambda: now)
    as_user(OWNER)
    client = TestClient(app)
    iid = saved_investigation(client)
    share = client.post("/api/v1/shares", json={"investigation_id": iid, "expires_in_hours": 1}).json()
    expiry = now + timedelta(hours=1)
    assert share["expires_at"] == expiry.isoformat()
    now = expiry - timedelta(microseconds=1)
    assert client.get("/api/v1/shares").json()["items"][0]["active"] is True
    anonymous()
    assert view(client, share["token"]).status_code == 200
    now = expiry
    denied = view(client, share["token"])
    assert denied.status_code == 404
    assert denied.json() == view(client, "x" * 43).json()
    as_user(OWNER)
    item = client.get("/api/v1/shares").json()["items"][0]
    assert item["active"] is False and item["revoked_at"] is None
    assert item["view_count"] == 1


def test_revoke_stops_repeat_views_and_preserves_first_revocation(monkeypatch):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    monkeypatch.setattr("app.sharing._now", lambda: now)
    as_user(OWNER)
    client = TestClient(app)
    iid = saved_investigation(client)
    share = client.post("/api/v1/shares", json={"investigation_id": iid}).json()
    path = f"/api/v1/shares/{share['id']}"
    anonymous()
    assert view(client, share["token"]).status_code == 200
    as_user(OWNER)
    first = client.delete(path).json()
    assert first["revoked_at"] == now.isoformat()
    assert first["revoked_by"] == OWNER["email"]
    anonymous()
    assert view(client, share["token"]).status_code == 404
    now += timedelta(minutes=1)
    as_user(SUPER)
    assert client.delete(path).json() == first
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        count = db.execute("SELECT COUNT(*) FROM audit_log WHERE action='share.revoked' AND target_id=?",
                           (share["id"],)).fetchone()[0]
    assert count == 1


def test_expiry_limits_and_sharing_switch():
    as_user(OWNER)
    client = TestClient(app)
    iid = saved_investigation(client)
    assert client.post("/api/v1/shares", json={"investigation_id": iid, "expires_in_hours": 31 * 24}).status_code == 422
    assert client.post("/api/v1/shares", json={"investigation_id": iid, "expires_in_hours": 0}).status_code == 422
    as_user(SUPER)
    assert client.put("/api/v1/admin/settings", json={"values": {"share_max_days": 0}}).status_code == 200
    as_user(OWNER)
    assert client.post("/api/v1/shares", json={"investigation_id": iid}).status_code == 403


def test_views_are_audited_and_viewer_needs_no_csrf_even_with_a_session_cookie():
    as_user(OWNER)
    client = TestClient(app)
    iid = saved_investigation(client)
    token = client.post("/api/v1/shares", json={"investigation_id": iid}).json()["token"]
    anonymous()
    c = TestClient(app)
    c.cookies.set("amlpro_session", "someone-elses-session")
    assert view(c, token).status_code == 200
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        actions = [r[0] for r in db.execute("SELECT action FROM audit_log WHERE action LIKE 'share.%'")]
    assert "share.created" in actions and "share.viewed" in actions
