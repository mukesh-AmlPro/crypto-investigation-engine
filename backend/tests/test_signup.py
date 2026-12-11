"""Self sign-up: email verification, Super Admin approval, no account enumeration (TEST DATA; email mocked)."""
import re

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.auth import get_current_user
from app.db import connect
from app.main import app

PW = "Signup-Password-2026!"


@pytest.fixture()
def mail(monkeypatch):
    monkeypatch.setenv("AMLPRO_SMTP_FROM", "sender@example.test")
    monkeypatch.setenv("AMLPRO_BREVO_API_KEY", "test-not-real")
    monkeypatch.setenv("AMLPRO_PASSWORD_RESET_URL", "https://amlpro.example.test/dashboard/")
    box = []
    monkeypatch.setattr(auth, "_send_email", lambda to, subject, body: box.append((to, subject, body)))
    import app.signup as signup
    monkeypatch.setattr(signup, "_send_email", lambda to, subject, body: box.append((to, subject, body)))
    with connect() as db:
        db.execute("DELETE FROM password_recovery_limits")
    return box


def _code(box, to):
    return re.search(r"\b(\d{6})\b", [m for m in box if m[0] == to and "verification code" in m[2]][-1][2]).group(1)


def _anon():
    previous = app.dependency_overrides.pop(get_current_user, None)
    return TestClient(app), previous


def _restore(previous):
    if previous is not None:
        app.dependency_overrides[get_current_user] = previous


def test_full_flow_signup_verify_approve_login(mail):
    client, previous = _anon()
    try:
        assert client.get("/api/v1/auth/options").json()["signup"] is True
        r = client.post("/api/v1/auth/signup", json={"display_name": "Asha  Rao", "email": " Asha@Example.test ",
                                                      "organization": "Acme FIU", "password": PW, "accept_terms": True})
        assert r.status_code == 202
        login = client.post("/api/v1/auth/login", json={"email": "asha@example.test", "password": PW})
        assert login.status_code == 403 and "Verify your email" in login.json()["detail"]
        assert client.post("/api/v1/auth/signup/verify", json={"email": "asha@example.test", "code": "000000"}).status_code == 400
        v = client.post("/api/v1/auth/signup/verify", json={"email": "asha@example.test", "code": _code(mail, "asha@example.test")})
        assert v.status_code == 200 and v.json()["status"] == "pending"
        assert any("waiting for approval" in m[1] for m in mail if m[0] == "admin@example.test")
        login = client.post("/api/v1/auth/login", json={"email": "asha@example.test", "password": PW})
        assert login.status_code == 403 and "waiting for approval" in login.json()["detail"]
        wrong = client.post("/api/v1/auth/login", json={"email": "asha@example.test", "password": "Wrong-Password-2026!"})
        assert wrong.status_code == 401 and wrong.json()["detail"] == "Invalid email or password"
    finally:
        _restore(previous)
    admin = TestClient(app)  # test context: Super Admin
    items = admin.get("/api/v1/auth/signups").json()["items"]
    target = next(i for i in items if i["email"] == "asha@example.test")
    assert target["signup_status"] == "pending" and target["organization"] == "Acme FIU" and target["display_name"] == "Asha Rao"
    assert admin.post(f"/api/v1/auth/signups/{target['id']}/approve").status_code == 200
    assert any(m[1] == "Your AMLPro account is approved" for m in mail)
    client, previous = _anon()
    try:
        ok = client.post("/api/v1/auth/login", json={"email": "asha@example.test", "password": PW})
        assert ok.status_code == 200, ok.text
    finally:
        _restore(previous)
    with connect() as db:
        row = db.execute("SELECT role, is_active, signup_status FROM users WHERE email='asha@example.test'").fetchone()
    assert (row["role"], row["is_active"], row["signup_status"]) == ("investigator", 1, None)


def test_existing_email_is_not_revealed_and_owner_is_warned(mail):
    client, previous = _anon()
    try:
        r = client.post("/api/v1/auth/signup", json={"display_name": "Mallory", "email": "admin@example.test", "password": PW, "accept_terms": True})
        assert r.status_code == 202 and r.json()["message"].startswith("If this email can be used")
    finally:
        _restore(previous)
    assert any(m[0] == "admin@example.test" and m[1] == "AMLPro sign-up attempt" for m in mail)
    with connect() as db:
        assert db.execute("SELECT role FROM users WHERE email='admin@example.test'").fetchone()["role"] == "super_admin"


