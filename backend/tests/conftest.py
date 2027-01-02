"""Shared test authentication for endpoint behavior tests.

Dedicated authentication/security-perimeter tests exercise the real session
implementation. Other API tests focus on endpoint validation and provider logic
and receive an explicit test-only authenticated analyst dependency override.
"""
import pytest

from app.auth import get_current_user, require_recent_authentication
from app.main import app


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    """Keep every test's database, keys and evidence files in a temporary directory."""
    from app.chains import base as chain_base
    monkeypatch.setattr(chain_base, "PACING", False)
    monkeypatch.setattr(chain_base, "RETRY_DELAY_SCALE", 0.0)
    chain_base._BREAKER.clear()
    chain_base._RESTING.clear()
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "isolated.sqlite3"))
    monkeypatch.setenv("AMLPRO_ADDRESS_INDEX_DIR", str(tmp_path / "address-index"))   # not the real file that a local run of the site left behind
    monkeypatch.setenv("ENVIRONMENT", "development")
    from app.intel import wallet_check

    async def no_prices(_keys):   # a screening in a test must not ask the market; tests of the percentages set their own
        return {}
    monkeypatch.setattr(wallet_check, "quotes", no_prices)
    from app.intel import transaction_check

    async def no_past_prices(_keys, _when):
        return {}
    monkeypatch.setattr(transaction_check, "historical", no_past_prices)
    monkeypatch.setenv("AMLPRO_STABLECOIN_READINGS", "off")  # monitoring cycles in tests must not read real chains
    # Older export tests run as Free users; the plan gate itself is tested in test_download_plan_gate.py.
    monkeypatch.setenv("AMLPRO_TEST_ALLOW_FREE_DOWNLOADS", "1")
    for name in ("AMLPRO_EVIDENCE_DIR", "AMLPRO_AUDIT_CHECKPOINT_DIR", "AMLPRO_ENCRYPTION_KEY",
                 "AMLPRO_AUDIT_SIGNING_KEY", "AMLPRO_MFA_REQUIRED_ROLES", "AMLPRO_API_RATE_LIMIT_PER_MINUTE",
                 "AMLPRO_EVIDENCE_SCANNER", "AMLPRO_EVIDENCE_SCAN_REQUIRED", "AMLPRO_ENCRYPTION_KEYS_PREVIOUS",
                 "AMLPRO_SESSION_IDLE_MINUTES", "AMLPRO_STEP_UP_MINUTES"):
        monkeypatch.delenv(name, raising=False)
    yield


def login_with_csrf(client, json):
    """Log in through the real API and echo the CSRF cookie like the dashboard does."""
    response = client.post("/api/v1/auth/login", json=json)
    token = client.cookies.get("amlpro_csrf")
    if token:
        client.headers["X-CSRF-Token"] = token
    return response


@pytest.fixture(autouse=True)
def authenticated_api_test_context(request, isolated_storage):
    filename = str(request.node.fspath)
    if filename.endswith(("test_auth.py", "test_security_perimeter.py", "test_mfa.py", "test_hardening.py", "test_sessions_stepup.py", "test_role_migration.py", "test_control_centre.py")) or request.node.name in {"test_case_endpoints_require_authenticated_session", "test_registry_api_rejects_anonymous_access"}:
        yield
        return

    # Metered investigation endpoints persist reservations with a foreign key
    # to users. The test-only dependency override must therefore have a matching
    # persisted principal, just like a real authenticated session.
    from app.auth import initialize_auth_store
    from app.db import connect
    initialize_auth_store()
    with connect() as db:
        db.execute(
            "INSERT OR IGNORE INTO users "
            "(id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) "
            "VALUES (?,?,?,?,?,?,1,?,?,?)",
            ("admin-1", "admin@example.test", "Test Admin", "test-only-salt", "test-only-hash",
             "super_admin", "2026-01-01", "2026-01-01", "default"),
        )

    app.dependency_overrides[get_current_user] = lambda: {
        "id": "admin-1",
        "email": "admin@example.test",
        "display_name": "Test Admin",
        "role": "super_admin",
        "tenant_id": "default",
        "is_active": True,
        "created_at": "2026-01-01T00:00:00+00:00",
    }
    app.dependency_overrides[require_recent_authentication] = lambda: True
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(require_recent_authentication, None)


@pytest.fixture()
def make_user():
    """Insert a user directly into the isolated database."""
    import sqlite3
    import os
    from app.auth import hash_password, initialize_auth_store
    from app.case_management import initialize_case_store

    initialize_auth_store()
    initialize_case_store()

    def _make(user_id, email, password, role="investigator", tenant_id="default"):
        salt, digest = hash_password(password)
        with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
            db.execute(
                "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) "
                "VALUES (?,?,?,?,?,?,1,'2026-01-01','2026-01-01',?)",
                (user_id, email, email.split("@")[0].title(), salt, digest, role, tenant_id),
            )
        return {"id": user_id, "email": email, "role": role, "tenant_id": tenant_id}
    return _make


def enroll_mfa(client, password):
    """Enrol TOTP MFA for the signed-in user through the real API; returns (secret, recovery_codes)."""
    from app import mfa
    started = client.post("/api/v1/auth/mfa/enroll/start", json={"password": password})
    assert started.status_code == 200, started.text
    secret = started.json()["secret"]
    confirmed = client.post("/api/v1/auth/mfa/enroll/confirm", json={"code": mfa.totp(secret)})
    assert confirmed.status_code == 200, confirmed.text
    return secret, confirmed.json()["recovery_codes"]


def login_super_admin(client, email, password):
    """Sign in as the Super Admin. MFA is mandatory for this role, so a first
    sign-in enrols MFA (which upgrades the session to full access)."""
    response = login_with_csrf(client, json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    if response.json().get("mfa_enrollment_required"):
        enroll_mfa(client, password)
    return response
