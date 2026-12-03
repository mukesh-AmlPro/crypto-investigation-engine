from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_network_catalog_endpoint_exposes_evm_adapters():
    response = client.get("/api/v1/networks/catalog")
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 23
    assert payload["implemented_count"] == 12
    assert payload["planned_count"] == 11
    implemented = {item["id"] for item in payload["networks"] if item["adapter_implemented"]}
    assert {"bitcoin", "ethereum", "tron", "bnb-smart-chain", "polygon", "base"} <= implemented


def test_address_detection_endpoint_returns_all_evm_candidates():
    response = client.post("/api/v1/networks/detect", json={"address": "0x" + "a" * 40})
    assert response.status_code == 200
    payload = response.json()
    assert payload["candidate_count"] == 8
    assert all(item["implemented"] for item in payload["candidates"])
    assert payload["requires_network_selection"] is True
    assert payload["investigation_ready"] is False


def test_address_detection_endpoint_rejects_blank_address():
    response = client.post("/api/v1/networks/detect", json={"address": " "})
    assert response.status_code == 400


def test_evm_endpoint_requires_configured_provider(monkeypatch):
    monkeypatch.delenv("BASE_RPC_URL", raising=False)
    response = client.get("/api/v1/evm/base/verify")
    assert response.status_code == 503


def test_evm_endpoint_rejects_unknown_network():
    response = client.get("/api/v1/evm/unknown/verify")
    assert response.status_code == 404


def test_solana_address_detection_marks_adapter_ready():
    response = client.post(
        "/api/v1/networks/detect",
        json={"address": "11111111111111111111111111111111"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["investigation_ready"] is True
    assert payload["candidates"][0]["id"] == "solana"


def test_xrp_address_detection_marks_adapter_ready():
    response = client.post(
        "/api/v1/networks/detect",
        json={"address": "rG1QQv2nh2gr7RCZ1P8YYcBUKCCN633jCn"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["investigation_ready"] is True
    assert payload["candidates"][0]["id"] == "xrp-ledger"
