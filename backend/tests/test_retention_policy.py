import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user, require_recent_authentication
from app.case_management import initialize_case_store
from app.db import connect
from app.intel.workspace import ensure_schema as ensure_workspace_schema
from app.main import app
from app.retention import retention_deadline, retention_expired

ADMIN = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin",
         "tenant_id": "default", "is_active": True}
ANALYST = {"id": "analyst-1", "email": "analyst@example.test", "role": "investigator",
           "tenant_id": "default", "is_active": True}


@pytest.fixture
def retention_client(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "retention.sqlite3"))
    monkeypatch.setenv("AMLPRO_EVIDENCE_RETENTION_DAYS", "30")
    monkeypatch.setenv("ENVIRONMENT", "development")
    initialize_case_store()
    client = TestClient(app)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: ADMIN)
    monkeypatch.setitem(app.dependency_overrides, require_recent_authentication, lambda: True)
    yield client, tmp_path / "retention.sqlite3"
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(require_recent_authentication, None)


def test_retention_deadlines_are_utc_and_reuse_existing_evidence_setting(monkeypatch):
    monkeypatch.setenv("AMLPRO_EVIDENCE_RETENTION_DAYS", "30")
    deadline = retention_deadline("2026-01-01T00:00:00-05:00")
    assert deadline == "2026-01-31T05:00:00+00:00"
    assert retention_expired("2020-01-01T00:00:00Z", now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert not retention_expired("2027-01-01T00:00:00Z", now=datetime(2026, 1, 1, tzinfo=timezone.utc))


def test_case_migration_backfills_retention_without_losing_legacy_data(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy.sqlite3"
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(db_path))
    monkeypatch.setenv("AMLPRO_EVIDENCE_RETENTION_DAYS", "30")
    with sqlite3.connect(db_path) as db:
        db.execute("""CREATE TABLE cases (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
            subject_address TEXT NOT NULL DEFAULT '', network TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open', priority TEXT NOT NULL DEFAULT 'medium',
            assigned_to TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            closed_at TEXT)""")
        db.execute("INSERT INTO cases (id,title,created_at,updated_at) VALUES ('legacy','Legacy case','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')")
    initialize_case_store()
    with sqlite3.connect(db_path) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT title, retention_until, legal_hold, deletion_requested_at FROM cases WHERE id='legacy'").fetchone()
    assert row["title"] == "Legacy case"
    assert row["retention_until"] == "2026-01-31T00:00:00+00:00"
    assert row["legal_hold"] == 0 and row["deletion_requested_at"] is None


def test_case_deletion_request_requires_expiry_closed_case_and_no_hold(retention_client):
    client, db_path = retention_client
    case = client.post("/api/v1/cases", json={"title": "Retention test case"}).json()
    case_id = case["id"]
    assert case["retention_until"] and case["legal_hold"] is False

    assert client.post(f"/api/v1/cases/{case_id}/deletion-request").status_code == 409
    assert client.patch(f"/api/v1/cases/{case_id}", json={"status": "closed"}).status_code == 200
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE cases SET retention_until='2000-01-01T00:00:00+00:00' WHERE id=?", (case_id,))

    held = client.patch(f"/api/v1/cases/{case_id}/legal-hold", json={"legal_hold": True})
    assert held.status_code == 200 and held.json()["legal_hold"] is True
    assert client.post(f"/api/v1/cases/{case_id}/deletion-request").status_code == 409

    released = client.patch(f"/api/v1/cases/{case_id}/legal-hold", json={"legal_hold": False})
    assert released.status_code == 200
    requested = client.post(f"/api/v1/cases/{case_id}/deletion-request")
    assert requested.status_code == 202
    assert requested.json()["physical_deletion"] is False
    assert requested.json()["case"]["deletion_requested_at"]
    assert client.post(f"/api/v1/cases/{case_id}/deletion-request").status_code == 409
    assert client.get(f"/api/v1/cases/{case_id}").status_code == 200
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM cases WHERE id=?", (case_id,)).fetchone()[0] == 1
        events = [row[0] for row in db.execute("SELECT event_type FROM case_events WHERE case_id=?", (case_id,))]
        actions = [row[0] for row in db.execute(
            "SELECT action FROM audit_log WHERE target_type='case' AND target_id=?", (case_id,)
        )]
    assert "case_legal_hold_changed" in events
    assert "case_deletion_requested" in events
    assert "case.case_deletion_requested" in actions


def test_case_hold_and_deletion_mutations_require_super_admin(retention_client, monkeypatch):
    client, _ = retention_client
    case = client.post("/api/v1/cases", json={"title": "Restricted retention case"}).json()
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: ANALYST)
    assert client.patch(f"/api/v1/cases/{case['id']}/legal-hold", json={"legal_hold": True}).status_code == 403
    assert client.post(f"/api/v1/cases/{case['id']}/deletion-request").status_code == 403


