"""Monitoring alert emails use the shared email provider (Brevo over HTTPS when configured)."""
from fastapi.testclient import TestClient

from app import auth
from app.db import connect
from app.intel import monitoring
from app.main import app


def _watch():
    return {"id": "w-mail", "tenant_id": "default", "owner_user_id": "admin-1", "network": "ethereum", "address": "0x" + "ab" * 20}


def test_alert_email_goes_through_shared_provider(monkeypatch):
    monkeypatch.setenv("AMLPRO_SMTP_FROM", "sender@example.test")
    monkeypatch.setenv("AMLPRO_BREVO_API_KEY", "test-not-real")
    monkeypatch.delenv("AMLPRO_SMTP_HOST", raising=False)
    sent = []
    monkeypatch.setattr(auth, "_send_email", lambda to, subject, body: sent.append((to, subject, body)))
    client = TestClient(app)
    prefs = client.put("/api/v1/monitoring/preferences", json={"email_enabled": True, "min_severity": "low"})
    assert prefs.status_code == 200 and prefs.json()["email_configured_on_server"] is True
    with connect() as db:
        monitoring.ensure_schema(db)
        raised = monitoring._raise_alert(db, _watch(), next(iter(monitoring.ALERT_TYPES)), "Test movement", {}, "0x" + "cd" * 32)
    assert raised
    assert sent and sent[0][0] == "admin@example.test" and "Test movement" in sent[0][1]


def test_alert_email_failure_never_blocks_the_alert(monkeypatch):
    monkeypatch.setenv("AMLPRO_SMTP_FROM", "sender@example.test")
    monkeypatch.setenv("AMLPRO_BREVO_API_KEY", "test-not-real")

    def boom(*a):
        raise RuntimeError("provider down")
    monkeypatch.setattr(auth, "_send_email", boom)
    TestClient(app).put("/api/v1/monitoring/preferences", json={"email_enabled": True, "min_severity": "low"})
    with connect() as db:
        monitoring.ensure_schema(db)
        assert monitoring._raise_alert(db, _watch(), next(iter(monitoring.ALERT_TYPES)), "Another", {}, "0x" + "ef" * 32)
