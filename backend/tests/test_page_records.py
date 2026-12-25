"""S10.11.03, S10.15.06: marks that recorded websites share, and known faults in their libraries. TEST FIXTURE recordings."""
import asyncio
import base64
import json

import httpx
import pytest

from app import library_advisories as la, page_records as pr
from app.db import connect
from app.intel.asset_registry import issuer_asset_records
from test_case_bundle import ADDR, MATE, OWNER, _as, client  # noqa: F401

EVM = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"
USDT = next(r["identifier"] for r in issuer_asset_records() if r["network"] == "ethereum" and r["symbol"] == "USDT")
KIT = "function drain(){var a=1;}\n" * 20
PAGE = "<html><body>" + "<div><p>x</p><span>y</span></div>" * 15 + "{}</body></html>"


def har(host, *scripts, html=None, title="", page="page_1", b64=False):
    def entry(url, mime, text):
        content = {"mimeType": mime, "size": 1, **({} if text is None else {"text": base64.b64encode(text.encode()).decode(), "encoding": "base64"} if b64 else {"text": text})}
        return {"pageref": page, "startedDateTime": "2026-01-01T00:00:00.000Z", "request": {"url": url, "cookies": [{"name": "s", "value": "SECRET-COOKIE"}]}, "response": {"status": 200, "content": content}}
    return {"log": {"version": "1.2", "creator": {}, "pages": [], "comment": "x" * 4100,  # real recordings start with headers; the upload check looks at the first 4096 bytes
                     "entries": [entry(f"https://{host}/?token=SECRET-QUERY", "text/html; charset=utf-8", html if html is not None else PAGE.format(title))] + [entry(u if "//" in u else f"https://{host}{u}", "application/javascript", t) for u, t in scripts]}}


def one(*args, **kwargs):
    sites = pr.read_har(json.dumps(har(*args, **kwargs)).encode())
    assert len(sites) == 1
    return sites[0]


def kinds(site):
    return sorted({k for k, _ in site["marks"]})


def test_marks_of_a_recording():
    s = one("www.fake.example", ("/js/app.9f.js", KIT + f"var w='{EVM}';fbq('init','123456789012')"), ("/a.js", "x"), ("/b.js", None), html=PAGE.format(f"{ADDR} https://t.me/Fake_Help gtag('G-ABCDEFGH12')"))
    assert s["site"] == "fake.example" and kinds(s) == ["address", "analytics id", "contact id", "page skeleton", "script"] and s["without_content"] == 1
    assert {v for k, v in s["marks"] if k == "address"} == {EVM, ADDR} and ("contact id", "t.me/fake_help") in s["marks"] and [n for (k, _), n in s["marks"].items() if k == "script"] == ["app.9f.js"]
    assert "SECRET" not in repr(s)
    assert one("fake.example", ("/k.js", KIT), b64=True)["marks"] == one("fake.example", ("/k.js", KIT))["marks"]


def test_text_and_names_do_not_change_the_skeleton_and_small_pages_have_none():
    assert pr.skeleton(PAGE.format("one")) == pr.skeleton(PAGE.format("two").replace("<p>", "<p class='z'>")) != pr.skeleton(PAGE.format("<table></table>"))
    assert pr.skeleton("<html><body><p>x</p></body></html>") is None


@pytest.mark.parametrize("url, body, expected", [
    ("https://a.example/js/jquery-3.4.1.min.js", "", ("jquery", "3.4.1")), ("https://cdn.jsdelivr.net/npm/vue@2.6.14/dist/vue.min.js", "", ("vue", "2.6.14")), ("https://cdnjs.cloudflare.com/ajax/libs/lodash.js/4.17.4/lodash.min.js", "", ("lodash", None)),
    ("https://ajax.googleapis.com/ajax/libs/jquery/1.12.4/jquery.min.js", "", ("jquery", "1.12.4")), ("https://a.example/x.js", "/*! jQuery v3.5.0 | (c) JS Foundation */", ("jquery", "3.5.0")), ("https://a.example/wp-includes/js/jquery/jquery.min.js?ver=3.7.1", "", ("jquery", "3.7.1")),
    ("https://a.example/js/jquery.min.js?ver=99", "", ("jquery", None)), ("https://a.example/js/jquery.min.js", "", ("jquery", None)), ("https://a.example/js/drain-3.4.1.js", KIT, None), ("https://a.example/jquery/3.4.1/evil.js", KIT, None)])
def test_a_library_is_named_and_its_version_never_guessed(url, body, expected):
    assert pr.library(url, body) == expected


