"""S10.8 IOC-to-wallet pivot: exact ThreatFox matches only (TEST FIXTURE responses)."""
import httpx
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
