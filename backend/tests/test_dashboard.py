from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_dashboard_is_served_from_api_origin():
    response = client.get("/dashboard/")
    assert response.status_code == 200
    assert "AMLPro Trace" in response.text
    assert "Wallet investigation" in response.text


def test_root_advertises_dashboard_and_api_docs():
    response = client.get("/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["dashboard"] == "/dashboard/"
    assert payload["api_docs"] == "/docs"


def test_health_remains_available():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
