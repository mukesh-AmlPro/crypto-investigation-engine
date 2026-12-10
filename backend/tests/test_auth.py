from tests.conftest import login_super_admin, login_with_csrf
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
            "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES ('admin-1','admin@example.test','Administrator',?,?,'super_admin',1,'2026-01-01','2026-01-01')",
            (salt, digest),
        )
    return tmp_path / "auth.sqlite3"


def test_login_me_and_logout(setup_auth):
    client = TestClient(app)
    bad = login_with_csrf(client, json={"email":"admin@example.test","password":"wrong"})
    assert bad.status_code == 401
    login = login_with_csrf(client, json={"email":"admin@example.test","password":"Admin-Password-2026!"})
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "super_admin"
    assert login.json()["user"]["role_label"] == "Super Admin"
    # MFA is mandatory for the Super Admin: first sign-in is enrollment-only.
    assert login.json()["mfa_enrollment_required"] is True
    assert "amlpro_session" in client.cookies
    assert client.get("/api/v1/auth/me").json()["user"]["email"] == "admin@example.test"
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_admin_can_create_users_but_analyst_cannot(setup_auth):
    admin = TestClient(app)
    login_super_admin(admin, "admin@example.test", "Admin-Password-2026!")
    created = admin.post("/api/v1/auth/users", json={
        "email":"analyst@example.test","display_name":"Case Analyst",
        "password":"Analyst-Password-2026!"
    })
    assert created.status_code == 201
    assert created.json()["role"] == "investigator"

    analyst = TestClient(app)
    assert login_with_csrf(analyst, json={"email":"analyst@example.test","password":"Analyst-Password-2026!"}).status_code == 200
    assert analyst.get("/api/v1/auth/users").status_code == 403
    case = analyst.post("/api/v1/cases", json={"title":"Analyst opened case"})
    assert case.status_code == 201
    # Investigators manage their own cases, including closing them ...
    assert analyst.patch("/api/v1/cases/"+case.json()["id"], json={"status":"closed"}).status_code == 200
    # ... but cannot hand them to someone else.
    assert analyst.patch("/api/v1/cases/"+case.json()["id"], json={"status":"open","assigned_to":"admin@example.test"}).status_code == 403
    assert analyst.post("/api/v1/cases/"+case.json()["id"]+"/notes", json={"author":"Spoof","body":"Analyst note"}).status_code == 201


def test_admin_cannot_disable_last_admin(setup_auth):
    client = TestClient(app)
    login_super_admin(client, "admin@example.test", "Admin-Password-2026!")
    result = client.patch("/api/v1/auth/users/admin-1", json={"is_active":False})
    assert result.status_code == 409


def test_only_investigators_can_be_created_and_roles_cannot_change(setup_auth):
    client = TestClient(app)
    login_super_admin(client, "admin@example.test", "Admin-Password-2026!")
    for role in ("super_admin", "admin", "senior_analyst", "analyst"):
        response = client.post("/api/v1/auth/users", json={
            "email": f"{role}@example.test", "display_name": "Someone",
            "password": "Some-Strong-Password-2026!", "role": role})
        assert response.status_code == 422, role
    created = client.post("/api/v1/auth/users", json={
        "email": "inv@example.test", "display_name": "Investigator One",
        "password": "Investigator-Password-2026!", "role": "investigator"}).json()
    # No promotion: the role field is not accepted on update at all.
    promote = client.patch(f"/api/v1/auth/users/{created['id']}", json={"role": "super_admin"})
    assert promote.status_code == 422
    # The investigator cannot promote themself either.
    inv = TestClient(app)
    login_with_csrf(inv, json={"email": "inv@example.test", "password": "Investigator-Password-2026!"})
    assert inv.patch(f"/api/v1/auth/users/{created['id']}", json={"role": "super_admin"}).status_code in (403, 422)
    assert inv.patch(f"/api/v1/auth/users/{created['id']}", json={"display_name": "Boss"}).status_code == 403


