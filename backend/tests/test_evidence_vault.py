import hashlib
import os
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.evidence_vault import vault_root
from app.main import app

PAYLOAD = b"tx 0xabc -> 0xdef 1000 USDT\n" * 50


@pytest.fixture()
def client_case():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    client = TestClient(app)
    case_id = client.post("/api/v1/cases", json={"title": "Evidence vault case"}).json()["id"]
    return client, case_id


def _upload(client, case_id, data=PAYLOAD, name="export.csv"):
    return client.post(f"/api/v1/cases/{case_id}/evidence/files",
                       files={"file": (name, data, "text/csv")},
                       data={"label": "Exchange export", "description": "Provided by exchange"})


def test_upload_is_encrypted_hashed_and_downloadable(client_case):
    client, case_id = client_case
    uploaded = _upload(client, case_id)
    assert uploaded.status_code == 201, uploaded.text
    item = uploaded.json()
    assert item["sha256"] == hashlib.sha256(PAYLOAD).hexdigest()
    assert "storage_key" not in item

    stored = [p for p in vault_root().rglob("*.enc")]
    assert len(stored) == 1
    assert PAYLOAD[:20] not in stored[0].read_bytes()  # ciphertext at rest
    if os.name == "posix":
        assert oct(stored[0].stat().st_mode)[-3:] == "600"

    download = client.get(f"/api/v1/cases/{case_id}/evidence/files/{item['id']}/download")
    assert download.status_code == 200
    assert download.content == PAYLOAD
    assert download.headers["x-evidence-sha256"] == item["sha256"]
    assert download.headers["content-type"] == "application/octet-stream"
    assert "attachment" in download.headers["content-disposition"]

    detail = client.get(f"/api/v1/cases/{case_id}").json()
    assert detail["evidence_files"][0]["id"] == item["id"]
    assert any(e["reference"] == "sha256:" + item["sha256"] for e in detail["evidence"])
    assert "evidence_file_uploaded" in [e["event_type"] for e in detail["events"]]


def test_tampered_ciphertext_is_detected_and_not_released(client_case):
    client, case_id = client_case
    item = _upload(client, case_id).json()
    path = next(vault_root().rglob("*.enc"))
    raw = bytearray(path.read_bytes())
    raw[40] ^= 0x01
    path.write_bytes(bytes(raw))
    verify = client.get(f"/api/v1/cases/{case_id}/evidence/files/{item['id']}/verify")
    assert verify.status_code == 200 and verify.json()["intact"] is False
    download = client.get(f"/api/v1/cases/{case_id}/evidence/files/{item['id']}/download")
    assert download.status_code == 409


def test_substituted_file_with_valid_encryption_fails_hash_check(client_case):
    from app.crypto_utils import encrypt_bytes
    client, case_id = client_case
    item = _upload(client, case_id).json()
    path = next(vault_root().rglob("*.enc"))
    path.write_bytes(encrypt_bytes(b"forged replacement content"))
    result = client.post(f"/api/v1/cases/{case_id}/evidence/verify").json()
    assert result["all_intact"] is False and result["results"][0]["status"] == "hash_mismatch"


def test_missing_file_is_reported(client_case):
    client, case_id = client_case
    item = _upload(client, case_id).json()
    next(vault_root().rglob("*.enc")).unlink()
    result = client.get(f"/api/v1/cases/{case_id}/evidence/files/{item['id']}/verify").json()
    assert result["status"] == "missing" and result["intact"] is False


def test_empty_case_does_not_claim_evidence_was_verified(client_case):
    client, case_id = client_case
    result = client.post(f"/api/v1/cases/{case_id}/evidence/verify").json()
    assert result["files_checked"] == result["unavailable"] == 0
    assert result["all_intact"] is False


def test_size_limit_and_empty_files(client_case, monkeypatch):
    client, case_id = client_case
    monkeypatch.setenv("AMLPRO_EVIDENCE_MAX_BYTES", "100")
    assert _upload(client, case_id, data=b"x" * 101).status_code == 413
    assert _upload(client, case_id, data=b"").status_code == 400
    assert list(vault_root().rglob("*.enc")) == []


def test_filename_is_sanitized(client_case):
    client, case_id = client_case
    item = _upload(client, case_id, name='../../etc/"passwd"<script>.txt').json()
    assert "/" not in item["original_filename"] and '"' not in item["original_filename"]
    assert "<" not in item["original_filename"]


def test_other_analyst_cannot_access_evidence(client_case):
    client, case_id = client_case
    item = _upload(client, case_id).json()
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "analyst-x", "email": "x@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
    assert client.get(f"/api/v1/cases/{case_id}/evidence/files/{item['id']}/download").status_code == 404
    assert _upload(client, case_id).status_code == 404


def test_retention_and_legal_hold_block_deletion(client_case, monkeypatch):
    client, case_id = client_case
    item = _upload(client, case_id).json()
    url = f"/api/v1/cases/{case_id}/evidence/files/{item['id']}"
    assert client.delete(url).status_code == 409  # still within retention
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        db.execute("UPDATE evidence_files SET retention_until='2000-01-01T00:00:00+00:00'")
    assert client.patch(url + "/legal-hold", json={"legal_hold": True}).status_code == 200
    assert client.delete(url).status_code == 409  # legal hold
    client.patch(url + "/legal-hold", json={"legal_hold": False})
    deleted = client.delete(url)
    assert deleted.status_code == 200
    assert list(vault_root().rglob("*.enc")) == []
    assert client.get(url + "/download").status_code == 410
    listing = client.get(f"/api/v1/cases/{case_id}/evidence/files").json()["items"]
    assert listing[0]["available"] is False and listing[0]["sha256"] == item["sha256"]
    report = client.post(f"/api/v1/cases/{case_id}/evidence/verify").json()
    assert report["files_checked"] == report["unavailable"] == 1
    assert report["failures"] == 0 and report["all_intact"] is False
    assert report["results"][0]["status"] == "deleted"
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        outcome = db.execute("SELECT outcome FROM audit_log WHERE action=? AND target_id=?",
                             ("evidence.verified", item["id"])).fetchone()
    assert outcome == ("failure",)


def test_closed_case_rejects_new_evidence(client_case):
    client, case_id = client_case
    client.patch(f"/api/v1/cases/{case_id}", json={"status": "closed"})
    assert _upload(client, case_id).status_code == 409