def test_saved_investigation_deletion_is_pending_and_inherits_case_hold(retention_client):
    client, db_path = retention_client
    case = client.post("/api/v1/cases", json={"title": "Linked case"}).json()
    saved = client.post("/api/v1/workspace/investigations", json={
        "title": "Saved evidence graph", "case_id": case["id"], "snapshot": {"finding": "fixture"}
    }).json()
    iid = saved["id"]
    assert saved["retention_until"] and saved["legal_hold"] is False

    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE investigations SET retention_until='2000-01-01T00:00:00+00:00' WHERE id=?", (iid,))
        db.execute("UPDATE cases SET retention_until='2000-01-01T00:00:00+00:00' WHERE id=?", (case["id"],))
    assert client.delete(f"/api/v1/workspace/investigations/{iid}").status_code == 409
    client.patch(f"/api/v1/cases/{case['id']}", json={"status": "closed"})
    held = client.patch(f"/api/v1/cases/{case['id']}/legal-hold", json={"legal_hold": True})
    assert held.status_code == 200
    assert client.delete(f"/api/v1/workspace/investigations/{iid}").status_code == 409

    client.patch(f"/api/v1/cases/{case['id']}/legal-hold", json={"legal_hold": False})
    requested = client.delete(f"/api/v1/workspace/investigations/{iid}")
    assert requested.status_code == 202
    assert requested.json()["physical_deletion"] is False
    assert requested.json()["investigation"]["deletion_requested_at"]
    listed = client.get("/api/v1/workspace/investigations").json()["items"]
    listed_item = next(item for item in listed if item["id"] == iid)
    assert listed_item["legal_hold"] is False and listed_item["deletion_requested_at"]
    assert client.get(f"/api/v1/workspace/investigations/{iid}").status_code == 200
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM investigations WHERE id=?", (iid,)).fetchone()[0] == 1
        action = db.execute(
            "SELECT action FROM audit_log WHERE target_type='investigation' AND target_id=? ORDER BY seq DESC LIMIT 1",
            (iid,),
        ).fetchone()[0]
    assert action == "investigation.deletion_requested"


def test_investigation_legal_hold_endpoint_is_admin_only_and_audited(retention_client, monkeypatch):
    client, db_path = retention_client
    saved = client.post("/api/v1/workspace/investigations", json={"title": "Hold test"}).json()
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE investigations SET retention_until='2000-01-01T00:00:00+00:00' WHERE id=?", (saved["id"],))
    held = client.patch(f"/api/v1/workspace/investigations/{saved['id']}/legal-hold",
                        json={"legal_hold": True})
    assert held.status_code == 200 and held.json()["legal_hold"] is True
    assert client.delete(f"/api/v1/workspace/investigations/{saved['id']}").status_code == 409
    with sqlite3.connect(db_path) as db:
        action = db.execute(
            "SELECT action FROM audit_log WHERE target_type='investigation' AND target_id=? ORDER BY seq DESC LIMIT 1",
            (saved["id"],),
        ).fetchone()[0]
    assert action == "investigation.legal_hold_changed"
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: ANALYST)
    assert client.patch(f"/api/v1/workspace/investigations/{saved['id']}/legal-hold",
                        json={"legal_hold": False}).status_code == 403


def test_investigation_migration_backfills_retention_metadata(retention_client):
    _, db_path = retention_client
    with sqlite3.connect(db_path) as db:
        db.execute("DROP TABLE IF EXISTS investigations")
        db.execute("""CREATE TABLE investigations (
            id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL, title TEXT NOT NULL,
            network TEXT, address TEXT, notes TEXT NOT NULL DEFAULT '', snapshot_json TEXT NOT NULL DEFAULT '{}',
            graph_json TEXT NOT NULL DEFAULT '{}', snapshot_sha256 TEXT, case_id TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
        db.execute("""INSERT INTO investigations
                      (id,tenant_id,owner_user_id,title,created_at,updated_at)
                      VALUES ('legacy-inv','default','admin-1','Legacy investigation',
                              '2026-01-01T00:00:00Z','2026-01-02T00:00:00Z')""")
    with connect() as db:
        ensure_workspace_schema(db)
        row = db.execute("SELECT retention_until, legal_hold, deletion_requested_at FROM investigations WHERE id='legacy-inv'").fetchone()
    assert row["retention_until"] == "2026-01-31T00:00:00+00:00"
    assert row["legal_hold"] == 0 and row["deletion_requested_at"] is None


def test_investigator_cannot_probe_unowned_linked_case_retention(retention_client, monkeypatch):
    client, db_path = retention_client
    case = client.post("/api/v1/cases", json={"title": "Other investigator case"}).json()
    case_id = case["id"]
    assert client.patch(f"/api/v1/cases/{case_id}", json={"status": "closed"}).status_code == 200
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE cases SET retention_until='2000-01-01T00:00:00+00:00' WHERE id=?", (case_id,))

    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: ANALYST)
    saved = client.post("/api/v1/workspace/investigations", json={
        "title": "Investigation with an unowned case reference", "case_id": case_id
    }).json()
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE investigations SET retention_until='2000-01-01T00:00:00+00:00' WHERE id=?",
                   (saved["id"],))
    response = client.delete(f"/api/v1/workspace/investigations/{saved['id']}")
    assert response.status_code == 404
    with sqlite3.connect(db_path) as db:
        row = db.execute("SELECT deletion_requested_at FROM investigations WHERE id=?", (saved["id"],)).fetchone()
        assert row[0] is None
        denial = db.execute(
            "SELECT action FROM audit_log WHERE action='case.access_denied' AND target_id=? ORDER BY seq DESC LIMIT 1",
            (case_id,),
        ).fetchone()
    assert denial is not None
