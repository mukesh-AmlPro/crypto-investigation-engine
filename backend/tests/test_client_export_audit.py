import json
import uuid

from fastapi.testclient import TestClient

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.main import app


def _event(client_event_id=None):
    return {
        "client_event_id": str(client_event_id or uuid.uuid4()),
        "export_kind": "investigation_graph",
        "format": "json",
        "mime_type": "application/json",
        "content_sha256": "a" * 64,
        "byte_count": 128,
        "item_count": 3,
    }


def test_browser_export_records_actor_digest_and_bounded_metadata():
    response = TestClient(app).post("/api/v1/audit/client-exports", json=_event())
    assert response.status_code == 200
    assert response.json() == {"recorded": True, "duplicate": False}

    with connect() as db:
        audit.ensure_audit_schema(db)
        row = db.execute(
            """SELECT created_at,tenant_id,actor_user_id,actor_email,actor_role,action,outcome,
                      target_type,target_id,details_json
               FROM audit_log WHERE action='export.client_download_initiated'"""
        ).fetchone()

    assert row is not None
    assert row["created_at"]
    assert (row["tenant_id"], row["actor_user_id"], row["actor_email"], row["actor_role"]) == (
        "default", "admin-1", "admin@example.test", "super_admin"
    )
    assert (row["action"], row["outcome"], row["target_type"]) == (
        "export.client_download_initiated", "success", "browser_export"
    )
    details = json.loads(row["details_json"])
    assert details == {
        "source": "browser_client_assertion",
        "export_kind": "investigation_graph",
        "format": "json",
        "mime_type": "application/json",
        "content_sha256": "a" * 64,
        "byte_count": 128,
        "item_count": 3,
    }
    assert "address" not in row["details_json"]
    assert "filename" not in row["details_json"]
    assert "transaction" not in row["details_json"]


def test_browser_export_event_is_idempotent_and_rejects_reused_id_with_different_metadata():
    event_id = uuid.uuid4()
    first = TestClient(app).post("/api/v1/audit/client-exports", json=_event(event_id))
    duplicate = TestClient(app).post("/api/v1/audit/client-exports", json=_event(event_id))
    altered = _event(event_id)
    altered["content_sha256"] = "b" * 64
    conflict = TestClient(app).post("/api/v1/audit/client-exports", json=altered)

    assert first.status_code == 200 and first.json()["duplicate"] is False
    assert duplicate.status_code == 200 and duplicate.json()["duplicate"] is True
    assert conflict.status_code == 409
    with connect() as db:
        count = db.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action='export.client_download_initiated'"
        ).fetchone()[0]
    assert count == 1


def test_browser_export_rejects_format_mismatch_extra_fields_and_oversized_payload():
    client = TestClient(app)
    mismatch = _event()
    mismatch["mime_type"] = "text/csv"
    extra = _event()
    extra["filename"] = "sensitive-wallet.csv"
    oversized = _event()
    oversized["byte_count"] = 50_000_001

    assert client.post("/api/v1/audit/client-exports", json=mismatch).status_code == 422
    assert client.post("/api/v1/audit/client-exports", json=extra).status_code == 422
    assert client.post("/api/v1/audit/client-exports", json=oversized).status_code == 422


def test_browser_export_requires_authenticated_user():
    original = app.dependency_overrides.pop(get_current_user, None)
    try:
        response = TestClient(app).post("/api/v1/audit/client-exports", json=_event())
    finally:
        if original is not None:
            app.dependency_overrides[get_current_user] = original
    assert response.status_code == 401
