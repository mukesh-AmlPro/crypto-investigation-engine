"""S10.15.05: other websites on one certificate. Certificates and sites are TEST FIXTURES made here."""
import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app.intel import cert_links as c


def pem(*names):
    key, name, start = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "TEST")]), datetime(2026, 1, 1, tzinfo=timezone.utc)
    made = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(start).not_valid_after(start + timedelta(days=90))
    if names:
        made = made.add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), critical=False)
    return made.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)


def row(i, serial=None, day="2026-01-01"):
    return {"id": i, "serial_number": serial or f"s{i}", "issuer_name": "O=TEST", "not_before": day + "T00:00:00", "not_after": "2026-04-01T00:00:00"}


def client(rows, certificates):
    asked = []

    def answer(request):
        asked.append(str(request.url))
        if "q" in request.url.params:
            return httpx.Response(200, json=rows)
        found = certificates.get(request.url.params["d"])
        return httpx.Response(200, content=found) if found else httpx.Response(502)
    made = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    made.asked = asked
    return made


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    async def nothing(_s):
        return None
    monkeypatch.setattr(c.asyncio, "sleep", nothing)


@pytest.mark.parametrize("name,site", [("www.Shop.example.com", "example.com"), ("*.a.co.uk", "a.co.uk"), ("x.y.pages.dev", "y.pages.dev"), ("pages.dev", "pages.dev"), ("co.uk", "co.uk"), ("a.io", "a.io")])
def test_site_of(name, site):
    assert c.site_of(name) == site


def test_sites_of_one_certificate_and_what_could_not_be_read():
    many = pem("shop.com", *[f"customer{i}.org" for i in range(12)])
    http = client([row(1), row(2), row(3), row(11, "s1")], {"1": pem("shop.com", "www.shop.com", "twin.net", "*.twin.net"), "2": many})
    d = asyncio.run(c.links("www.shop.com", http))
    assert (d["site"], d["certificates_in_log"], d["certificates_read"]) == ("shop.com", 3, 2)  # the draft of certificate 1 is not a fourth one
    assert d["sites"][0] == {"site": "twin.net", "certificates": [1], "only_with_many": False, "on_phishing_list": False}
    assert len(d["sites"]) == 13 and all(s["only_with_many"] for s in d["sites"][1:])
    unread = next(x for x in d["certificates"] if x["id"] == 3)
    assert unread["sites"] is None and unread["names"] is None  # not "no other site"
    assert all(u.startswith("https://crt.sh/") for u in http.asked) and "did not open" in d["notes"][0]


def test_a_certificate_without_names_and_a_long_log():
    d = asyncio.run(c.links("shop.com", client([row(1)], {"1": pem()})))
    assert d["certificates_read"] == 0 and d["sites"] == []
    rows = [row(i, day=f"20{i:02d}-01-01") for i in range(10, 40)] + [{"id": "x"}, None]
    picked = [r["id"] for r in c.choose(rows)]
    assert len(picked) == c.MAX_CERTIFICATES and picked[0] == 39 and picked[-1] == 10


def test_a_phishing_site_is_named(monkeypatch):
    monkeypatch.setattr(c.open_lists, "check", lambda site: {"listed": site == "bad.net"})
    d = asyncio.run(c.links("shop.com", client([row(1)], {"1": pem("shop.com", "a.net", "bad.net")})))
    assert [(s["site"], s["on_phishing_list"]) for s in d["sites"]] == [("bad.net", True), ("a.net", False)]


def test_route_reports_a_silent_log_and_a_switched_off_source(monkeypatch):
    from fastapi.testclient import TestClient

    from app.auth import get_current_user
    from app.main import app

    async def silent(_domain):
        raise httpx.ReadTimeout("x")
    monkeypatch.setattr(c, "links", silent)
    http = TestClient(app)
    app.dependency_overrides[get_current_user] = lambda: {"id": "cert-test", "email": "a@example.test", "role": "investigator", "tenant_id": "default"}
    try:
        r = http.get("/api/v1/osint/certificate-links?q=shop.com")
        assert r.status_code == 502 and "says nothing about the website" in r.json()["detail"]
        assert http.get("/api/v1/osint/certificate-links?q=10.0.0.1").status_code == 422
        monkeypatch.setenv("AMLPRO_OSINT_DISABLED_SOURCES", "crtsh")
        assert http.get("/api/v1/osint/certificate-links?q=shop.com").status_code == 409
    finally:
        app.dependency_overrides.pop(get_current_user)
