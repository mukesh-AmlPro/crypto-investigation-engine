from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_xrpl_classic_address_validation_is_offline():
    response = client.get("/api/v1/xrp-ledger/validate/rG1QQv2nh2gr7RCZ1P8YYcBUKCCN633jCn")
    assert response.status_code == 200
    assert response.json()["valid"] is True


def test_xrpl_transaction_rejects_invalid_hash_without_provider():
    response = client.get("/api/v1/xrp-ledger/transaction/not-a-hash")
    assert response.status_code == 400


def test_xrpl_history_rejects_invalid_address_before_provider_setup():
    response = client.get("/api/v1/xrp-ledger/address/not-an-address/transactions")
    assert response.status_code == 400


def test_xrpl_endpoints_require_rpc_configuration(monkeypatch):
    monkeypatch.delenv("XRPL_RPC_URL", raising=False)
    response = client.get("/api/v1/xrp-ledger/verify")
    assert response.status_code == 503
