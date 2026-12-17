from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
import app.passkeys as passkeys
from tests.conftest import login_with_csrf


def _client(make_user):
    make_user("passkey-user", "user@example.test", "Strong-Pass-2026!", role="investigator")
    client = TestClient(app)
    login = login_with_csrf(client, {"email": "user@example.test", "password": "Strong-Pass-2026!"})
    assert login.status_code == 200
    return client


def _configure(monkeypatch):
    monkeypatch.setenv("AMLPRO_WEBAUTHN_RP_ID", "example.test")
    monkeypatch.setenv("AMLPRO_WEBAUTHN_ORIGINS", '["https://example.test"]')


def test_passkeys_fail_closed_when_origin_config_is_missing(make_user, monkeypatch):
    client = _client(make_user)
    monkeypatch.delenv("AMLPRO_WEBAUTHN_RP_ID", raising=False)
    monkeypatch.delenv("AMLPRO_WEBAUTHN_ORIGINS", raising=False)
    response = client.post("/api/v1/auth/passkeys/registration/options", json={"name": "Laptop"})
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]


def test_passkey_registration_listing_assertion_and_replay(make_user, monkeypatch):
    _configure(monkeypatch)
    client = _client(make_user)

    options = client.post("/api/v1/auth/passkeys/registration/options", json={"name": "Work key"})
    assert options.status_code == 200
    assert options.json()["options"]["rp"]["id"] == "example.test"
    assert options.json()["options"]["authenticatorSelection"]["userVerification"] == "required"

    credential_id = b"amlpro-test-credential"
    monkeypatch.setattr(passkeys, "verify_registration_response", lambda **kwargs: SimpleNamespace(
        credential_id=credential_id, credential_public_key=b"test-public-key", sign_count=0))
    registered = client.post("/api/v1/auth/passkeys/registration/verify", json={
        "challenge_id": options.json()["challenge_id"],
        "name": "Work key",
        "credential": {"id": "YW1scHJvLXRlc3QtY3JlZGVudGlhbA", "rawId": "YW1scHJvLXRlc3QtY3JlZGVudGlhbA",
                       "type": "public-key", "response": {}},
    })
    assert registered.status_code == 200, registered.text

    listed = client.get("/api/v1/auth/passkeys")
    assert listed.status_code == 200
    assert listed.json()["passkeys"][0]["name"] == "Work key"
    assert "credential_id" not in listed.json()["passkeys"][0]
    assert "public_key" not in listed.json()["passkeys"][0]

    challenge = client.post("/api/v1/auth/passkeys/assertion/options")
    assert challenge.status_code == 200
    monkeypatch.setattr(passkeys, "verify_authentication_response", lambda **kwargs: SimpleNamespace(new_sign_count=1))
    assertion = {
        "challenge_id": challenge.json()["challenge_id"],
        "credential": {"id": "YW1scHJvLXRlc3QtY3JlZGVudGlhbA",
                       "rawId": "YW1scHJvLXRlc3QtY3JlZGVudGlhbA",
                       "type": "public-key", "response": {}},
    }
    verified = client.post("/api/v1/auth/passkeys/assertion/verify", json=assertion)
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "verified"
    replayed = client.post("/api/v1/auth/passkeys/assertion/verify", json=assertion)
    assert replayed.status_code == 400


def test_passkey_registration_verification_failure_consumes_challenge(make_user, monkeypatch):
    _configure(monkeypatch)
    client = _client(make_user)
    options = client.post("/api/v1/auth/passkeys/registration/options", json={"name": "Work key"})
    monkeypatch.setattr(passkeys, "verify_registration_response", lambda **kwargs: (_ for _ in ()).throw(ValueError("private verifier detail")))
    body = {"challenge_id": options.json()["challenge_id"], "name": "Work key",
            "credential": {"id": "bad", "rawId": "bad", "type": "public-key", "response": {}}}
    first = client.post("/api/v1/auth/passkeys/registration/verify", json=body)
    replay = client.post("/api/v1/auth/passkeys/registration/verify", json=body)
    assert first.status_code == 400
    assert "private verifier detail" not in first.text
    assert replay.status_code == 400


def test_invalid_origin_configuration_is_rejected(make_user, monkeypatch):
    client = _client(make_user)
    monkeypatch.setenv("AMLPRO_WEBAUTHN_RP_ID", "example.test")
    monkeypatch.setenv("AMLPRO_WEBAUTHN_ORIGINS", '["https://evil.example/extra"]')
    response = client.post("/api/v1/auth/passkeys/registration/options", json={"name": "Laptop"})
    assert response.status_code == 503


def test_passkey_listing_and_revocation_are_owner_scoped(make_user, monkeypatch):
    _configure(monkeypatch)
    client = _client(make_user)
    make_user("other-user", "other@example.test", "Other-Strong-Pass-2026!", role="investigator")
    from app.auth import db_connect
    with db_connect() as db:
        passkeys._schema(db)
        db.execute(
            "INSERT INTO webauthn_credentials(id,user_id,tenant_id,name,credential_id,public_key,created_at) "
            "VALUES('other-key','other-user','default','Other key','b3RoZXIta2V5','cHVibGlj','2026-01-01T00:00:00+00:00')"
        )
    assert client.get("/api/v1/auth/passkeys").json() == {"passkeys": []}
    deleted = client.delete("/api/v1/auth/passkeys/other-key")
    assert deleted.status_code == 404
    with db_connect() as db:
        assert db.execute("SELECT COUNT(*) FROM webauthn_credentials WHERE id='other-key'").fetchone()[0] == 1


def test_passkey_challenge_cannot_cross_authenticated_sessions(make_user, monkeypatch):
    _configure(monkeypatch)
    client_a = _client(make_user)
    challenge = client_a.post("/api/v1/auth/passkeys/registration/options", json={"name": "Work key"})
    assert challenge.status_code == 200

    client_b = TestClient(app)
    login = login_with_csrf(client_b, {"email": "user@example.test", "password": "Strong-Pass-2026!"})
    assert login.status_code == 200
    result = client_b.post("/api/v1/auth/passkeys/registration/verify", json={
        "challenge_id": challenge.json()["challenge_id"],
        "name": "Work key",
        "credential": {"id": "bad", "rawId": "bad", "type": "public-key", "response": {}},
    })
    assert result.status_code == 400
    assert "invalid or expired" in result.json()["detail"]


def test_passkey_challenge_fails_after_its_session_is_revoked(make_user, monkeypatch):
    import hashlib
    from app.auth import db_connect

    _configure(monkeypatch)
    client = _client(make_user)
    challenge = client.post("/api/v1/auth/passkeys/registration/options", json={"name": "Work key"})
    assert challenge.status_code == 200
    session_token = client.cookies.get("amlpro_session")
    token_hash = hashlib.sha256(session_token.encode()).hexdigest()
    with db_connect() as db:
        db.execute("UPDATE auth_sessions SET revoked_at=? WHERE token_hash=?", ("2026-12-12T00:00:00+00:00", token_hash))
    result = client.post("/api/v1/auth/passkeys/registration/verify", json={
        "challenge_id": challenge.json()["challenge_id"],
        "name": "Work key",
        "credential": {"id": "bad", "rawId": "bad", "type": "public-key", "response": {}},
    })
    assert result.status_code == 401
    assert result.json()["detail"] == "Session expired or invalid"
