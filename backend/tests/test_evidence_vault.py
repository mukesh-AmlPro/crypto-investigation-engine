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
    ledger_item = next(e for e in detail["evidence"] if e["reference"] == "sha256:" + item["sha256"])
    assert ledger_item["verification_status"] == "integrity_verified"
    assert ledger_item["linked_findings"] == []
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
    detail = client.get(f"/api/v1/cases/{case_id}").json()
    assert detail["evidence"][0]["verification_status"] == "integrity_failed"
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
    detail = client.get(f"/api/v1/cases/{case_id}").json()
    assert detail["evidence"][0]["verification_status"] == "integrity_unavailable"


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



def test_graph_snapshot_is_canonical_encrypted_evidence_with_atomic_ledger_event(client_case):
    import json

    client, case_id = client_case
    graph = {"edges": [{"id": "e1", "tx_hash": "tx-observed", "source": "a", "target": "b"}],
             "nodes": [{"id": "b"}, {"id": "a"}]}
    response = client.post(f"/api/v1/cases/{case_id}/evidence/snapshots",
                           json={"schema_version": 1, "graph": graph})
    assert response.status_code == 201, response.text
    result = response.json()
    canonical = json.dumps({"schema_version": 1, "graph": graph}, sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    assert result["sha256"] == hashlib.sha256(canonical).hexdigest()
    assert result["size_bytes"] == len(canonical)
    assert result["file"]["sha256"] == result["sha256"]
    assert result["file"]["scan_status"] == "not_required"
    assert "storage_key" not in result["file"]

    downloaded = client.get(
        f"/api/v1/cases/{case_id}/evidence/files/{result['snapshot_id']}/download")
    assert downloaded.status_code == 200 and downloaded.content == canonical
    verified = client.get(
        f"/api/v1/cases/{case_id}/evidence/files/{result['snapshot_id']}/verify")
    assert verified.status_code == 200 and verified.json()["intact"] is True

    detail = client.get(f"/api/v1/cases/{case_id}").json()
    entry = next(item for item in detail["evidence"] if item["id"] == result["evidence_id"])
    assert entry["evidence_type"] == "investigation_snapshot"
    assert entry["source"] == "AMLPro graph snapshot"
    assert entry["captured_at"] and entry["retrieved_at"]
    assert entry["verification_status"] == "integrity_verified"
    assert entry["reference"] == "sha256:" + result["sha256"]
    assert "investigation_snapshot_frozen" in [event["event_type"] for event in detail["events"]]
    frozen_event = next(event for event in detail["events"]
                        if event["event_type"] == "investigation_snapshot_frozen")
    assert "graph" not in frozen_event["details_json"]


def test_snapshot_rejects_invalid_shape_closed_case_and_oversize(client_case, monkeypatch):
    client, case_id = client_case
    url = f"/api/v1/cases/{case_id}/evidence/snapshots"
    assert client.post(url, json={"schema_version": 1, "graph": {"nodes": []}}).status_code == 422
    assert client.post(url, json={"schema_version": 2, "graph": {"nodes": [], "edges": []}}).status_code == 422

    monkeypatch.setenv("AMLPRO_EVIDENCE_MAX_BYTES", "80")
    oversized = client.post(url, json={"schema_version": 1,
                                      "graph": {"nodes": [{"id": "x" * 100}], "edges": []}})
    assert oversized.status_code == 413
    monkeypatch.delenv("AMLPRO_EVIDENCE_MAX_BYTES", raising=False)

    client.patch(f"/api/v1/cases/{case_id}", json={"status": "closed"})
    assert client.post(url, json={"schema_version": 1, "graph": {"nodes": [], "edges": []}}).status_code == 409
    assert list(vault_root().rglob("*.enc")) == []


def test_snapshot_requires_case_edit_permission(client_case):
    client, case_id = client_case
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "another-investigator", "email": "other@example.test", "role": "investigator",
        "tenant_id": "default", "is_active": True}
    try:
        response = client.post(f"/api/v1/cases/{case_id}/evidence/snapshots",
                               json={"schema_version": 1, "graph": {"nodes": [], "edges": []}})
        assert response.status_code == 404
        assert list(vault_root().rglob("*.enc")) == []
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_snapshot_rejects_lone_surrogate_with_validation_error(client_case):
    client, case_id = client_case
    malformed_unicode = '{"schema_version":1,"graph":{"nodes":[{"id":"\\ud800"}],"edges":[]}}'
    response = client.post(f"/api/v1/cases/{case_id}/evidence/snapshots", data=malformed_unicode,
                           headers={"content-type": "application/json"})
    assert response.status_code == 422
    assert list(vault_root().rglob("*.enc")) == []


