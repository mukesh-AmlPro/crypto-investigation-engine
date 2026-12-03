from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_solana_address_validation_is_offline():
    response = client.get("/api/v1/solana/validate/11111111111111111111111111111111")
    assert response.status_code == 200
    assert response.json()["valid"] is True


def test_solana_transaction_rejects_invalid_signature_without_provider():
    response = client.get("/api/v1/solana/transaction/not-a-signature")
    assert response.status_code == 400


def test_solana_history_rejects_invalid_address_before_provider_setup():
    response = client.get("/api/v1/solana/address/not-an-address/transactions")
    assert response.status_code == 400


def test_solana_endpoints_require_rpc_configuration(monkeypatch):
    monkeypatch.delenv("SOLANA_RPC_URL", raising=False)
    response = client.get("/api/v1/solana/verify")
    assert response.status_code == 503
