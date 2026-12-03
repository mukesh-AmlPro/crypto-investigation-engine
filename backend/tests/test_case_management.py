import pytest
from fastapi.testclient import TestClient

from app.case_management import initialize_case_store
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "cases.sqlite3"))
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("AMLPRO_CASES_API_KEY", raising=False)
    initialize_case_store()
    return TestClient(app)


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


def test_case_notes_evidence_and_status_audit(client):
    case = client.post("/api/v1/cases", json={"title": "Wallet tracing case"}).json()
    case_id = case["id"]

    note = client.post(f"/api/v1/cases/{case_id}/notes", json={
        "author": "Analyst One", "body": "Observed transfers require review."
    })
    assert note.status_code == 201

    evidence = client.post(f"/api/v1/cases/{case_id}/evidence", json={
        "evidence_type": "transaction_hash",
        "label": "Relevant transaction",
        "reference": "0xabc123",
        "created_by": "Analyst One",
    })
    assert evidence.status_code == 201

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


def test_case_api_requires_key_when_configured(client, monkeypatch):
    monkeypatch.setenv("AMLPRO_CASES_API_KEY", "test-secret")
    denied = client.get("/api/v1/cases")
    assert denied.status_code == 401
    allowed = client.get("/api/v1/cases", headers={"X-AMLPro-API-Key": "test-secret"})
    assert allowed.status_code == 200


def test_case_api_fails_closed_in_production_without_key(client, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    denied = client.get("/api/v1/cases")
    assert denied.status_code == 503
