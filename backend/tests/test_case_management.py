from tests.conftest import login_with_csrf
import sqlite3
import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password, initialize_auth_store, get_current_user
from app.case_management import initialize_case_store
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "cases.sqlite3"))
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("AMLPRO_CASES_API_KEY", raising=False)
    initialize_case_store()
    initialize_auth_store()
    salt, digest = hash_password("Admin-Test-Password-2026!")
    analyst_salt, analyst_digest = hash_password("Analyst-Test-Password-2026!")
    with sqlite3.connect(tmp_path / "cases.sqlite3") as db:
        db.execute(
            "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES ('admin-1','admin@example.test','Admin',?,?, 'super_admin',1,'2026-01-01','2026-01-01')",
            (salt, digest),
        )
        db.execute(
            "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES ('analyst-1','analyst@example.test','Analyst',?,?, 'investigator',1,'2026-01-01','2026-01-01')",
            (analyst_salt, analyst_digest),
        )
    test_client = TestClient(app)
    login = login_with_csrf(test_client, json={
        "email": "admin@example.test", "password": "Admin-Test-Password-2026!"
    })
    assert login.status_code == 200
    return test_client


def test_create_list_and_get_case(client):
    created = client.post("/api/v1/cases", json={
        "title": "TRON wallet review",
        "description": "Initial review",
        "subject_address": "TSeedAddress",
        "network": "tron",
        "priority": "high",
        "assigned_to": "analyst@example.test",
    })
    assert created.status_code == 201
    case = created.json()
    assert case["id"].startswith("AML-")
    assert case["status"] == "open"

    listing = client.get("/api/v1/cases")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    detail = client.get(f"/api/v1/cases/{case['id']}")
    assert detail.status_code == 200
    assert detail.json()["title"] == "TRON wallet review"
    assert len(detail.json()["events"]) == 1
    assert detail.json()["events"][0]["actor"] == "admin@example.test"


def test_case_notes_evidence_and_status_audit(client):
    case = client.post("/api/v1/cases", json={"title": "Wallet tracing case"}).json()
    case_id = case["id"]

    note = client.post(f"/api/v1/cases/{case_id}/notes", json={
        "author": "Forged Author", "body": "Observed transfers require review."
    })
    assert note.status_code == 201
    assert note.json()["author"] == "admin@example.test"

    evidence = client.post(f"/api/v1/cases/{case_id}/evidence", json={
        "evidence_type": "transaction_hash",
        "label": "Relevant transaction",
        "reference": "0xabc123",
        "created_by": "Forged Author",
    })
    assert evidence.status_code == 201
    assert evidence.json()["created_by"] == "admin@example.test"

    updated = client.patch(f"/api/v1/cases/{case_id}", json={"status": "in_progress"})
    assert updated.status_code == 200
    detail = client.get(f"/api/v1/cases/{case_id}").json()
    assert len(detail["notes"]) == 1
    assert len(detail["evidence"]) == 1
    assert [event["event_type"] for event in detail["events"]] == [
        "case_created", "note_added", "evidence_added", "case_updated"
    ]


def test_case_validation_and_missing_case(client):
    invalid = client.post("/api/v1/cases", json={"title": "x", "priority": "urgent"})
    assert invalid.status_code == 422
    missing = client.get("/api/v1/cases/does-not-exist")
    assert missing.status_code == 404


def test_case_endpoints_require_authenticated_session():
    client = TestClient(app)
    assert client.get("/api/v1/cases").status_code == 401
    assert client.post("/api/v1/cases", json={"title": "Unauthenticated"}).status_code == 401



def test_analyst_case_ownership_and_tenant_isolation(client):
    owned = client.post("/api/v1/cases", json={"title": "Analyst owned case"})
    assert owned.status_code == 201
    owned_id = owned.json()["id"]

    # A different analyst in the same tenant cannot enumerate or read this case.
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "analyst-1", "email": "analyst@example.test",
        "display_name": "Analyst", "role": "investigator",
        "tenant_id": "default", "is_active": True,
    }
    assert client.get(f"/api/v1/cases/{owned_id}").status_code == 404
    assert client.get(f"/api/v1/case-ai/{owned_id}/handover").status_code == 404
    listing = client.get("/api/v1/cases")
    assert listing.status_code == 200
    assert listing.json()["total"] == 0

    # The case owner can read and add notes.
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "admin-1", "email": "admin@example.test",
        "display_name": "Owner", "role": "investigator",
        "tenant_id": "default", "is_active": True,
    }
    assert client.get(f"/api/v1/cases/{owned_id}").status_code == 200
    note = client.post(f"/api/v1/cases/{owned_id}/notes", json={"body": "Owned case note"})
    assert note.status_code == 201
    assert note.json()["author"] == "admin@example.test"

    # Even an administrator from another tenant cannot read this case.
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "other-admin", "email": "other@example.test",
        "display_name": "Other Tenant Admin", "role": "super_admin",
        "tenant_id": "tenant-other", "is_active": True,
    }
    assert client.get(f"/api/v1/cases/{owned_id}").status_code == 404
    app.dependency_overrides.pop(get_current_user, None)


def test_designated_reviewer_can_read_export_and_download_without_edit_access(client, monkeypatch):
    case = client.post("/api/v1/cases", json={"title": "Case for external review"}).json()
    url = f"/api/v1/cases/{case['id']}"
    upload = client.post(url + "/evidence/files", files={"file": ("review.txt", b"test evidence", "text/plain")})
    assert upload.status_code == 201
    file_url = url + "/evidence/files/" + upload.json()["id"]
    assert client.patch(url, json={"reviewer_email": "unknown@example.test"}).status_code == 400
    granted = client.patch(url, json={"reviewer_email": "analyst@example.test"})
    assert granted.status_code == 200
    assert granted.json()["reviewer_user_id"] == "analyst-1"

    reviewer = {"id": "analyst-1", "email": "analyst@example.test", "role": "investigator", "tenant_id": "default"}
    with monkeypatch.context() as context:
        context.setitem(app.dependency_overrides, get_current_user, lambda: reviewer)
        assert client.get("/api/v1/cases").json()["total"] == 1
        detail = client.get(url).json()
        assert detail["can_edit"] is False
        assert any(event["event_type"] == "reviewer_changed" for event in detail["events"])
        assert client.get(url + "/report?format=json").status_code == 200
        assert client.get(file_url + "/download").content == b"test evidence"
        assert client.patch(url, json={"title": "Attempted edit"}).status_code == 404
        assert client.post(url + "/notes", json={"body": "Attempted edit"}).status_code == 404
        assert client.post(url + "/evidence/verify").status_code == 404
        reviewer["tenant_id"] = "other"
        assert client.get(file_url + "/download").status_code == 404
        reviewer["tenant_id"] = "default"

    assert client.patch(url, json={"status": "closed"}).status_code == 200
    revoked = client.patch(url, json={"reviewer_email": ""})
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "closed" and revoked.json()["reviewer_user_id"] is None
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: reviewer)
    assert client.get(url).status_code == 404
    assert client.get("/api/v1/cases").json()["total"] == 0
