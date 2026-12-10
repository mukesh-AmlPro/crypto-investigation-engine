"""Email over an HTTPS API (Brevo) for hosts that block SMTP ports (TEST DATA; no network)."""
import logging

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.main import app

KEY = "test-brevo-key-not-real"


class FakeResponse:
    def __init__(self, status, payload=None):
        self.status_code, self._payload = status, payload or {}

    def json(self):
        return self._payload


@pytest.fixture()
def brevo(monkeypatch):
    for name in ("AMLPRO_SMTP_HOST", "AMLPRO_SMTP_USERNAME", "AMLPRO_SMTP_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AMLPRO_SMTP_FROM", "sender@example.test")
    monkeypatch.setenv("AMLPRO_BREVO_API_KEY", KEY)
    monkeypatch.setenv("AMLPRO_PASSWORD_RESET_URL", "https://amlpro.example.test/dashboard/")
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return calls_reply[0]

    calls_reply = [FakeResponse(201, {"messageId": "x"})]
    import httpx
    monkeypatch.setattr(httpx, "post", fake_post)
    return calls, calls_reply


def test_brevo_is_used_and_options_turn_on(brevo):
    calls, _ = brevo
    assert auth.email_provider() == "brevo"
    opts = TestClient(app).get("/api/v1/auth/options").json()
    assert opts["email_code"] is True and opts["password_reset_email"] is True
    auth.send_login_code_email("analyst@example.test", "123456")
    url, kw = calls[0]
    assert url == "https://api.brevo.com/v3/smtp/email"
    assert kw["headers"]["api-key"] == KEY
    assert kw["json"]["to"] == [{"email": "analyst@example.test"}]
    assert kw["json"]["sender"]["email"] == "sender@example.test"
    assert "123456" in kw["json"]["textContent"]


def test_smtp_is_not_touched_when_brevo_is_set(brevo, monkeypatch):
    monkeypatch.setenv("AMLPRO_SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(auth.smtplib, "SMTP", lambda *a, **k: (_ for _ in ()).throw(AssertionError("SMTP used")))
    auth.send_password_reset_email("analyst@example.test", "tok")
    assert "?token=tok" in brevo[0][0][1]["json"]["textContent"]


def test_provider_error_is_logged_without_the_key_or_recipient(brevo, caplog):
    _, reply = brevo
    reply[0] = FakeResponse(400, {"code": "invalid_parameter", "message": "sender is not valid"})
    with caplog.at_level(logging.WARNING, logger="amlpro.auth"), pytest.raises(RuntimeError):
        auth.send_login_code_email("victim@example.test", "654321")
    text = caplog.text
    assert "HTTP 400" in text and "sender is not valid" in text
    assert KEY not in text and "victim@example.test" not in text and "654321" not in text


def test_no_provider_without_sender(monkeypatch):
    monkeypatch.delenv("AMLPRO_SMTP_FROM", raising=False)
    monkeypatch.setenv("AMLPRO_BREVO_API_KEY", KEY)
    assert auth.email_provider() is None and auth.smtp_configured() is False


def test_smtp_still_selected_without_brevo(monkeypatch):
    monkeypatch.delenv("AMLPRO_BREVO_API_KEY", raising=False)
    monkeypatch.setenv("AMLPRO_SMTP_FROM", "sender@example.test")
    monkeypatch.setenv("AMLPRO_SMTP_HOST", "smtp.example.test")
    assert auth.email_provider() == "smtp"
