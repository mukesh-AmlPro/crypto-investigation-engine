import hashlib

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)
ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def valid_tron_address():
    payload = bytes.fromhex("41" + "11" * 20)
    checksum = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    number = int.from_bytes(payload + checksum, "big")
    encoded = ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = ALPHABET[remainder] + encoded
    leading = len(payload + checksum) - len((payload + checksum).lstrip(b"\x00"))
    return "1" * leading + encoded


def test_tron_transaction_rejects_invalid_id_without_api():
    response = client.get("/api/v1/tron/transaction/not-a-transaction-id")
    assert response.status_code == 400


def test_tron_balance_rejects_invalid_address_without_api():
    response = client.get("/api/v1/tron/balance/invalid")
    assert response.status_code == 400


def test_tron_address_validation_is_offline():
    address = valid_tron_address()
    response = client.get(f"/api/v1/tron/validate/{address}")
    assert response.status_code == 200
    assert response.json()["valid"] is True


def test_tron_api_requires_explicit_provider_configuration(monkeypatch):
    monkeypatch.delenv("TRON_API_BASE_URL", raising=False)
    response = client.get("/api/v1/tron/transaction/" + "a" * 64)
    assert response.status_code == 503



def test_tron_history_rejects_invalid_address_without_provider():
    response = client.get("/api/v1/tron/address/invalid/history")
    assert response.status_code == 400


def test_tron_history_requires_separate_history_provider(monkeypatch):
    monkeypatch.setenv("TRON_API_BASE_URL", "http://127.0.0.1:8090")
    monkeypatch.delenv("TRON_HISTORY_API_BASE_URL", raising=False)
    response = client.get(f"/api/v1/tron/address/{valid_tron_address()}/history")
    assert response.status_code == 503


def test_tron_history_rejects_limit_above_provider_bound():
    response = client.get(
        f"/api/v1/tron/address/{valid_tron_address()}/history?limit=201"
    )
    assert response.status_code == 422