def test_database_allows_exactly_one_super_admin(setup_auth):
    salt, digest = hash_password("Second-Admin-Password-2026!")
    with sqlite3.connect(setup_auth) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                       "VALUES ('admin-2','admin2@example.test','Second',?,?,'super_admin',1,'2026-01-01','2026-01-01')", (salt, digest))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                       "VALUES ('x-1','x@example.test','X',?,?,'admin',1,'2026-01-01','2026-01-01')", (salt, digest))
        db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                   "VALUES ('inv-1','inv1@example.test','Inv',?,?,'investigator',1,'2026-01-01','2026-01-01')", (salt, digest))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE users SET role='super_admin' WHERE id='inv-1'")


def test_bootstrap_never_creates_a_second_super_admin(setup_auth, monkeypatch):
    monkeypatch.setenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", "other-root@example.test")
    monkeypatch.setenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", "Other-Root-Password-2026!")
    initialize_auth_store()
    with sqlite3.connect(setup_auth) as db:
        assert db.execute("SELECT COUNT(*) FROM users WHERE role='super_admin'").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM users WHERE email='other-root@example.test'").fetchone()[0] == 0


def test_bootstrap_admin_requires_strong_password(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "bootstrap.sqlite3"))
    monkeypatch.setenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", "root@example.test")
    monkeypatch.setenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", "short")
    with pytest.raises(RuntimeError, match="at least 12 characters"):
        initialize_auth_store()



def test_password_change_revokes_existing_sessions(setup_auth):
    client = TestClient(app)
    login_super_admin(client, "admin@example.test", "Admin-Password-2026!")
    changed = client.post("/api/v1/auth/password/change", json={
        "current_password": "Admin-Password-2026!",
        "new_password": "New-Strong-Password-2027!",
    })
    assert changed.status_code == 200
    assert changed.json()["sessions_revoked"] == "all"
    assert client.get("/api/v1/auth/me").status_code == 401
    assert login_with_csrf(client, json={
        "email": "admin@example.test", "password": "New-Strong-Password-2027!"
    }).status_code == 200


def test_password_recovery_is_generic_single_use_and_revokes_sessions(setup_auth, monkeypatch):
    sent = {}
    monkeypatch.setattr(auth_module, "email_delivery_configured", lambda: True)
    monkeypatch.setattr(auth_module, "send_password_reset_email",
                        lambda email, token: sent.update(email=email, token=token))
    client = TestClient(app)
    login = login_with_csrf(client, json={
        "email": "admin@example.test", "password": "Admin-Password-2026!"
    })
    assert login.json()["user"]["email_verified_at"] is None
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
    login = login_with_csrf(client, json={
        "email": "admin@example.test", "password": "Recovered-Password-2028!"
    })
    assert login.status_code == 200
    assert login.json()["user"]["email_verified_at"]


def test_login_attempts_are_throttled_persistently(setup_auth):
    client = TestClient(app)
    for _ in range(5):
        response = login_with_csrf(client, json={
            "email": "admin@example.test", "password": "incorrect-password"
        })
        assert response.status_code == 401
    locked = login_with_csrf(client, json={
        "email": "admin@example.test", "password": "Admin-Password-2026!"
    })
    assert locked.status_code == 429
    assert locked.json()["detail"] in ("Too many sign-in attempts. Try again in 15 minutes.",
                                       "Too many sign-in attempts. Try again in 14 minutes.")


def test_recovery_says_plainly_when_email_is_not_configured(setup_auth, monkeypatch):
    for name in ("AMLPRO_SMTP_HOST", "AMLPRO_SMTP_FROM", "AMLPRO_PASSWORD_RESET_URL"):
        monkeypatch.delenv(name, raising=False)
    client = TestClient(app)
    known = client.post("/api/v1/auth/password/recovery/request", json={"email": "admin@example.test"})
    unknown = client.post("/api/v1/auth/password/recovery/request", json={"email": "missing@example.test"})
    assert known.json() == unknown.json()  # still no account disclosure
    assert known.json()["status"] == "unavailable" and "Super Admin" in known.json()["message"]