@pytest.mark.parametrize("data", [b"", b"[]", b"{}", b'{"log":{}}', b'{"log":{"entries":"x"}}', b"\xff\xfe", b'{"messages":[]}'])
def test_other_files_are_no_recording(data):
    assert pr.read_har(data) is None


def test_odd_entries_are_harmless():
    odd = {"log": {"entries": [None, {"request": None}, {"request": {"url": 5}, "response": None}, {"request": {"url": "https://x.example/"}, "response": {"status": 200, "content": {"mimeType": "text/html", "text": "%%%", "encoding": "base64"}}}]}}
    assert pr.read_har(json.dumps(odd).encode())[0]["without_content"] == 1


@pytest.mark.parametrize("host, expected", [("a.b.fake.example", "fake.example"), ("shop.fake.co.uk", "fake.co.uk"), ("one.pages.dev", "one.pages.dev")])
def test_sites_of_one_owner_count_once(host, expected):
    assert pr.base(host) == expected


def case(api, title, **recordings):
    cid = api.post("/api/v1/cases", json={"title": title}).json()["id"]
    for name, data in recordings.items():
        r = api.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": (name + ".json", json.dumps(data).encode())})
        assert r.status_code == 201, r.text
    return cid


def marks(api, cid):
    r = api.get(f"/api/v1/cases/{cid}/kit-marks")
    assert r.status_code == 200, r.text
    return r.json()


def test_sites_that_share_marks_across_cases(client):  # noqa: F811
    a = case(client, "Victim A", rec=har("fake-one.example", ("/js/app.js", KIT + EVM), ("/js/jquery-3.4.1.min.js", "/*! jQuery v3.4.1 */" + KIT), ("https://cdn.tawk.to/x.js", KIT), title=USDT), chat={"messages": []})
    b = case(client, "Victim B", rec=har("fake-two.example", ("/assets/main.js", KIT + EVM), ("/js/jquery-3.4.1.min.js", "/*! jQuery v3.4.1 */" + KIT), ("https://cdn.tawk.to/x.js", KIT), title=USDT), same=har("www.fake-one.example", ("/js/app.js", KIT + EVM)))
    case(client, "Other", rec=har("honest.example", ("/js/own.js", KIT + "var other=1;"), html=PAGE.format("<table></table>")))
    client.post(f"/api/v1/cases/{b}/links", json={"kind": "wallet", "network": "ethereum", "reference": EVM})
    d = marks(client, a)
    assert sorted(m["kind"] for m in d["marks"]) == ["address", "page skeleton", "script"] and d["pairs"] == [{"sites": ["fake-one.example", "fake-two.example"], "marks": 3}]
    script = next(m for m in d["marks"] if m["kind"] == "script")
    assert script["names"] == ["app.js", "main.js"] and {s["case"] for s in script["sites"]} == {"Victim A", "Victim B"} and script["site_count"] == 2
    assert [c["title"] for c in next(m for m in d["marks"] if m["kind"] == "address")["recorded_in_cases"]] == ["Victim B"] and d["services_left_out"] == [{"value": USDT.lower(), "why": "USDT token"}]
    assert d["sites_compared"] == 3 and d["other_files"] == 1 and d["sites"][0]["left_out"] == 2 and "does not show that one person" in d["notes"][0]
    with connect() as db:
        read = [json.loads(r[0]) for r in db.execute("SELECT details_json FROM audit_log WHERE action='evidence.recordings_read'")]
    assert {r["case_id"] for r in read} >= {a, b} and all(r["asked_from"] == a for r in read)


def test_one_site_alone_shares_nothing_and_no_recording_is_said(client):  # noqa: F811
    d = marks(client, case(client, "Alone", rec=har("fake-one.example", ("/js/app.js", KIT)), again=har("m.fake-one.example", ("/js/app.js", KIT))))
    assert d["marks"] == [] and len(d["sites"]) == 2
    assert marks(client, case(client, "Empty"))["sites"] == []


def test_a_colleague_without_access_sees_nothing_of_the_other_case(client, monkeypatch):  # noqa: F811
    a = case(client, "Mine", rec=har("fake-one.example", ("/js/app.js", KIT)))
    _as(monkeypatch, MATE)
    assert client.get(f"/api/v1/cases/{a}/kit-marks").status_code in (403, 404) and client.get(f"/api/v1/cases/{a}/page-libraries").status_code in (403, 404)
    b = case(client, "Theirs", rec=har("fake-two.example", ("/js/app.js", KIT)))
    d = marks(client, b)
    assert d["marks"] == [] and "fake-one" not in json.dumps(d)
    _as(monkeypatch, OWNER)


