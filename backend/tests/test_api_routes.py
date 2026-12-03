from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_system_status_endpoint():
    response = client.get("/api/v1/status")

    assert response.status_code == 200
    assert response.json()["project"] == "AMLPro Trace"


def test_initial_networks_endpoint():
    response = client.get("/api/v1/networks/initial")

    assert response.status_code == 200
    networks = response.json()["networks"]
    assert {"bitcoin", "ethereum", "tron"} <= set(networks)


def test_planned_networks_endpoint():
    response = client.get("/api/v1/networks/planned")

    assert response.status_code == 200
    networks = response.json()["networks"]
    assert "Polygon" in networks
    assert "Solana" in networks


def test_invalid_bitcoin_transaction_hash_is_rejected_before_rpc():
    response = client.get("/api/v1/bitcoin/transaction/not-a-valid-txid")

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid Bitcoin transaction hash"