def test_password_recovery_is_rate_limited_without_account_disclosure(setup_auth, monkeypatch):
    sent = []
    monkeypatch.setattr(auth_module, "email_delivery_configured", lambda: True)
    monkeypatch.setattr(auth_module, "send_password_reset_email",
                        lambda email, token: sent.append((email, token)))
    client = TestClient(app)
    responses = [
        client.post("/api/v1/auth/password/recovery/request", json={"email": "admin@example.test"})
        for _ in range(4)
    ]
    assert all(response.status_code == 200 for response in responses)
    assert all(response.json() == responses[0].json() for response in responses)
    assert len(sent) == 3
    with sqlite3.connect(setup_auth) as db:
        assert db.execute("SELECT COUNT(*) FROM password_reset_tokens").fetchone()[0] == 3
        assert db.execute("SELECT COUNT(*) FROM password_recovery_limits WHERE blocked_until IS NOT NULL").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='auth.password_recovery_throttled'").fetchone()[0] == 1


def _code_capture(monkeypatch):
    sent = {}
    monkeypatch.setattr(auth_module, "smtp_configured", lambda: True)
    monkeypatch.setattr(auth_module, "send_login_code_email", lambda email, code: sent.update(email=email, code=code))
    return sent


def test_email_code_sign_in_works_once_and_reveals_nothing(setup_auth, monkeypatch):
    sent = _code_capture(monkeypatch)
    client = TestClient(app)
    assert client.get("/api/v1/auth/options").json()["email_code"] is True
    known = client.post("/api/v1/auth/login/code/request", json={"email": "admin@example.test"})
    unknown = client.post("/api/v1/auth/login/code/request", json={"email": "missing@example.test"})
    assert known.json() == unknown.json() and known.json()["status"] == "accepted"
    assert sent["email"] == "admin@example.test" and len(sent["code"]) == 6
    ok = client.post("/api/v1/auth/login/code/verify", json={"email": "admin@example.test", "code": sent["code"]})
    assert ok.status_code == 200
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    verified_at = ok.json()["user"]["email_verified_at"]
    assert verified_at and me.json()["user"]["email_verified_at"] == verified_at
    reused = TestClient(app).post("/api/v1/auth/login/code/verify", json={"email": "admin@example.test", "code": sent["code"]})
    assert reused.status_code == 401


def test_email_code_wrong_guesses_count_towards_lockout_and_burn_the_code(setup_auth, monkeypatch):
    sent = _code_capture(monkeypatch)
    client = TestClient(app)
    client.post("/api/v1/auth/login/code/request", json={"email": "admin@example.test"})
    wrong = "000000" if sent["code"] != "000000" else "111111"
    for _ in range(5):
        assert client.post("/api/v1/auth/login/code/verify",
                           json={"email": "admin@example.test", "code": wrong}).status_code == 401
    locked = client.post("/api/v1/auth/login/code/verify", json={"email": "admin@example.test", "code": sent["code"]})
    assert locked.status_code == 429


def test_email_code_unavailable_without_smtp(setup_auth, monkeypatch):
    for name in ("AMLPRO_SMTP_HOST", "AMLPRO_SMTP_FROM"):
        monkeypatch.delenv(name, raising=False)
    client = TestClient(app)
    assert client.get("/api/v1/auth/options").json() == {"password": True, "email_code": False, "password_reset_email": False, "signup": False}
    r = client.post("/api/v1/auth/login/code/request", json={"email": "admin@example.test"})
    assert r.json()["status"] == "unavailable"


def test_email_code_still_requires_mfa_when_enrolled(setup_auth, monkeypatch):
    sent = _code_capture(monkeypatch)
    monkeypatch.setattr(auth_module.mfa, "is_enabled", lambda db, user_id: True)
    client = TestClient(app)
    client.post("/api/v1/auth/login/code/request", json={"email": "admin@example.test"})
    r = client.post("/api/v1/auth/login/code/verify", json={"email": "admin@example.test", "code": sent["code"]})
    assert r.status_code == 200 and r.json()["mfa_required"] is True
    assert client.get("/api/v1/auth/me").status_code == 401


