import json
import os
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import audit
from app.db import connect
from app.main import app


@pytest.fixture(autouse=True)
def stores():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()


def _seed(n=5):
    with connect() as db:
        for i in range(n):
            audit.record(db, "test.event", actor={"id": "u1", "email": "u1@example.test", "role": "super_admin"},
                         target_type="thing", target_id=str(i), details={"i": i, "password": "never-stored"})


def test_chain_is_valid_and_secrets_are_redacted():
    _seed()
    result = audit.verify_chain()
    assert result["valid"] is True and result["entries_checked"] == 5
    with connect() as db:
        details = [json.loads(r[0]) for r in db.execute("SELECT details_json FROM audit_log")]
    assert all(d["password"] == "[redacted]" for d in details)


def test_audit_log_rejects_update_and_delete():
    _seed(2)
    with connect() as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("UPDATE audit_log SET action='forged' WHERE seq=1")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM audit_log WHERE seq=1")


def _raw_tamper(sql):
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        db.execute("DROP TRIGGER audit_log_no_update")
        db.execute("DROP TRIGGER audit_log_no_delete")
        db.execute(sql)


def test_modification_is_detected_even_if_triggers_are_dropped():
    _seed()
    _raw_tamper("UPDATE audit_log SET actor_email='someone-else@example.test' WHERE seq=3")
    result = audit.verify_chain()
    assert result["valid"] is False
    assert any("seq 3" in e and "modified" in e for e in result["errors"])


def test_deleting_a_middle_entry_is_detected():
    _seed()
    _raw_tamper("DELETE FROM audit_log WHERE seq=2")
    result = audit.verify_chain()
    assert result["valid"] is False


def test_tail_truncation_is_detected_by_signed_external_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_AUDIT_CHECKPOINT_DIR", str(tmp_path / "worm"))
    _seed(5)
    checkpoint = audit.create_checkpoint("tester")
    assert checkpoint["seq"] == 5
    assert (tmp_path / "worm" / audit.CHECKPOINT_FILE).exists()
    assert audit.verify_chain()["valid"] is True
    _raw_tamper("DELETE FROM audit_log WHERE seq>=4")
    result = audit.verify_chain()
    assert result["valid"] is False
    assert any("truncation" in e for e in result["errors"])


def test_forged_checkpoint_signature_is_detected():
    _seed(3)
    audit.create_checkpoint("tester")
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        db.execute("DROP TRIGGER audit_checkpoints_no_update")
        db.execute("UPDATE audit_checkpoints SET signature='00'")
    result = audit.verify_chain()
    assert result["valid"] is False and any("invalid signature" in e for e in result["errors"])


def test_automatic_checkpoints(monkeypatch):
    monkeypatch.setenv("AMLPRO_AUDIT_CHECKPOINT_INTERVAL", "2")
    _seed(5)
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_checkpoints").fetchone()[0] == 2
    assert audit.verify_chain()["valid"] is True


def test_case_actions_and_investigations_are_attributed_in_audit_api():
    client = TestClient(app)  # conftest authenticates as admin-1 via dependency override
    case = client.post("/api/v1/cases", json={"title": "Audit attribution case"}).json()
    client.post(f"/api/v1/cases/{case['id']}/notes", json={"body": "observation"})
    client.get("/api/v1/networks/catalog")
    events = client.get("/api/v1/audit/events?limit=50")
    assert events.status_code == 200
    actions = [e["action"] for e in events.json()["items"]]
    assert "case.case_created" in actions and "case.note_added" in actions
    assert "investigation.api_access" in actions
    assert all(e["actor_user_id"] == "admin-1" for e in events.json()["items"]
               if e["action"].startswith(("case.", "investigation.")))
    verify = client.get("/api/v1/audit/verify")
    assert verify.status_code == 200 and verify.json()["valid"] is True
    assert client.post("/api/v1/audit/checkpoints").status_code == 201


def test_audit_api_is_admin_only():
    from app.auth import get_current_user
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "analyst-1", "email": "a@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
    client = TestClient(app)
    assert client.get("/api/v1/audit/events").status_code == 403
    assert client.get("/api/v1/audit/verify").status_code == 403
    with connect() as db:
        denied = db.execute("SELECT COUNT(*) FROM audit_log WHERE action='authz.denied'").fetchone()[0]
    assert denied == 2


def test_cross_tenant_case_access_denial_is_audited():
    from app.auth import get_current_user
    client = TestClient(app)
    case_id = client.post("/api/v1/cases", json={"title": "Tenant A case"}).json()["id"]
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "intruder", "email": "x@other.test", "role": "super_admin", "tenant_id": "tenant-b", "is_active": True}
    assert client.get(f"/api/v1/cases/{case_id}").status_code == 404
    with connect() as db:
        row = db.execute("SELECT * FROM audit_log WHERE action='case.access_denied'").fetchone()
    assert row["actor_user_id"] == "intruder" and row["target_id"] == case_id and row["outcome"] == "denied"
