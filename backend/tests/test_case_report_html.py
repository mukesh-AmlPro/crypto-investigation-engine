"""S8.9.01: the case report as one searchable HTML file."""
import base64
import hashlib
import re

from test_case_bundle import ADDR, TX, _as, _case, client  # noqa: F401

BAD = '"><img src=x onerror=alert(1)><script>alert(2)</script>'


def _report(api, cid):
    r = api.get(f"/api/v1/cases/{cid}/report?format=html")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/html") and "attachment" in r.headers["content-disposition"]
    return r.text


def test_holds_the_case_and_loads_nothing(client):  # noqa: F811
    cid = _case(client)
    page = _report(client, cid)
    for wanted in (cid, ADDR, TX, "b" * 64, "Watch it", "BTC", "<svg", "Confidence and limitations"):
        assert wanted in page, wanted
    assert "PRIVATE-NOTE" not in page and "SECRET" not in page
    assert client.get(f"/api/v1/cases/{cid}/report?format=json").json()["content_sha256"] in page
    # The only addresses in it are explorer links; no image, style, script or font comes from elsewhere.
    assert re.findall(r'(?:src|srcset)="?http|url\(|@import|<link|<iframe|<img', page) == []
    assert set(re.findall(r'href="(https://[^/"]+)', page)) <= {"https://mempool.space", "https://blockstream.info"}


def test_its_policy_allows_only_its_own_script(client):  # noqa: F811
    page = _report(client, _case(client))
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    assert len(scripts) == 1
    assert "sha256-" + base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode() in page
    assert "default-src 'none'" in page and "connect-src" not in page


def test_case_text_is_escaped(client):  # noqa: F811
    cid = _case(client, title="Case " + BAD)
    client.post(f"/api/v1/cases/{cid}/findings", json={"kind": "hypothesis", "body": BAD})
    client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "bitcoin", "reference": "c" * 64, "note": BAD})
    page = _report(client, cid)
    assert "<img src=x" not in page and page.count("<script>") == 1 and page.count("&lt;img src=x") >= 2


def test_same_access_as_the_other_formats(client, monkeypatch):  # noqa: F811
    from test_case_bundle import MATE
    cid = _case(client)
    _as(monkeypatch, MATE)
    assert client.get(f"/api/v1/cases/{cid}/report?format=html").status_code == 404
    monkeypatch.delenv("AMLPRO_TEST_ALLOW_FREE_DOWNLOADS")
    assert client.get(f"/api/v1/cases/{cid}/report?format=html").status_code == 402