def test_tenant_storage_ceiling_refuses_before_writing_and_frees_on_delete(client_case, monkeypatch):
    """S1.16 zero-spend: total live evidence per organisation is capped so the free volume never fills up."""
    client, case_id = client_case
    monkeypatch.setenv("AMLPRO_EVIDENCE_TENANT_MAX_BYTES", str(len(PAYLOAD) * 2))
    first = _upload(client, case_id)
    assert first.status_code == 201
    assert _upload(client, case_id).status_code == 201
    stored = len(list(vault_root().rglob("*.enc")))
    refused = _upload(client, case_id)
    assert refused.status_code == 413
    detail = refused.json()["detail"]
    assert detail["code"] == "evidence_storage_limit_reached"
    assert detail["used_bytes"] == len(PAYLOAD) * 2 and detail["limit_bytes"] == len(PAYLOAD) * 2
    assert len(list(vault_root().rglob("*.enc"))) == stored  # nothing written for the refused file
    from app.db import connect
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='evidence.storage_limit_reached'").fetchone()[0] == 1

    # Deleting evidence that is past retention frees its space for new uploads.
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        db.execute("UPDATE evidence_files SET retention_until='2000-01-01T00:00:00+00:00'")
    assert client.delete(f"/api/v1/cases/{case_id}/evidence/files/{first.json()['id']}").status_code == 200
    assert _upload(client, case_id).status_code == 201


def test_tenant_storage_limit_setting_is_bounded(monkeypatch):
    from app.evidence_vault import tenant_storage_limit_bytes
    monkeypatch.delenv("AMLPRO_EVIDENCE_TENANT_MAX_BYTES", raising=False)
    assert tenant_storage_limit_bytes() == 1024 ** 3
    monkeypatch.setenv("AMLPRO_EVIDENCE_TENANT_MAX_BYTES", "0")
    assert tenant_storage_limit_bytes() == 1
    monkeypatch.setenv("AMLPRO_EVIDENCE_TENANT_MAX_BYTES", "plenty")
    assert tenant_storage_limit_bytes() == 1024 ** 3


def test_custody_record_lists_each_action_on_one_file_in_order(client_case, monkeypatch):
    client, case_id = client_case
    first = _upload(client, case_id).json()
    other = _upload(client, case_id, data=b"other file\n", name="other.csv").json()
    base = f"/api/v1/cases/{case_id}/evidence/files/{first['id']}"
    assert client.get(base + "/download").status_code == 200
    assert client.get(base + "/verify").status_code == 200
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        db.execute("UPDATE evidence_files SET retention_until='2000-01-01T00:00:00+00:00' WHERE id=?", (first["id"],))
    assert client.patch(base + "/legal-hold", json={"legal_hold": True}).status_code == 200
    assert client.patch(base + "/legal-hold", json={"legal_hold": False}).status_code == 200
    assert client.delete(base).status_code == 200
    client.get(f"/api/v1/cases/{case_id}/evidence/files/{other['id']}/download")

    body = client.get(base + "/custody")
    assert body.status_code == 200, body.text
    data = body.json()
    labels = [e["label"] for e in data["events"]]
    assert labels == ["Uploaded to the encrypted vault", "Downloaded after integrity check", "Integrity verified",
                      "Legal hold set", "Legal hold removed", "Encrypted file deleted (metadata and hash kept)"]
    assert [e["seq"] for e in data["events"]] == sorted(e["seq"] for e in data["events"])
    assert all(len(e["audit_entry_hash"]) == 64 and e["actor_email"] for e in data["events"])
    assert data["file"]["sha256"] == first["sha256"] and data["file"]["available"] is False
    assert data["truncated"] is False and data["limitations"]
    # Only safe, bounded details are returned (no filename or case identifiers duplicated per event).
    assert all(set(e["details"]) <= {"status", "sha256", "size_bytes", "legal_hold", "malware_scan", "detected_type"}
               for e in data["events"])

    other_events = client.get(f"/api/v1/cases/{case_id}/evidence/files/{other['id']}/custody").json()["events"]
    assert [e["action"] for e in other_events] == ["case.evidence_file_uploaded", "evidence.downloaded"]


def test_custody_records_failed_integrity_and_refuses_unknown_or_foreign_files(client_case):
    client, case_id = client_case
    item = _upload(client, case_id).json()
    for path in vault_root().rglob("*.enc"):
        path.write_bytes(b"tampered")
    assert client.get(f"/api/v1/cases/{case_id}/evidence/files/{item['id']}/download").status_code == 409
    events = client.get(f"/api/v1/cases/{case_id}/evidence/files/{item['id']}/custody").json()["events"]
    assert events[-1]["label"] == "Download refused: integrity check failed" and events[-1]["outcome"] == "failure"

    assert client.get(f"/api/v1/cases/{case_id}/evidence/files/not-a-file/custody").status_code == 404
    other_case = client.post("/api/v1/cases", json={"title": "Other case"}).json()["id"]
    # A file id from another case is not resolvable through this case.
    assert client.get(f"/api/v1/cases/{other_case}/evidence/files/{item['id']}/custody").status_code == 404
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "analyst-x", "email": "x@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
    assert client.get(f"/api/v1/cases/{case_id}/evidence/files/{item['id']}/custody").status_code == 404


def test_custody_starts_with_snapshot_freeze_for_graph_snapshots(client_case):
    client, case_id = client_case
    snap = client.post(f"/api/v1/cases/{case_id}/evidence/snapshots",
                       json={"schema_version": 1, "graph": {"nodes": [{"id": "a"}], "edges": []}})
    assert snap.status_code == 201, snap.text
    file_id = snap.json()["snapshot_id"]
    events = client.get(f"/api/v1/cases/{case_id}/evidence/files/{file_id}/custody").json()["events"]
    assert [e["label"] for e in events] == ["Investigation snapshot frozen into the encrypted vault"]
