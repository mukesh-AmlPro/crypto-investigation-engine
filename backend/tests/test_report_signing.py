"""S8.10 Ed25519 report signatures, public keys and verification."""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app import report_signing
from app.db import connect
from app.main import app


def _seed(k):
    return base64.urlsafe_b64encode(k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                                    serialization.NoEncryption())).decode()


def _report():
    return {"report_id": "RPT-1", "content_sha256": "a" * 64, "generated_at": "2026-12-18T10:00:00+00:00"}


def test_unsigned_when_no_key_and_auto_off(monkeypatch):
    monkeypatch.delenv("AMLPRO_REPORT_SIGNING_KEY", raising=False)
    monkeypatch.setenv("AMLPRO_REPORT_SIGNING_AUTO", "0")
    with connect() as db:
        r = report_signing.sign_report(db, _report(), "C1")
    assert r["signature"]["status"] == "unsigned"
    assert TestClient(app).get("/api/v1/public/report-keys").json()["keys"] == []


def test_sign_verify_tamper_and_rotation(monkeypatch):
    old, new = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    monkeypatch.setenv("AMLPRO_REPORT_SIGNING_KEY", _seed(old))
    with connect() as db:
        sig = report_signing.sign_report(db, _report(), "C1")["signature"]
    c = TestClient(app)
    ok = c.post("/api/v1/public/report-verify", json=sig).json()
    assert ok["valid"] and ok["key_status"] == "current" and ok["issued_record"]
    bad = c.post("/api/v1/public/report-verify", json={**sig, "content_sha256": "b" * 64}).json()
    assert bad["valid"] is False
    # rotate: old key retired but still verifies
    old_pub = base64.urlsafe_b64encode(old.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    monkeypatch.setenv("AMLPRO_REPORT_SIGNING_KEY", _seed(new))
    monkeypatch.setenv("AMLPRO_REPORT_VERIFY_KEYS_PREVIOUS", old_pub)
    assert c.post("/api/v1/public/report-verify", json=sig).json()["key_status"] == "retired"
    # compromise: old key removed -> no longer verifies
    monkeypatch.delenv("AMLPRO_REPORT_VERIFY_KEYS_PREVIOUS")
    assert c.post("/api/v1/public/report-verify", json=sig).json()["valid"] is False


def test_verify_page_served():
    r = TestClient(app).get("/verify-report")
    assert r.status_code == 200 and "Verify an AMLPro report" in r.text


def test_managed_key_created_once_rotated_and_revoked(monkeypatch):
    monkeypatch.delenv("AMLPRO_REPORT_SIGNING_KEY", raising=False)
    c = TestClient(app)
    assert c.get("/api/v1/public/report-keys").json()["keys"] == []      # nothing until the first report
    with connect() as db:
        sig1 = report_signing.sign_report(db, _report(), "C1")["signature"]
        sig1b = report_signing.sign_report(db, {**_report(), "report_id": "RPT-2"}, "C1")["signature"]
        assert db.execute("SELECT private_encrypted FROM report_signing_keys").fetchone()[0][:5] == b"gAAAA"  # Fernet token
    assert sig1["key_id"] == sig1b["key_id"] and c.post("/api/v1/public/report-verify", json=sig1).json()["valid"]
    r = c.post("/api/v1/admin/report-signing/rotate", json={"reason": "yearly rotation"}).json()
    assert r["previous_key_id"] == sig1["key_id"] and r["current_key_id"] != sig1["key_id"]
    assert c.post("/api/v1/public/report-verify", json=sig1).json()["key_status"] == "retired"
    with connect() as db:
        sig2 = report_signing.sign_report(db, {**_report(), "report_id": "RPT-3"}, "C1")["signature"]
    c.post("/api/v1/admin/report-signing/rotate", json={"reason": "suspected leak", "compromised": True})
    assert c.post("/api/v1/public/report-verify", json=sig2).json()["valid"] is False
    assert c.post("/api/v1/public/report-verify", json=sig1).json()["valid"] is True