def test_expired_or_invalid_mailbox_proof_does_not_verify_account(setup_auth, monkeypatch):
    sent = _code_capture(monkeypatch)
    monkeypatch.setattr(auth_module, "email_delivery_configured", lambda: True)
    monkeypatch.setattr(auth_module, "send_password_reset_email",
                        lambda email, token: sent.update(token=token))
    client = TestClient(app)
    account = {"email": "admin@example.test"}
    assert client.post("/api/v1/auth/login/code/request", json=account).status_code == 200
    assert client.post("/api/v1/auth/password/recovery/request", json=account).status_code == 200

    wrong_code = "000000" if sent["code"] != "000000" else "111111"
    verify = "/api/v1/auth/login/code/verify"
    recover = "/api/v1/auth/password/recovery/complete"
    password = {"new_password": "Recovered-Password-2028!"}
    bad_code = client.post(verify, json={**account, "code": wrong_code})
    bad_token = client.post(recover, json={**password, "token": "invalid-fixture-token" * 3})
    assert bad_code.status_code == 401
    assert bad_token.status_code == 400

    with sqlite3.connect(setup_auth) as db:
        db.execute("UPDATE login_codes SET expires_at='2000-01-01T00:00:00+00:00'")
        db.execute("UPDATE password_reset_tokens SET expires_at='2000-01-01T00:00:00+00:00'")
    expired_code = client.post(verify, json={**account, "code": sent["code"]})
    expired_token = client.post(recover, json={**password, "token": sent["token"]})
    assert (expired_code.status_code, expired_code.json()) == (bad_code.status_code, bad_code.json())
    assert (expired_token.status_code, expired_token.json()) == (bad_token.status_code, bad_token.json())
    assert client.get("/api/v1/auth/me").status_code == 401
    with sqlite3.connect(setup_auth) as db:
        assert db.execute("SELECT email_verified_at FROM users WHERE id='admin-1'").fetchone() == (None,)
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='auth.email_verified'").fetchone() == (0,)


# ---------------------------------------------------------------- account recovery without email (2026-12-10)
def test_env_recovery_resets_super_admin_once_per_value(setup_auth, monkeypatch):
    monkeypatch.setenv("AMLPRO_SUPER_ADMIN_RECOVERY_PASSWORD", "Recovered-Pass-2026")
    initialize_auth_store()
    client = TestClient(app)
    assert login_with_csrf(client, json={"email": "admin@example.test", "password": "Admin-Password-2026!"}).status_code == 401
    ok = login_with_csrf(client, json={"email": "admin@example.test", "password": "Recovered-Pass-2026"})
    assert ok.status_code == 200 and ok.json()["mfa_enrollment_required"] is True
    with sqlite3.connect(setup_auth) as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='user.super_admin_recovered_env' AND outcome='success'").fetchone()[0] == 1
    # The admin later changes the password; restarting with the same variable must not undo it.
    login_super_admin(client, "admin@example.test", "Recovered-Pass-2026")
    assert client.post("/api/v1/auth/password/change", json={"current_password": "Recovered-Pass-2026",
                                                              "new_password": "Later-Changed-2027x"}).status_code == 200
    initialize_auth_store()
    assert login_with_csrf(TestClient(app), json={"email": "admin@example.test", "password": "Later-Changed-2027x"}).status_code == 200


def test_env_recovery_rejects_weak_values_and_is_inert_when_unset(setup_auth, monkeypatch):
    from app.auth import apply_env_super_admin_recovery, db_connect
    monkeypatch.delenv("AMLPRO_SUPER_ADMIN_RECOVERY_PASSWORD", raising=False)
    with db_connect() as db:
        assert apply_env_super_admin_recovery(db) == "not_set"
    monkeypatch.setenv("AMLPRO_SUPER_ADMIN_RECOVERY_PASSWORD", "weak")
    with db_connect() as db:
        assert apply_env_super_admin_recovery(db) == "rejected"
    assert login_with_csrf(TestClient(app), json={"email": "admin@example.test",
                                                   "password": "Admin-Password-2026!"}).status_code == 200


