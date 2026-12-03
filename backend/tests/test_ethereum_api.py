from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_ethereum_transaction_rejects_invalid_hash_without_rpc():
    response = client.get("/api/v1/ethereum/transaction/not-a-hash")
    assert response.status_code == 400


def test_ethereum_balance_rejects_invalid_address_without_rpc():
    response = client.get("/api/v1/ethereum/balance/invalid")
    assert response.status_code == 400


def test_ethereum_routes_require_rpc_configuration(monkeypatch):
    monkeypatch.delenv("ETHEREUM_RPC_URL", raising=False)
    response = client.get(
        "/api/v1/ethereum/transaction/0x" + "a" * 64
    )
    assert response.status_code == 503


def test_ethereum_address_syntax_validation_does_not_require_rpc(monkeypatch):
    monkeypatch.delenv("ETHEREUM_RPC_URL", raising=False)
    response = client.get("/api/v1/ethereum/validate/0x" + "a" * 40)
    assert response.status_code == 200
    assert response.json()["valid"] is True
    invalid = client.get("/api/v1/ethereum/validate/not-an-address")
    assert invalid.status_code == 200
    assert invalid.json()["valid"] is False
