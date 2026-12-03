import sqlite3
import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password, initialize_auth_store
from app.case_management import initialize_case_store
from app.main import app
import app.auth as auth_module


@pytest.fixture()
def setup_auth(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "auth.sqlite3"))
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", raising=False)
    initialize_case_store()
    initialize_auth_store()
    salt, digest = hash_password("Admin-Password-2026!")
    with sqlite3.connect(tmp_path / "auth.sqlite3") as db:
        db.execute(
            "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES ('admin-1','admin@example.test','Administrator',?,?,'admin',1,'2026-01-01','2026-01-01')",
            (salt, digest),
        )
    return tmp_path / "auth.sqlite3"


def test_login_me_and_logout(setup_auth):
    client = TestClient(app)
    bad = client.post("/api/v1/auth/login", json={"email":"admin@example.test","password":"wrong"})
    assert bad.status_code == 401
    login = client.post("/api/v1/auth/login", json={"email":"admin@example.test","password":"Admin-Password-2026!"})
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "admin"
    assert "amlpro_session" in client.cookies
    assert client.get("/api/v1/auth/me").json()["user"]["email"] == "admin@example.test"
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_admin_can_create_users_but_analyst_cannot(setup_auth):
    admin = TestClient(app)
    assert admin.post("/api/v1/auth/login", json={"email":"admin@example.test","password":"Admin-Password-2026!"}).status_code == 200
    created = admin.post("/api/v1/auth/users", json={
        "email":"analyst@example.test","display_name":"Case Analyst",
        "password":"Analyst-Password-2026!","role":"analyst"
    })
    assert created.status_code == 201
    assert created.json()["role"] == "analyst"

    analyst = TestClient(app)
    assert analyst.post("/api/v1/auth/login", json={"email":"analyst@example.test","password":"Analyst-Password-2026!"}).status_code == 200
    assert analyst.get("/api/v1/auth/users").status_code == 403
    case = analyst.post("/api/v1/cases", json={"title":"Analyst opened case"})
    assert case.status_code == 201
    assert analyst.patch("/api/v1/cases/"+case.json()["id"], json={"status":"closed"}).status_code == 403
    assert analyst.post("/api/v1/cases/"+case.json()["id"]+"/notes", json={"author":"Spoof","body":"Analyst note"}).status_code == 201


def test_admin_cannot_disable_last_admin(setup_auth):
    client = TestClient(app)
    client.post("/api/v1/auth/login", json={"email":"admin@example.test","password":"Admin-Password-2026!"})
    result = client.patch("/api/v1/auth/users/admin-1", json={"is_active":False})
    assert result.status_code == 409


def test_bootstrap_admin_requires_strong_password(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "bootstrap.sqlite3"))
    monkeypatch.setenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", "root@example.test")
    monkeypatch.setenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", "short")
    with pytest.raises(RuntimeError, match="at least 12 characters"):
        initialize_auth_store()



def test_password_change_revokes_existing_sessions(setup_auth):
    client = TestClient(app)
    assert client.post("/api/v1/auth/login", json={
        "email": "admin@example.test", "password": "Admin-Password-2026!"
    }).status_code == 200
    changed = client.post("/api/v1/auth/password/change", json={
        "current_password": "Admin-Password-2026!",
        "new_password": "New-Strong-Password-2027!",
    })
    assert changed.status_code == 200
    assert changed.json()["sessions_revoked"] == "all"
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post("/api/v1/auth/login", json={
        "email": "admin@example.test", "password": "New-Strong-Password-2027!"
    }).status_code == 200


def test_password_recovery_is_generic_single_use_and_revokes_sessions(setup_auth, monkeypatch):
    sent = {}
    monkeypatch.setattr(auth_module, "send_password_reset_email",
                        lambda email, token: sent.update(email=email, token=token))
    client = TestClient(app)
    client.post("/api/v1/auth/login", json={
        "email": "admin@example.test", "password": "Admin-Password-2026!"
    })
    known = client.post("/api/v1/auth/password/recovery/request",
                        json={"email": "admin@example.test"})
    unknown = client.post("/api/v1/auth/password/recovery/request",
                          json={"email": "missing@example.test"})
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert sent["email"] == "admin@example.test"
    completed = client.post("/api/v1/auth/password/recovery/complete", json={
        "token": sent["token"], "new_password": "Recovered-Password-2028!"
    })
    assert completed.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
    reused = client.post("/api/v1/auth/password/recovery/complete", json={
        "token": sent["token"], "new_password": "Another-Password-2029!"
    })
    assert reused.status_code == 400
    assert client.post("/api/v1/auth/login", json={
        "email": "admin@example.test", "password": "Recovered-Password-2028!"
    }).status_code == 200


def test_login_attempts_are_throttled_persistently(setup_auth):
    client = TestClient(app)
    for _ in range(5):
        response = client.post("/api/v1/auth/login", json={
            "email": "admin@example.test", "password": "incorrect-password"
        })
        assert response.status_code == 401
    locked = client.post("/api/v1/auth/login", json={
        "email": "admin@example.test", "password": "Admin-Password-2026!"
    })
    assert locked.status_code == 429
    assert locked.json()["detail"] == "Too many login attempts. Try again later."
