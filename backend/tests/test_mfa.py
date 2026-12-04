import time

import pytest
from fastapi.testclient import TestClient

from app import mfa
from app.main import app
from tests.conftest import login_super_admin, login_with_csrf

ADMIN_PW = "Admin-Mfa-Password-2026!"
ANALYST_PW = "Analyst-Mfa-Password-2026!"


def test_totp_matches_rfc6238_reference_vector():
    # RFC 6238 Appendix B, SHA-1 seed "12345678901234567890" -> 8-digit 94287082 at T=59.
    import base64
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert mfa.hotp(secret, 59 // 30, digits=8) == "94287082"
    assert mfa.hotp(secret, 1111111109 // 30, digits=8) == "07081804"


def test_totp_step_cannot_be_replayed():
    secret = mfa.new_secret()
    code = mfa.totp(secret)
    step = mfa.match_totp_step(secret, code, 0)
    assert step is not None
    assert mfa.match_totp_step(secret, code, step) is None
    assert mfa.match_totp_step(secret, "abcdef", 0) is None


def _enroll(client, password):
    started = client.post("/api/v1/auth/mfa/enroll/start", json={"password": password})
    assert started.status_code == 200, started.text
    secret = started.json()["secret"]
    assert started.json()["otpauth_uri"].startswith("otpauth://totp/")
    confirmed = client.post("/api/v1/auth/mfa/enroll/confirm", json={"code": mfa.totp(secret)})
    assert confirmed.status_code == 200, confirmed.text
    codes = confirmed.json()["recovery_codes"]
    assert len(codes) == 10
    return secret, codes


def test_admin_mfa_is_mandatory_and_enrollment_does_not_lock_out(make_user, monkeypatch):
    # No AMLPRO_MFA_REQUIRED_ROLES setting: the Super Admin needs MFA regardless.
    make_user("admin-1", "admin@example.test", ADMIN_PW, role="super_admin")
    client = TestClient(app)
    login = login_with_csrf(client, json={"email": "admin@example.test", "password": ADMIN_PW})
    assert login.status_code == 200
    assert login.json()["mfa_enrollment_required"] is True
    # The restricted session can see itself but nothing else.
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200 and me.json()["mfa_enrollment_required"] is True
    assert client.get("/api/v1/cases").status_code == 403
    assert client.get("/api/v1/auth/users").status_code == 403
    assert client.get("/api/v1/networks/catalog").status_code == 403

    secret, codes = _enroll(client, ADMIN_PW)
    # Same session is upgraded after successful enrollment.
    assert client.get("/api/v1/cases").status_code == 200
    assert client.get("/api/v1/auth/me").json()["user"]["mfa_enabled"] is True
    # Mandatory MFA cannot be disabled by the administrator.
    disabled = client.post("/api/v1/auth/mfa/disable", json={"password": ADMIN_PW, "code": codes[0]})
    assert disabled.status_code == 403


def test_login_requires_second_factor_after_enrollment(make_user):
    make_user("analyst-1", "analyst@example.test", ANALYST_PW)
    client = TestClient(app)
    login_with_csrf(client, json={"email": "analyst@example.test", "password": ANALYST_PW})
    secret, codes = _enroll(client, ANALYST_PW)
    client.post("/api/v1/auth/logout")

    fresh = TestClient(app)
    step1 = fresh.post("/api/v1/auth/login", json={"email": "analyst@example.test", "password": ANALYST_PW})
    assert step1.status_code == 200
    body = step1.json()
    assert body["mfa_required"] is True and "amlpro_session" not in fresh.cookies
    assert fresh.get("/api/v1/auth/me").status_code == 401

    wrong = fresh.post("/api/v1/auth/mfa/verify", json={"mfa_token": body["mfa_token"], "code": "000000"})
    assert wrong.status_code == 401
    # The step used during enrollment cannot be replayed; use the next window.
    future_code = mfa.totp(secret, time.time() + 30)
    ok = fresh.post("/api/v1/auth/mfa/verify", json={"mfa_token": body["mfa_token"], "code": future_code})
    assert ok.status_code == 200, ok.text
    assert ok.json()["recovery_codes_remaining"] == 10
    assert fresh.get("/api/v1/auth/me").status_code == 200
    # The challenge token is single-use.
    again = fresh.post("/api/v1/auth/mfa/verify", json={"mfa_token": body["mfa_token"], "code": future_code})
    assert again.status_code == 401


def test_recovery_code_is_single_use(make_user):
    make_user("analyst-2", "analyst2@example.test", ANALYST_PW)
    client = TestClient(app)
    login_with_csrf(client, json={"email": "analyst2@example.test", "password": ANALYST_PW})
    _, codes = _enroll(client, ANALYST_PW)

    for expected in (200, 401):
        other = TestClient(app)
        token = other.post("/api/v1/auth/login", json={"email": "analyst2@example.test",
                                                         "password": ANALYST_PW}).json()["mfa_token"]
        result = other.post("/api/v1/auth/mfa/verify", json={"mfa_token": token, "code": codes[0]})
        assert result.status_code == expected


def test_mfa_secret_is_encrypted_at_rest(make_user):
    import os
    import sqlite3
    make_user("analyst-3", "analyst3@example.test", ANALYST_PW)
    client = TestClient(app)
    login_with_csrf(client, json={"email": "analyst3@example.test", "password": ANALYST_PW})
    secret, codes = _enroll(client, ANALYST_PW)
    with sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"]) as db:
        stored = db.execute("SELECT secret_encrypted FROM user_mfa WHERE user_id='analyst-3'").fetchone()[0]
        hashes = [r[0] for r in db.execute("SELECT code_hash FROM mfa_recovery_codes WHERE user_id='analyst-3'")]
    assert secret not in stored
    assert all(code not in hashes for code in codes)


def test_mfa_brute_force_is_throttled(make_user):
    make_user("analyst-4", "analyst4@example.test", ANALYST_PW)
    client = TestClient(app)
    login_with_csrf(client, json={"email": "analyst4@example.test", "password": ANALYST_PW})
    _enroll(client, ANALYST_PW)
    attacker = TestClient(app)
    token = attacker.post("/api/v1/auth/login", json={"email": "analyst4@example.test",
                                                        "password": ANALYST_PW}).json()["mfa_token"]
    statuses = [attacker.post("/api/v1/auth/mfa/verify", json={"mfa_token": token, "code": "123456"}).status_code
                for _ in range(6)]
    assert statuses[:5] == [401] * 5
    assert statuses[5] in (401, 429)
    assert attacker.post("/api/v1/auth/login", json={"email": "analyst4@example.test",
                                                       "password": ANALYST_PW}).status_code == 429


def test_admin_can_reset_another_users_mfa(make_user):
    make_user("admin-1", "admin@example.test", ADMIN_PW, role="super_admin")
    make_user("analyst-5", "analyst5@example.test", ANALYST_PW)
    analyst = TestClient(app)
    login_with_csrf(analyst, json={"email": "analyst5@example.test", "password": ANALYST_PW})
    _enroll(analyst, ANALYST_PW)

    admin = TestClient(app)
    login_super_admin(admin, "admin@example.test", ADMIN_PW)
    users = admin.get("/api/v1/auth/users").json()["items"]
    assert next(u for u in users if u["id"] == "analyst-5")["mfa_enabled"] is True
    assert admin.post("/api/v1/auth/users/admin-1/mfa/reset").status_code == 409
    reset = admin.post("/api/v1/auth/users/analyst-5/mfa/reset")
    assert reset.status_code == 200
    assert analyst.get("/api/v1/auth/me").status_code == 401  # sessions revoked
    relogin = TestClient(app).post("/api/v1/auth/login", json={"email": "analyst5@example.test", "password": ANALYST_PW})
    assert relogin.status_code == 200 and "mfa_required" not in relogin.json()


def test_super_admin_mfa_is_mandatory_even_in_development(monkeypatch):
    monkeypatch.delenv("AMLPRO_MFA_REQUIRED_ROLES", raising=False)
    assert "super_admin" in mfa.required_roles()
    assert "investigator" not in mfa.required_roles()
    monkeypatch.setenv("AMLPRO_MFA_REQUIRED_ROLES", "admin,analyst")  # legacy names still understood
    assert mfa.required_roles() == {"super_admin", "investigator"}


def test_offline_recovery_resets_super_admin_mfa_and_sessions(make_user):
    from app.recover_super_admin import recover
    make_user("admin-1", "admin@example.test", ADMIN_PW, role="super_admin")
    admin = TestClient(app)
    login_super_admin(admin, "admin@example.test", ADMIN_PW)
    assert admin.get("/api/v1/auth/me").json()["user"]["mfa_enabled"] is True
    recover("Recovered-Admin-Password-2026!")
    assert admin.get("/api/v1/auth/me").status_code == 401  # every session signed out
    again = TestClient(app)
    login = login_with_csrf(again, json={"email": "admin@example.test", "password": "Recovered-Admin-Password-2026!"})
    assert login.status_code == 200 and login.json()["mfa_enrollment_required"] is True
    events = [e["action"] for e in admin_events(again)]
    assert "user.super_admin_recovered_offline" in events


def admin_events(client):
    from tests.conftest import enroll_mfa
    enroll_mfa(client, "Recovered-Admin-Password-2026!")
    return client.get("/api/v1/audit/events?limit=200").json()["items"]
