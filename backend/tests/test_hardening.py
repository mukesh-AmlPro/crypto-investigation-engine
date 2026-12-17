import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import hardening
from app.crypto_utils import generate_fernet_key
from app.main import app, startup_stores
from tests.conftest import login_super_admin, login_with_csrf

PW = "Hardening-Password-2026!"


@pytest.fixture()
def admin(make_user):
    # CSRF behaviour is role-independent; an Investigator avoids the Super Admin's mandatory MFA step.
    make_user("admin-1", "admin@example.test", PW, role="investigator")


def test_security_headers_and_request_id():
    client = TestClient(app)
    response = client.get("/health", headers={"X-Request-ID": "trace-12345678"})
    assert response.headers["x-request-id"] == "trace-12345678"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert "script-src 'self'" in response.headers["content-security-policy"]
    api = client.get("/api/v1/status", headers={"X-Request-ID": "bad id with spaces"})
    assert api.headers["cache-control"] == "no-store"
    assert api.headers["x-request-id"] != "bad id with spaces"


def test_csrf_required_for_cookie_sessions(admin):
    client = TestClient(app)
    login = client.post("/api/v1/auth/login", json={"email": "admin@example.test", "password": PW})
    assert login.status_code == 200 and login.json()["csrf_token"] == client.cookies["amlpro_csrf"]
    blocked = client.post("/api/v1/cases", json={"title": "No CSRF header"})
    assert blocked.status_code == 403 and "CSRF" in blocked.json()["detail"]
    forged = client.post("/api/v1/cases", json={"title": "Wrong CSRF"}, headers={"X-CSRF-Token": "forged"})
    assert forged.status_code == 403
    allowed = client.post("/api/v1/cases", json={"title": "With CSRF"},
                          headers={"X-CSRF-Token": client.cookies["amlpro_csrf"]})
    assert allowed.status_code == 201
    # Safe methods do not need the header.
    assert client.get("/api/v1/cases").status_code == 200


def test_bearer_clients_are_not_subject_to_csrf(admin):
    client = TestClient(app)
    login = client.post("/api/v1/auth/login", json={"email": "admin@example.test", "password": PW})
    token = client.cookies["amlpro_session"]
    api_client = TestClient(app)
    created = api_client.post("/api/v1/cases", json={"title": "Bearer client"},
                              headers={"Authorization": f"Bearer {token}"})
    assert created.status_code == 201


def test_production_config_requires_keys_and_storage(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    errors = hardening.validate_runtime_config()["errors"]
    assert any("AMLPRO_ENCRYPTION_KEY" in e for e in errors)
    assert any("AMLPRO_AUDIT_SIGNING_KEY" in e for e in errors)
    assert any("AMLPRO_EVIDENCE_DIR" in e for e in errors)
    with pytest.raises(RuntimeError, match="Unsafe AMLPro configuration"):
        startup_stores()


def test_production_config_accepts_complete_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("AMLPRO_EVIDENCE_DIR", str(tmp_path / "vault"))
    monkeypatch.setenv("AMLPRO_ENCRYPTION_KEY", generate_fernet_key())
    monkeypatch.setenv("AMLPRO_AUDIT_SIGNING_KEY", "s" * 48)
    monkeypatch.setenv("AMLPRO_AUDIT_CHECKPOINT_DIR", str(tmp_path / "checkpoints"))
    monkeypatch.setenv("AMLPRO_ALLOWED_HOSTS", "amlpro.example.com")
    assert hardening.validate_runtime_config()["errors"] == []
    startup_stores()
    ok, body = hardening.readiness()
    assert ok, body
    assert hardening.api_docs_enabled() is False
    assert hardening.api_rate_limit() == 600


def test_invalid_keys_rejected(monkeypatch):
    monkeypatch.setenv("AMLPRO_ENCRYPTION_KEY", "not-a-key")
    monkeypatch.setenv("AMLPRO_AUDIT_SIGNING_KEY", "short")
    errors = hardening.validate_runtime_config()["errors"]
    assert len(errors) == 2


def test_readiness_endpoint():
    response = TestClient(app).get("/ready")
    assert response.status_code == 200
    assert response.json()["checks"]["database"] == "ok"


def test_rate_limit_middleware():
    mini = FastAPI()
    mini.add_middleware(hardening.RateLimitMiddleware, limit_per_minute=3)

    @mini.get("/api/ping")
    def ping():
        return {"ok": True}

    client = TestClient(mini)
    assert [client.get("/api/ping").status_code for _ in range(4)] == [200, 200, 200, 429]


def test_deactivation_revokes_sessions(make_user):
    make_user("admin-1", "admin@example.test", PW, role="super_admin")
    make_user("analyst-1", "analyst@example.test", PW, role="investigator")
    analyst = TestClient(app)
    login_with_csrf(analyst, json={"email": "analyst@example.test", "password": PW})
    admin = TestClient(app)
    login_super_admin(admin, "admin@example.test", PW)
    assert admin.patch("/api/v1/auth/users/analyst-1", json={"is_active": False}).status_code == 200
    assert analyst.get("/api/v1/auth/me").status_code == 401


@pytest.mark.parametrize("workers,shared,warned", [("", "", False), ("1", "", False), ("4", "0", True),
                                                     ("4", "", False), ("auto", "", False)])
def test_production_warns_when_workers_split_the_in_memory_api_rate_limit(monkeypatch, workers, shared, warned):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("WEB_CONCURRENCY", workers)
    monkeypatch.setenv("AMLPRO_RATE_LIMIT_SHARED", shared)
    warnings = hardening.validate_runtime_config()["warnings"]
    matching = [w for w in warnings if "WEB_CONCURRENCY" in w]
    assert bool(matching) is warned
    if warned:
        assert "up to 4 times" in matching[0] and "database and is shared" in matching[0]