def test_super_admin_sets_temporary_password_for_investigator(setup_auth):
    admin = TestClient(app)
    login_super_admin(admin, "admin@example.test", "Admin-Password-2026!")
    created = admin.post("/api/v1/auth/users", json={"email": "inv@example.test", "display_name": "Investigator",
                                                    "password": "Original-Pass-2026"}).json()
    investigator = TestClient(app)
    assert login_with_csrf(investigator, json={"email": "inv@example.test", "password": "Original-Pass-2026"}).status_code == 200
    reset = admin.post(f"/api/v1/auth/users/{created['id']}/password/reset", json={"temporary_password": "Temporary-Pass-2026"})
    assert reset.status_code == 200 and reset.json()["must_change_password"] is True
    assert investigator.get("/api/v1/auth/me").status_code == 401            # signed out everywhere
    fresh = TestClient(app)
    signed_in = login_with_csrf(fresh, json={"email": "inv@example.test", "password": "Temporary-Pass-2026"})
    assert signed_in.status_code == 200 and signed_in.json()["user"]["must_change_password"] is True
    assert fresh.post("/api/v1/auth/password/change", json={"current_password": "Temporary-Pass-2026",
                                                            "new_password": "Own-New-Pass-2026"}).status_code == 200
    again = login_with_csrf(TestClient(app), json={"email": "inv@example.test", "password": "Own-New-Pass-2026"})
    assert again.json()["user"]["must_change_password"] is False


def test_temporary_password_rules(setup_auth):
    admin = TestClient(app)
    login_super_admin(admin, "admin@example.test", "Admin-Password-2026!")
    assert admin.post("/api/v1/auth/users/admin-1/password/reset", json={"temporary_password": "Temporary-Pass-2026"}).status_code == 400
    assert admin.post("/api/v1/auth/users/nope/password/reset", json={"temporary_password": "Temporary-Pass-2026"}).status_code == 404
    created = admin.post("/api/v1/auth/users", json={"email": "inv2@example.test", "display_name": "Investigator",
                                                    "password": "Original-Pass-2026"}).json()
    assert admin.post(f"/api/v1/auth/users/{created['id']}/password/reset", json={"temporary_password": "short"}).status_code == 422
    investigator = TestClient(app)
    login_with_csrf(investigator, json={"email": "inv2@example.test", "password": "Original-Pass-2026"})
    assert investigator.post("/api/v1/auth/users/admin-1/password/reset",
                             json={"temporary_password": "Temporary-Pass-2026"}).status_code == 403


def test_env_recovery_creates_the_super_admin_when_the_seat_is_empty(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "empty.sqlite3"))
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", raising=False)
    monkeypatch.setenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", "owner@example.test")
    monkeypatch.setenv("AMLPRO_SUPER_ADMIN_RECOVERY_PASSWORD", "Owner-Recovery-2026")
    initialize_case_store()
    with caplog.at_level("WARNING", logger="amlpro.auth"):
        initialize_auth_store()
    assert any("created owner@example.test" in r.getMessage() for r in caplog.records)
    login = login_with_csrf(TestClient(app), json={"email": "owner@example.test", "password": "Owner-Recovery-2026"})
    assert login.status_code == 200 and login.json()["user"]["role"] == "super_admin"
    caplog.clear()
    with caplog.at_level("WARNING", logger="amlpro.auth"):
        initialize_auth_store()                                 # restart: no second admin, says it was applied
    assert any("already applied" in r.getMessage() for r in caplog.records)
    with sqlite3.connect(tmp_path / "empty.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM users WHERE role='super_admin'").fetchone()[0] == 1


def test_env_recovery_without_admin_or_email_says_why(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "none.sqlite3"))
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", raising=False)
    monkeypatch.setenv("AMLPRO_SUPER_ADMIN_RECOVERY_PASSWORD", "Owner-Recovery-2026")
    initialize_case_store()
    with caplog.at_level("WARNING", logger="amlpro.auth"):
        initialize_auth_store()
    assert any("AMLPRO_BOOTSTRAP_ADMIN_EMAIL is not set" in r.getMessage() for r in caplog.records)
