import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import mfa
from app.main import app
from tests.conftest import login_super_admin, login_with_csrf

PW = "Session-Test-Password-2026!"


def _db():
    return sqlite3.connect(os.environ["AMLPRO_CASES_DB_PATH"])


def _age_sessions(column, minutes):
    past = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    with _db() as db:
        db.execute(f"UPDATE auth_sessions SET {column}=?", (past,))


def test_idle_session_is_revoked(make_user):
    make_user("analyst-1", "analyst@example.test", PW)
    client = TestClient(app)
    login_with_csrf(client, json={"email": "analyst@example.test", "password": PW})
    assert client.get("/api/v1/auth/me").status_code == 200
    _age_sessions("last_seen_at", 31)
    expired = client.get("/api/v1/auth/me")
    assert expired.status_code == 401 and "inactivity" in expired.json()["detail"]
    assert client.get("/api/v1/auth/me").status_code == 401
    with _db() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='auth.session_idle_timeout'").fetchone()[0] == 1


def test_active_session_is_not_idle_revoked(make_user, monkeypatch):
    monkeypatch.setenv("AMLPRO_SESSION_IDLE_MINUTES", "0")
    make_user("analyst-1", "analyst@example.test", PW)
    client = TestClient(app)
    login_with_csrf(client, json={"email": "analyst@example.test", "password": PW})
    _age_sessions("last_seen_at", 600)
    assert client.get("/api/v1/auth/me").status_code == 200


def test_sensitive_admin_action_requires_recent_step_up_with_password(make_user):
    make_user("admin-1", "admin@example.test", PW, role="super_admin")
    client = TestClient(app)
    login_super_admin(client, "admin@example.test", PW)
    new_user = {"email": "new@example.test", "display_name": "New User",
                "password": "Another-Password-2026!", "role": "investigator"}
    # Fresh sign-in (MFA enrollment) counts as recent authentication.
    assert client.post("/api/v1/auth/users", json=new_user).status_code == 201
    _age_sessions("stepped_up_at", 11)
    blocked = client.post("/api/v1/auth/users", json={**new_user, "email": "second@example.test"})
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "step_up_required"
    # The Super Admin always has MFA, so a password alone never satisfies step-up.
    assert client.post("/api/v1/auth/step-up", json={"password": PW}).status_code == 401

    # An Investigator without MFA can still step up with their password.
    investigator = TestClient(app)
    login_with_csrf(investigator, json={"email": "new@example.test", "password": "Another-Password-2026!"})
    assert investigator.post("/api/v1/auth/step-up", json={"password": "wrong-password"}).status_code == 401
    assert investigator.post("/api/v1/auth/step-up", json={"password": "Another-Password-2026!"}).status_code == 200


def test_step_up_requires_mfa_code_when_enrolled(make_user):
    make_user("admin-1", "admin@example.test", PW, role="super_admin")
    client = TestClient(app)
    login_with_csrf(client, json={"email": "admin@example.test", "password": PW})
    secret = client.post("/api/v1/auth/mfa/enroll/start", json={"password": PW}).json()["secret"]
    client.post("/api/v1/auth/mfa/enroll/confirm", json={"code": mfa.totp(secret)})
    _age_sessions("stepped_up_at", 11)
    assert client.post("/api/v1/auth/users/x/sessions/revoke").status_code == 403
    # Password alone is not enough once MFA is enrolled.
    assert client.post("/api/v1/auth/step-up", json={"password": PW}).status_code == 401
    ok = client.post("/api/v1/auth/step-up", json={"code": mfa.totp(secret, time.time() + 30)})
    assert ok.status_code == 200 and ok.json()["method"] == "totp"
    assert client.post("/api/v1/auth/users/x/sessions/revoke").status_code == 404


def test_session_listing_and_revocation(make_user):
    make_user("analyst-1", "analyst@example.test", PW)
    laptop, phone = TestClient(app), TestClient(app)
    login_with_csrf(laptop, json={"email": "analyst@example.test", "password": PW})
    login_with_csrf(phone, json={"email": "analyst@example.test", "password": PW})
    sessions = laptop.get("/api/v1/auth/sessions").json()["items"]
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    other = next(s for s in sessions if not s["current"])
    assert laptop.delete(f"/api/v1/auth/sessions/{other['id']}").status_code == 200
    assert phone.get("/api/v1/auth/me").status_code == 401
    assert laptop.get("/api/v1/auth/me").status_code == 200
    assert laptop.delete("/api/v1/auth/sessions/0000000000000000").status_code == 404

    phone2 = TestClient(app)
    login_with_csrf(phone2, json={"email": "analyst@example.test", "password": PW})
    assert laptop.post("/api/v1/auth/sessions/revoke-others").status_code == 200
    assert phone2.get("/api/v1/auth/me").status_code == 401
    assert laptop.get("/api/v1/auth/me").status_code == 200


def test_admin_can_revoke_another_users_sessions(make_user):
    make_user("admin-1", "admin@example.test", PW, role="super_admin")
    make_user("analyst-1", "analyst@example.test", PW)
    analyst, admin = TestClient(app), TestClient(app)
    login_with_csrf(analyst, json={"email": "analyst@example.test", "password": PW})
    login_super_admin(admin, "admin@example.test", PW)
    assert admin.post("/api/v1/auth/users/analyst-1/sessions/revoke").status_code == 200
    assert analyst.get("/api/v1/auth/me").status_code == 401
