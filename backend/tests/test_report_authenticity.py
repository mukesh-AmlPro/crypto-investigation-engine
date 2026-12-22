"""S8.19.14 public report authenticity checker: the whole JSON export is checked and its content hash recomputed.

TEST FIXTURE data only (synthetic case, example.test accounts, well-known public test address)."""
import base64
import copy
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import app

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
INV = {"id": "inv-auth-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
URL = "/api/v1/public/report-verify-document"


@pytest.fixture()
def client():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    app.dependency_overrides[get_current_user] = lambda: INV
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def _exported_report(client):
    cid = client.post("/api/v1/cases", json={"title": "TEST FIXTURE authenticity case", "subject_address": ADDR,
                                              "network": "bitcoin", "description": "Synthetic"}).json()["id"]
    assert client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "fact", "body": "TEST FIXTURE: 1 BTC sent"}).status_code == 201
    first = client.get(f"/api/v1/cases/{cid}/report?format=json")
    assert first.status_code == 200
    # A second export carries the first export's report_generated event in its timeline; the hash must still recompute.
    second = client.get(f"/api/v1/cases/{cid}/report?format=json").json()
    assert any(e["event_type"] == "report_generated" for e in second["timeline"])
    return cid, json.loads(json.dumps(second))  # exactly what a recipient parses from the file


def _public():
    return TestClient(app)  # no session: the checker is public and stateless


def test_genuine_signed_report_is_authentic(client):
    _, report = _exported_report(client)
    assert report["signature"]["status"] == "signed"
    d = _public().post(URL, content=json.dumps(report, indent=2)).json()
    assert d["verdict"] == "authentic" and d["content_matches"] is True
    assert d["recomputed_content_sha256"] == report["content_sha256"]
    assert d["signature"]["valid"] is True and d["signature"]["issued_record"] is True
    assert "not that its findings are correct" in d["note"]


@pytest.mark.parametrize("edit", [
    lambda r: r["findings"]["Verified fact"][0].update(text="TEST FIXTURE: 100 BTC sent"),
    lambda r: r["wallets"].append({"address": "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"}),
    lambda r: r["final_decision"].update(decision="No further action"),
    lambda r: r["timeline"].pop(0),
])
def test_edited_content_with_original_hash_and_signature_is_altered(client, edit):
    _, report = _exported_report(client)
    tampered = copy.deepcopy(report)
    edit(tampered)
    # The old signature-block-only check would still call this valid: the block itself is untouched.
    assert _public().post("/api/v1/public/report-verify", json=tampered["signature"]).json()["valid"] is True
    d = _public().post(URL, json=tampered).json()
    assert d["verdict"] == "altered" and d["content_matches"] is False and d["signature"] is None
    assert d["recomputed_content_sha256"] != report["content_sha256"]


def test_fields_outside_the_hash_do_not_break_verification(client):
    _, report = _exported_report(client)
    report["sensitive_information_check"] = {"finding_count": 0}  # descriptive, never hashed
    assert _public().post(URL, json=report).json()["verdict"] == "authentic"


def test_rehashed_forgery_fails_the_signature(client):
    _, report = _exported_report(client)
    from app.report_signing import recompute_content_hash
    report["findings"]["Verified fact"][0]["text"] = "TEST FIXTURE: forged"
    report["content_sha256"] = recompute_content_hash(report)
    d = _public().post(URL, json=report).json()
    assert d["content_matches"] is True and d["verdict"] == "altered"  # signature block names the old content
    report["signature"]["content_sha256"] = report["content_sha256"]
    d = _public().post(URL, json=report).json()
    assert d["verdict"] == "signature_invalid" and d["signature"]["valid"] is False


def test_unsigned_report_only_reports_internal_consistency(client, monkeypatch):
    monkeypatch.delenv("AMLPRO_REPORT_SIGNING_KEY", raising=False)
    monkeypatch.setenv("AMLPRO_REPORT_SIGNING_AUTO", "0")
    _, report = _exported_report(client)
    assert report["signature"]["status"] == "unsigned"
    d = _public().post(URL, json=report).json()
    assert d["verdict"] == "unsigned_consistent" and d["content_matches"] is True and d["signature"] is None
    assert "anyone can recompute" in d["note"]
    report["final_decision"]["rationale"] = "changed"
    assert _public().post(URL, json=report).json()["verdict"] == "altered"


def test_foreign_key_signature_is_rejected(client, monkeypatch):
    monkeypatch.setenv("AMLPRO_REPORT_SIGNING_KEY", base64.urlsafe_b64encode(Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())).decode())
    _, report = _exported_report(client)
    monkeypatch.setenv("AMLPRO_REPORT_SIGNING_KEY", base64.urlsafe_b64encode(Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())).decode())
    d = _public().post(URL, json=report).json()
    assert d["verdict"] == "signature_invalid" and "published report keys" in d["note"]


def test_evidence_manifest_verifies_and_detects_edits(client):
    cid, _ = _exported_report(client)
    fid = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": ("a.txt", b"TEST FIXTURE", "text/plain")}).json()["id"]
    m = json.loads(json.dumps(client.post(f"/api/v1/cases/{cid}/evidence/manifest", json={"file_ids": [fid]}).json()))
    d = _public().post(URL, json=m).json()
    assert d["verdict"] == "authentic" and d["document_type"] == "evidence_manifest"
    m["files"][0]["sha256"] = "0" * 64
    assert _public().post(URL, json=m).json()["verdict"] == "altered"


@pytest.mark.parametrize("body,status", [
    (b"not json", 422), (b"[1,2]", 422), (b'{"report_id": "RPT-1"}', 422),
    (b'{"report_id": "RPT-1", "content_sha256": "XYZ"}', 422),
])
def test_bad_input(body, status):
    assert _public().post(URL, content=body).status_code == status


def test_oversized_document_is_refused():
    big = b'{"report_id":"RPT-1","content_sha256":"' + b"a" * 64 + b'","pad":"' + b"x" * (5 * 1024 * 1024) + b'"}'
    assert _public().post(URL, content=big).status_code == 413


def test_generation_and_checker_share_one_hash_rule(client):
    from app.intel.reports import canonical_hash
    from app.report_signing import content_hash_input
    _, report = _exported_report(client)
    body = content_hash_input(report)
    assert not {"report_id", "generated_at", "content_sha256", "signature", "sensitive_information_check"} & set(body)
    assert all(e["event_type"] != "report_generated" for e in body["timeline"])
    assert canonical_hash(body) == report["content_sha256"]
