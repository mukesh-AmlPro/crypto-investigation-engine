import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password, initialize_auth_store
from app.main import app


@pytest.fixture()
def security_client(tmp_path, monkeypatch):
    db_path = tmp_path / "security.sqlite3"
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(db_path))
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", raising=False)
    initialize_auth_store()
    salt, digest = hash_password("Security-Test-Password-2026!")
    import sqlite3
    with sqlite3.connect(db_path) as db:
        db.execute(
            "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES ('security-admin','admin@example.test','Security Admin',?,?,'investigator',1,'2026-01-01','2026-01-01')",
            (salt, digest),
        )
    return TestClient(app)


@pytest.mark.parametrize("path", [
    "/api/v1/networks/catalog",
    "/api/v1/networks/initial",
    "/api/v1/bitcoin/validate/not-a-valid-address",
    "/api/v1/ethereum/validate/not-a-valid-address",
    "/api/v1/evm/ethereum/verify",
    "/api/v1/tron/validate/not-a-valid-address",
    "/api/v1/solana/validate/not-a-valid-address",
    "/api/v1/investigations/bitcoin/fund-flow",
])
def test_blockchain_api_requires_authentication(security_client, path):
    response = security_client.get(path) if path != "/api/v1/investigations/bitcoin/fund-flow" else security_client.post(path, json={})
    assert response.status_code == 401


def test_authenticated_user_can_access_read_only_validation(security_client):
    login = security_client.post("/api/v1/auth/login", json={
        "email": "admin@example.test",
        "password": "Security-Test-Password-2026!",
    })
    assert login.status_code == 200
    response = security_client.get("/api/v1/bitcoin/validate/not-a-valid-address")
    assert response.status_code in (200, 400, 502, 503)
