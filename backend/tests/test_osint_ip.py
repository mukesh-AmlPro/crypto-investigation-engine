"""S10.5 IP and network context from RDAP (TEST FIXTURE response)."""
import httpx
from fastapi.testclient import TestClient

from app.intel import osint
from app.main import app

RDAP = {"handle": "NET-TEST-1", "name": "TEST-HOSTING", "startAddress": "8.8.8.0", "endAddress": "8.8.8.255", "country": "US",
        "type": "DIRECT ALLOCATION", "cidr0_cidrs": [{"v4prefix": "8.8.8.0", "length": 24}],
        "events": [{"eventAction": "registration", "eventDate": "2014-03-14T00:00:00Z"}],
        "entities": [{"roles": ["registrant"], "vcardArray": ["vcard", [["fn", {}, "text", "Example Hosting LLC"]]]},
                     {"roles": ["abuse"], "vcardArray": ["vcard", [["email", {}, "text", "abuse@example.test"]]]}]}


def test_ip_context_parsed_and_private_refused(monkeypatch):
    real = httpx.AsyncClient
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=RDAP))
    monkeypatch.setattr(osint.httpx, "AsyncClient", lambda **kw: real(transport=transport, **{k: v for k, v in kw.items() if k != "event_hooks"}))
    c = TestClient(app)
    d = c.get("/api/v1/osint/ip", params={"q": "8.8.8.8"}).json()
    data = d["rdap"]["data"]
    assert data["network_operator"] == "Example Hosting LLC" and data["cidr"] == ["8.8.8.0/24"] and data["abuse_contact"] == "abuse@example.test"
    assert "never a person" in d["note"]
    for bad in ("10.0.0.1", "127.0.0.1", "not-an-ip"):
        assert c.get("/api/v1/osint/ip", params={"q": bad}).status_code == 422
