from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_network_catalog_endpoint_exposes_implemented_and_planned_counts():
    response = client.get("/api/v1/networks/catalog")
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 23
    assert payload["implemented_count"] == 3
    assert payload["planned_count"] == 20


def test_address_detection_endpoint_returns_evm_ambiguity():
    response = client.post(
        "/api/v1/networks/detect",
        json={"address": "0x" + "a" * 40},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["candidate_count"] == 8
    assert payload["requires_network_selection"] is True
    assert payload["investigation_ready"] is False


def test_address_detection_endpoint_rejects_blank_address():
    response = client.post("/api/v1/networks/detect", json={"address": " "})
    assert response.status_code == 400