def test_reject_and_resend_and_limits(mail):
    client, previous = _anon()
    try:
        client.post("/api/v1/auth/signup", json={"display_name": "Bob", "email": "bob@example.test", "password": PW, "accept_terms": True})
        first = _code(mail, "bob@example.test")
        client.post("/api/v1/auth/signup/resend", json={"email": "bob@example.test"})
        second = _code(mail, "bob@example.test")
        if first != second:
            assert client.post("/api/v1/auth/signup/verify", json={"email": "bob@example.test", "code": first}).status_code == 400
        assert client.post("/api/v1/auth/signup/verify", json={"email": "bob@example.test", "code": second}).status_code == 200
    finally:
        _restore(previous)
    admin = TestClient(app)
    uid = next(i["id"] for i in admin.get("/api/v1/auth/signups").json()["items"] if i["email"] == "bob@example.test")
    assert admin.post(f"/api/v1/auth/signups/{uid}/reject", json={"reason": "Unknown organisation"}).status_code == 200
    client, previous = _anon()
    try:
        r = client.post("/api/v1/auth/login", json={"email": "bob@example.test", "password": PW})
        assert r.status_code == 403 and "not approved" in r.json()["detail"]
    finally:
        _restore(previous)


def test_code_attempts_are_capped(mail):
    client, previous = _anon()
    try:
        client.post("/api/v1/auth/signup", json={"display_name": "Eve", "email": "eve@example.test", "password": PW, "accept_terms": True})
        good = _code(mail, "eve@example.test")
        bad = "111111" if good != "111111" else "222222"
        for _ in range(5):
            client.post("/api/v1/auth/signup/verify", json={"email": "eve@example.test", "code": bad})
        assert client.post("/api/v1/auth/signup/verify", json={"email": "eve@example.test", "code": good}).status_code == 400
    finally:
        _restore(previous)


@pytest.mark.parametrize("body", [
    {"display_name": "X", "email": "x@example.test", "password": PW},                       # name too short
    {"display_name": "Xavier", "email": "not-an-email", "password": PW},
    {"display_name": "Xavier", "email": "x@example.test", "password": "alllowercase-no-digit"},
    {"display_name": "Xavier", "email": "x@example.test", "password": PW, "role": "super_admin"},
    {"display_name": "Xavier", "email": "x@example.test", "password": PW},                  # terms not accepted
    {"display_name": "Xavier", "email": "x@example.test", "password": PW, "accept_terms": False},
])
def test_bad_signup_input_is_refused(mail, body):
    client, previous = _anon()
    try:
        assert client.post("/api/v1/auth/signup", json=body).status_code in (400, 422)
    finally:
        _restore(previous)


def test_signup_off_without_email_or_by_switch(mail, monkeypatch):
    client, previous = _anon()
    try:
        monkeypatch.setenv("AMLPRO_SELF_SIGNUP", "0")
        assert client.get("/api/v1/auth/options").json()["signup"] is False
        assert client.post("/api/v1/auth/signup", json={"display_name": "Zed", "email": "z@example.test", "password": PW, "accept_terms": True}).status_code == 503
    finally:
        _restore(previous)


def test_approve_requires_open_request(mail):
    admin = TestClient(app)
    with connect() as db:
        uid = db.execute("SELECT id FROM users WHERE email='admin@example.test'").fetchone()["id"]
    assert admin.post(f"/api/v1/auth/signups/{uid}/approve").status_code == 409
    assert admin.post("/api/v1/auth/signups/nope/approve").status_code == 404


def test_signup_records_terms_consent(mail):
    from app.db import connect
    from app.public_site import TERMS_VERSION
    client, previous = _anon()
    try:
        assert client.post("/api/v1/auth/signup", json={"display_name": "Tara", "email": "tara@example.test", "password": PW,
                                                        "accept_terms": True}).status_code == 202
    finally:
        _restore(previous)
    with connect() as db:
        row = db.execute("SELECT terms_accepted_at, terms_version FROM users WHERE email='tara@example.test'").fetchone()
    assert row["terms_accepted_at"] and row["terms_version"] == TERMS_VERSION