def test_files_above_the_limits_and_damaged_files_are_named(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pr, "MAX_FILES", 1)
    a = case(client, "Many", one=har("fake-one.example", ("/js/app.js", KIT)), two=har("fake-two.example", ("/js/app.js", KIT + " ")))
    assert [p["reason"] for p in marks(client, a)["not_read"]] == ["above the limit of one comparison"]
    monkeypatch.setattr(pr, "MAX_FILES", 9)
    pr._READ.clear()
    monkeypatch.setattr(pr, "_read_and_verify", lambda row: (None, {"status": "hash_mismatch"}))
    d = marks(client, a)
    assert d["sites"] == [] and [p["reason"] for p in d["not_read"]] == ["not read: hash mismatch"] * 2


# ---------------------------------------------------------------- libraries
VULN = {"id": "GHSA-aaaa-bbbb-cccc", "aliases": ["BIT-x", "CVE-2020-11022"], "summary": "Potential XSS", "published": "2020-04-29T00:00:00Z", "database_specific": {"severity": "MODERATE"},
        "affected": [{"package": {"name": "jquery", "ecosystem": "npm"}, "ranges": [{"events": [{"introduced": "1.12.0"}, {"fixed": "3.5.0"}]}]}, {"package": {"name": "jquery-rails", "ecosystem": "RubyGems"}, "ranges": [{"events": [{"fixed": "4.4.0"}]}]}]}


def looked_up(reply, rows):
    sent = []

    def answer(request):
        sent.append(json.loads(request.content))
        return reply(sent[-1])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as c:
            await la.check(rows, c)
    asyncio.run(go())
    return sent


def test_only_the_name_and_version_are_sent_and_faults_are_facts():
    rows = [{"library": "jquery", "version": "3.4.1", "sites": ["fake-one.example"]}, {"library": "vue", "version": None, "sites": []}]
    sent = looked_up(lambda q: httpx.Response(200, json={"vulns": [VULN, {**VULN, "id": "GHSA-w", "withdrawn": "2021"}, {"id": "<img>"}]}), rows)
    assert sent == [{"package": {"name": "jquery", "ecosystem": "npm"}, "version": "3.4.1"}]
    assert rows[0]["faults"] == [{"id": "GHSA-aaaa-bbbb-cccc", "cve": ["CVE-2020-11022"], "summary": "Potential XSS", "severity": "moderate", "published": "2020-04-29", "fixed_in": ["3.5.0"]}] and rows[1]["state"] == "no version stated" and rows[1]["faults"] is None


@pytest.mark.parametrize("reply", [httpx.Response(500), httpx.Response(429), httpx.Response(200, text="<html>"), httpx.Response(200, json=[1])])
def test_a_source_that_does_not_answer_is_not_a_clean_result(reply):
    rows = [{"library": "jquery", "version": "3.4.1", "sites": []}]
    looked_up(lambda q: reply, rows)
    assert rows[0]["state"] == "not reachable" and rows[0]["faults"] is None


def test_the_library_route_asks_only_when_told(client, monkeypatch):  # noqa: F811
    asked = []

    async def check(rows, client=None):
        asked.append([(r["library"], r["version"]) for r in rows])
        for r in rows:
            r.update(state="checked", faults=[], faults_total=0, more=False)
    monkeypatch.setattr(la, "check", check)
    a = case(client, "Libraries", rec=har("fake-one.example", ("/js/jquery-3.4.1.min.js", None), ("/js/vue.js", KIT)))
    case(client, "Elsewhere", rec=har("fake-two.example", ("/js/lodash-4.0.0.js", KIT)))
    url = f"/api/v1/cases/{a}/page-libraries"
    d = client.get(url).json()
    assert [(x["library"], x["version"], x["sites"]) for x in d["libraries"]] == [("jquery", "3.4.1", ["fake-one.example"]), ("vue", None, ["fake-one.example"])] and asked == [] and d["looked_up"] is False
    d = client.get(url + "?look_up=true").json()
    assert asked == [[("jquery", "3.4.1"), ("vue", None)]] and "does not show who runs the site" in d["notes"][0]
    monkeypatch.setattr(la, "HOURLY", 1)
    assert client.get(url + "?look_up=true").status_code == 429
    monkeypatch.setattr(la, "HOURLY", 9)
    monkeypatch.setenv("AMLPRO_OSINT_DISABLED_SOURCES", "osv")
    assert client.get(url + "?look_up=true").status_code == 503
