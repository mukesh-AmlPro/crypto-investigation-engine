import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.intel import osint
from app.main import app

NEW = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
RDAP = {"events": [{"eventAction": "registration", "eventDate": NEW}, {"eventAction": "expiration", "eventDate": "2027-01-01T00:00:00Z"}],
        "status": ["client transfer prohibited"], "nameservers": [{"ldhName": "NS1.HOST.EXAMPLE"}],
        "entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "Good Registrar Ltd"]]]},
                     {"roles": ["registrant"], "vcardArray": ["vcard", [["fn", {}, "text", "Jane Private"], ["email", {}, "text", "jane@private.example"]]]}]}


def transport(fail=()):
    def handler(request: httpx.Request):
        host = request.url.host
        if host in fail:
            return httpx.Response(503)
        if host == "rdap.org":
            return httpx.Response(200, json=RDAP)
        if host == "cloudflare-dns.com":
            t = request.url.params["type"]
            return httpx.Response(200, json={"Answer": [{"data": {"A": "203.0.113.7", "NS": "ns1.host.example."}.get(t, "x")}]})
        if host == "crt.sh":
            return httpx.Response(200, json=[{"name_value": "scam-shop.com\nwww.scam-shop.com", "issuer_name": "C=US, O=Let's Encrypt, CN=R3", "not_before": "2026-12-01T00:00:00"}])
        if host == "archive.org":
            return httpx.Response(200, json={"archived_snapshots": {}})
        return httpx.Response(404)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), event_hooks={"request": [osint._guard_request]})


@pytest.mark.parametrize("value,expected", [("https://Scam-Shop.com/login?x=1", "scam-shop.com"), ("www.example.org", "www.example.org"),
                                            ("bücher.de", "xn--bcher-kva.de")])
def test_clean_domain_accepts_domains_and_urls(value, expected):
    assert osint.clean_domain(value) == expected


@pytest.mark.parametrize("value", ["", "localhost", "10.0.0.1", "http://127.0.0.1/x", "printer.local", "nodot", "a b.com", "-bad-.com"])
def test_clean_domain_refuses_ips_and_local_names(value):
    with pytest.raises(ValueError):
        osint.clean_domain(value)


def test_lookup_keeps_registration_facts_but_never_contacts():
    r = asyncio.run(osint.lookup("scam-shop.com", transport()))
    rdap = r["rdap"]["data"]
    assert rdap["registrar"] == "Good Registrar Ltd" and rdap["nameservers"] == ["ns1.host.example"]
    assert "Jane" not in str(r) and "jane@" not in str(r)
    assert r["dns"]["data"]["A"] == ["203.0.113.7"]
    assert r["certificates"]["data"]["subdomains"] == ["www.scam-shop.com"]
    assert r["certificates"]["data"]["issuers"] == ["Let's Encrypt"]
    assert any("Registered 10 day" in f for f in r["flags"])
    assert any("No archived snapshot" in f for f in r["flags"])
    assert all(r[k]["retrieved_at"] and r[k]["source"] for k in ("rdap", "dns", "certificates", "wayback"))


def test_failed_source_is_unavailable_not_invented():
    r = asyncio.run(osint.lookup("scam-shop.com", transport(fail={"crt.sh"})))
    assert r["certificates"]["status"] == "unavailable" and r["certificates"]["data"] is None
    assert not any("No certificates" in f for f in r["flags"])


def test_disabled_source(monkeypatch):
    monkeypatch.setenv("AMLPRO_OSINT_DISABLED_SOURCES", "crtsh,dns")
    r = asyncio.run(osint.lookup("scam-shop.com", transport()))
    assert r["certificates"]["status"] == "disabled" and r["dns"]["status"] == "disabled"


def test_redirects_to_private_or_plain_http_are_refused():
    async def go():
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={})),
                                   event_hooks={"request": [osint._guard_request]})
        for url in ("http://rdap.example.com/x", "https://169.254.169.254/latest", "https://localhost/x"):
            with pytest.raises(httpx.UnsupportedProtocol):
                await client.get(url)
        await client.aclose()
    asyncio.run(go())


def test_routes(monkeypatch):
    client = TestClient(app)
    assert client.get("/api/v1/osint/domain", params={"q": "10.0.0.1"}).status_code == 422
    assert "Person identifiers" in client.get("/api/v1/osint/sources").json()["scope"]

    async def fake_lookup(domain, client=None):
        return {"domain": domain, "rdap": {"status": "ok"}, "flags": []}
    monkeypatch.setattr(osint, "lookup", fake_lookup)
    r = client.get("/api/v1/osint/domain", params={"q": "https://scam-shop.com/x"})
    assert r.status_code == 200 and r.json()["domain"] == "scam-shop.com"


