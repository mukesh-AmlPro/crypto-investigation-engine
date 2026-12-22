"""S10.8 IOC-to-wallet pivot: exact ThreatFox matches only (TEST FIXTURE responses)."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.intel import osint
from app.main import app

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
RESP = {"query_status": "ok", "data": [
    {"id": "1", "ioc": ADDR, "ioc_type": "payment_address", "threat_type": "payload", "malware_printable": "TestLocker", "confidence_level": 75},
    {"id": "2", "ioc": ADDR + "x", "ioc_type": "url", "malware_printable": "Other"}]}


def test_not_configured_without_key(monkeypatch):
    monkeypatch.delenv("AMLPRO_ABUSECH_AUTH_KEY", raising=False)
    d = TestClient(app).get("/api/v1/osint/wallet-ioc", params={"address": ADDR}).json()
    assert d["threatfox"]["status"] == "not_configured" and "not to a person" in d["note"]


def test_exact_matches_only(monkeypatch):
    monkeypatch.setenv("AMLPRO_ABUSECH_AUTH_KEY", "test-key")
    real = httpx.AsyncClient
    monkeypatch.setattr(osint.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=RESP)), **kw))
    d = TestClient(app).get("/api/v1/osint/wallet-ioc", params={"address": ADDR}).json()
    assert [m["malware"] for m in d["threatfox"]["data"]] == ["TestLocker"]
    assert TestClient(app).get("/api/v1/osint/wallet-ioc", params={"address": "x"}).status_code == 422


def test_advisory_reference_belongs_only_to_exact_wallet():
    reference = "https://example.invalid/advisory/42"
    rows = [{"ioc": ADDR, "id": "42", "reference": reference},
            {"ioc": ADDR.upper(), "reference": reference},
            {"ioc": ADDR + "x", "reference": reference + "/" + ADDR},
            {"comment": ADDR, "reference": reference}]
    matches = osint.parse_wallet_ioc({"query_status": "ok", "data": rows}, ADDR)
    assert [(m["threatfox_id"], m["reference"]) for m in matches] == [("42", reference)]


@pytest.mark.parametrize("body,status,data", [
    ({"query_status": "no_result"}, "ok", []),
    ({"query_status": "rate_limited"}, "unavailable", None),
    ({"query_status": "ok", "data": {}}, "unavailable", None),
])
def test_wallet_search_coverage(monkeypatch, body, status, data):
    monkeypatch.setenv("AMLPRO_ABUSECH_AUTH_KEY", "test-key")
    real = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    monkeypatch.setattr(osint.httpx, "AsyncClient", lambda **kw: real(transport=transport, **kw))
    section = TestClient(app).get("/api/v1/osint/wallet-ioc", params={"address": ADDR}).json()["threatfox"]
    assert (section["status"], section["data"]) == (status, data)