def test_abusech_sources_need_a_key_and_report_listings(monkeypatch):
    monkeypatch.delenv("AMLPRO_ABUSECH_AUTH_KEY", raising=False)
    out = asyncio.run(osint.lookup("scam-shop.com", transport()))
    assert out["urlhaus"]["status"] == "not_configured" and out["threatfox"]["status"] == "not_configured"

    monkeypatch.setenv("AMLPRO_ABUSECH_AUTH_KEY", "test-key-not-real")
    seen = []

    def handler(request: httpx.Request):
        if request.url.host in ("urlhaus-api.abuse.ch", "threatfox-api.abuse.ch"):
            seen.append((request.url.host, request.headers.get("Auth-Key"), request.content))
        if request.url.host == "urlhaus-api.abuse.ch":
            return httpx.Response(200, json={"query_status": "ok", "url_count": "3", "firstseen": "2026-11-01 10:00:00 UTC",
                                             "urlhaus_reference": "https://urlhaus.abuse.ch/host/scam-shop.com/",
                                             "blacklists": {"spamhaus_dbl": "abused_legit_malware", "surbl": "not listed"},
                                             "urls": [{"url_status": "online", "threat": "malware_download"}, {"url_status": "offline", "threat": "malware_download"}]})
        if request.url.host == "threatfox-api.abuse.ch":
            return httpx.Response(200, json={"query_status": "ok", "data": [{"malware_printable": "Lumma Stealer", "threat_type": "botnet_cc", "first_seen": "2026-11-02"}]})
        return httpx.Response(404)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), event_hooks={"request": [osint._guard_request]})
    out = asyncio.run(osint.lookup("scam-shop.com", client))
    assert out["urlhaus"]["data"]["listed"] and out["urlhaus"]["data"]["urls"] == 3 and out["urlhaus"]["data"]["online_now"] == 1
    assert out["threatfox"]["data"]["malware"] == ["Lumma Stealer"]
    assert any("URLhaus lists 3" in f and "Legitimate sites" in f for f in out["flags"]) and any("Lumma Stealer" in f for f in out["flags"])
    assert all(k == "test-key-not-real" for _, k, _ in seen) and b"host=scam-shop.com" in seen[0][2]
    assert "test-key-not-real" not in str(out)  # the key never appears in the result


def test_abusech_no_result_is_not_listed():
    assert osint.parse_urlhaus({"query_status": "no_results"}) == {"listed": False, "urls": 0}
    assert osint.parse_threatfox({"query_status": "no_result"}) == {"listed": False, "indicators": 0}


def test_safe_browsing_needs_key_uses_qualified_wording_and_hides_the_key(monkeypatch):
    monkeypatch.delenv("AMLPRO_GOOGLE_SAFE_BROWSING_KEY", raising=False)
    out = asyncio.run(osint.lookup("scam-shop.com", transport()))
    assert out["safebrowsing"]["status"] == "not_configured"

    monkeypatch.setenv("AMLPRO_GOOGLE_SAFE_BROWSING_KEY", "sb-test-key-not-real")
    sent = []

    def handler(request: httpx.Request):
        if request.url.host == "safebrowsing.googleapis.com":
            sent.append(request)
            return httpx.Response(200, json={"matches": [{"threatType": "SOCIAL_ENGINEERING", "threat": {"url": "https://scam-shop.com/"}}]})
        return httpx.Response(404)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), event_hooks={"request": [osint._guard_request]})
    out = asyncio.run(osint.lookup("scam-shop.com", client))
    body = __import__("json").loads(sent[0].content)
    assert {e["url"] for e in body["threatInfo"]["threatEntries"]} == {"http://scam-shop.com/", "https://scam-shop.com/"}
    sb = out["safebrowsing"]["data"]
    assert sb["listed"] and sb["threat_types"] == ["SOCIAL_ENGINEERING"] and sb["advisory"].startswith("https://developers.google.com/")
    flag = next(f for f in out["flags"] if f.startswith("Google Safe Browsing"))
    assert "suspected" in flag and "phishing" in flag and "Advisory provided by Google" in flag
    assert "sb-test-key-not-real" not in str(out)
    assert osint.parse_safebrowsing({}) ["listed"] is False


def test_safe_browsing_error_never_echoes_the_key(monkeypatch):
    monkeypatch.setenv("AMLPRO_GOOGLE_SAFE_BROWSING_KEY", "sb-test-key-not-real")
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(403, json={"error": {"message": "API key not valid"}})),
                               event_hooks={"request": [osint._guard_request]})
    out = asyncio.run(osint.lookup("scam-shop.com", client))
    assert out["safebrowsing"]["status"] == "unavailable" and "sb-test-key-not-real" not in str(out)
