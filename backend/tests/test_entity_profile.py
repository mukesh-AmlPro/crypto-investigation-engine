"""Company profile and licence policy. Source answers are TEST FIXTURES in the publishers' real shapes; no network access."""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import entity_profile as ep, licence_policy, open_lists
from app.intel.labels import add_label
from app.main import app

INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
SUPER = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
LEI_A, LEI_B = "549300QHD76EP6ZKTT48", "5493004G3J2SC154DU06"


def _claim(value, rank="normal"):
    return {"rank": rank, "mainsnak": {"datavalue": {"value": value}}}


def _lei(lei, name, category="GENERAL"):
    return {"attributes": {"lei": lei, "entity": {"legalName": {"name": name}, "status": "ACTIVE", "jurisdiction": "US-DE", "category": category,
                                                  "legalAddress": {"country": "US"}, "registeredAs": "1", "creationDate": "2012-05-14T00:00:00Z"},
                           "registration": {"status": "ISSUED", "lastUpdateDate": "2026-02-07T23:51:00Z"}}}


ENTITIES = {"Q1": {"labels": {"en": {"value": "Acme Exchange"}}, "descriptions": {"en": {"value": "exchange"}},
                   "claims": {"P31": [_claim({"id": "Q4830453"})], "P856": [_claim("https://www.metamask.baby")], "P1278": [_claim(LEI_B)], "P5531": [_claim("1234567")],
                              "P571": [_claim({"time": "+2012-06-00T00:00:00Z"})]}},
            "Q2": {"labels": {"en": {"value": "Jane Person"}}, "claims": {"P31": [_claim({"id": "Q5"})]}}}


SUBMISSIONS = {"cik": "1234567", "name": "ACME GLOBAL, INC.", "sicDescription": "Finance Services", "tickers": ["ACM"], "formerNames": [{"name": "OLD ACME"}],
               "filings": {"recent": {"form": ["4", "8-K", "144", "10-K"], "filingDate": ["2026-12-20", "2026-12-10", "2026-12-09", "2026-02-01"],
                                      "accessionNumber": [f"0001234567-26-00000{i}" for i in range(4)]}}}
RELEASES = b"""<?xml version="1.0"?><rss><channel>
<item><title>Jane Person</title><description>&lt;p&gt;SEC v. Jane Person and Acme Exchange, Ltd.&lt;/p&gt;</description><link>https://www.sec.gov/enforcement-litigation/litigation-releases/lr-26501</link><pubDate>Tue, 15 Dec 2026 10:00:00 -0500</pubDate></item>
<item><title>Acme Exchangers</title><description>other</description><link>https://www.sec.gov/enforcement-litigation/litigation-releases/lr-26500</link></item>
<item><title>Acme Exchange</title><description></description><link>https://elsewhere.test/lr-1</link></item></channel></rss>"""


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    ep._cache.clear()
    ep._down_until.clear()
    monkeypatch.setattr(ep, "GDELT_GAP", 0)
    app.dependency_overrides[get_current_user] = lambda: INV


def client(fail=(), calls=None):
    def handler(request):
        host, params = request.url.host, request.url.params
        if calls is not None:
            calls.append((host, dict(params)))
        if host in fail:
            return httpx.Response(429, text="Please limit requests to one every 5 seconds")
        if host == "api.gleif.org":
            if request.url.path.endswith(LEI_B):
                return httpx.Response(200, json={"data": _lei(LEI_B, "ACME GLOBAL, INC.")})
            return httpx.Response(200, json={"meta": {"pagination": {"total": 38}}, "data": [_lei(LEI_A, "ACME, INC."), _lei("X" * 20, "JANE DOE", "SOLE_PROPRIETOR")]})
        if host == "www.wikidata.org":
            if params["action"] == "wbsearchentities":
                return httpx.Response(200, json={"search": [{"id": "Q2"}] if "Jane" in params["search"] else [{"id": "Q1"}, {"id": "Q2"}]})
            return httpx.Response(200, json={"entities": {k: v for k, v in ENTITIES.items() if k in params["ids"].split("|")}})
        if host == "www.consumerfinance.gov":
            if "_suggest_company" in request.url.path:
                return httpx.Response(200, json=["Acme, Inc.", "Acme Bank"])
            assert params["company"] == "Acme, Inc."
            row = {"_source": {"complaint_id": "7", "issue": "Fraud or scam", "product": "P", "sub_product": "Virtual currency", "zip_code": "85233",
                               "tags": "Older American", "company_response": "In progress", "date_received": "2026-12-19T21:58:08.000Z"}}
            return httpx.Response(200, json={"hits": {"total": {"value": 412 if "issue" in params else 10007}, "hits": [row]},
                                             "_meta": {"license": "CC0", "last_updated": "2026-12-22T12:00:00-05:00", "total_record_count": 20022624}})
        if host == "data.sec.gov":
            assert request.url.path == "/submissions/CIK0001234567.json" and "AMLPro" in request.headers["user-agent"]
            return httpx.Response(200, json=SUBMISSIONS)
        if host == "www.sec.gov":
            return httpx.Response(200, content=RELEASES)
        if host == "api.gdeltproject.org":
            a = {"url": "https://news.test/a", "title": "Acme  hack", "seendate": "20261213T030000Z", "domain": "news.test", "language": "English"}
            return httpx.Response(200, json={"articles": [a, {**a, "url": "https://copy.test/a"}, {**a, "url": "javascript:alert(1)", "title": "x"}]})
        return httpx.Response(404)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def build(name="Acme Exchange", **kw):
    return asyncio.run(ep.build(name, "default", client(**kw)))


def test_profile_combines_the_sources_and_links_them_only_by_identifier():
    r = build()
    assert [m["lei"] for m in r["registry"]["data"]["matches"]] == [LEI_B, LEI_A]           # sole proprietor left out
    assert [m["id"] for m in r["facts"]["data"]["matches"]] == ["Q1"]                        # person left out
    assert r["facts"]["data"]["matches"][0]["founded"] == "2012-06-01"
    c = r["complaints"]["data"]
    assert (c["company"], c["total"], c["fraud_or_scam"], c["updated"]) == ("Acme, Inc.", 10007, 412, "2026-12-22")
    assert "zip_code" not in c["recent"][0] and "tags" not in c["recent"][0]
    assert [(a["title"], a["seen"]) for a in r["news"]["data"]["articles"]] == [("Acme hack", "2026-12-13")]
    assert [x["kind"] for x in r["connections"]] == ["same_cik", "same_lei", "listed_website"]


def test_one_failed_source_is_reported_and_not_cached():
    r = build(fail=("api.gdeltproject.org", "www.consumerfinance.gov"))
    assert r["news"]["status"] == r["complaints"]["status"] == "unavailable" and r["news"]["data"] is None
    assert r["registry"]["status"] == "ok"
    calls = []
    assert build(calls=calls)["news"]["status"] == "ok"
    assert "www.wikidata.org" not in {h for h, _ in calls}                                    # answered from memory


def test_news_retries_a_busy_answer_once_and_complaints_link_out_without_repeated_waiting(monkeypatch):
    seen = []

    def busy(request):
        seen.append(request.url.host)
        if request.url.host == "api.gdeltproject.org" and seen.count("api.gdeltproject.org") == 1:
            return httpx.Response(429)
        if request.url.host == "www.consumerfinance.gov":
            raise httpx.ReadTimeout("TEST FIXTURE")
        return httpx.Response(200, json={"articles": []})
    c = httpx.AsyncClient(transport=httpx.MockTransport(busy))

    async def twice():
        first = [await ep._section(k, c, "A&B Coin") for k in ("news", "complaints")]
        return first, await ep._section("complaints", c, "Other Coin")
    (news, complaints), again = asyncio.run(twice())
    assert news["status"] == "ok" and seen.count("api.gdeltproject.org") == 2
    assert complaints["status"] == again["status"] == "unavailable" and again["error"] == "RecentFailure"
    assert seen.count("www.consumerfinance.gov") == 1 and complaints["open_url"].endswith("searchText=A%26B%20Coin")


def test_people_are_refused_before_any_other_source_is_asked():
    calls = []
    with pytest.raises(ep.PersonSearch):
        build("Jane Person", calls=calls)
    assert {h for h, _ in calls} == {"www.wikidata.org"}


@pytest.mark.parametrize("value", ["", "ab", "a@b.com", "+91 98765 43210", "12345", 'x" OR "y', "a" * 81])
def test_personal_identifiers_and_query_syntax_are_refused(value):
    with pytest.raises(ValueError):
        ep.clean_name(value)


def test_own_records_give_counts_without_addresses_and_respect_the_organisation():
    address = "0x" + "ab" * 20
    with connect() as db:
        for tenant, addr in (("default", address), ("other", "0x" + "cd" * 20)):
            add_label(db, network="ethereum", address=addr, label="Zorblax 100% hot wallet", category="exchange", classification="PUBLICLY REPORTED",
                      source="TEST FIXTURE", tenant_id=tenant)
    r = ep.own_records("Zorblax", "default")
    assert [w["wallets"] for w in r["wallets"]] == [1] and address not in str(r)
    assert ep.own_records("Zorblax 100_ hot", "default")["wallets"] == []                     # wildcard characters are literal
    with connect() as db:                 # the UK list does not say whether an entry is a person, so only a count is shown
        for i, kind in enumerate((None, "Individual", "Entity")):
            db.execute("""INSERT INTO sanctions_addresses (id,source,address,address_key,currency_code,networks,entity_name,entity_type,programs,
                          first_version,last_version) VALUES (?,?,?,?,'X','[]',?,?,'[]','v','v')""", (f"z{i}", "TEST", f"k{i}", f"k{i}", "Zorblax Group", kind))
    r = ep.own_records("Zorblax", "default")
    assert len(r["sanctions"]) == 1 and r["sanctions_type_not_recorded"] == 1
    alike = ep.own_records("MetaMask", "default")["phishing_domains"]
    assert alike["count"] > 100 and len(alike["examples"]) == 10


def test_route_validates_audits_and_limits(monkeypatch):
    async def fake(name, tenant, client=None, with_news=True):
        return {"name": name, **{k: {"status": "ok"} for k in ep.SECTIONS}}
    monkeypatch.setattr(ep, "build", fake)
    monkeypatch.setattr(ep, "HOURLY_LIMIT", 1)
    c = TestClient(app)
    assert c.get("/api/v1/osint/entity-profile", params={"q": "a@b.com"}).status_code == 422
    assert c.get("/api/v1/osint/entity-profile", params={"q": " Acme   Exchange "}).json()["name"] == "Acme Exchange"
    assert c.get("/api/v1/osint/entity-profile", params={"q": "Acme"}).status_code == 429


@pytest.mark.parametrize("licence,expected", [
    ("CC0 1.0", "A"), ("CC BY 4.0", "A"), ("MIT", "A"), ("Apache-2.0", "A"), ("BSD-3-Clause", "A"), ("ODC-BY", "A"), ("Open Government Licence v3.0", "A"),
    ("CC BY-SA 4.0", "B"), ("CC BY-ND 4.0", "B"), ("GPL-3.0", "B"), ("AGPL-3.0", "B"), ("LGPL-2.1", "B"), ("ODbL", "B"), ("OpenRAIL", "B"),
    ("CC BY-NC 4.0", "C"), ("CC BY-NC-SA 4.0", "C"), ("Research only", "C"), ("Not stated by the publisher", "C"), ("", "C"), (None, "C"),
    ("Some new licence", "C"), ("MIT, commercial rights pending", "C")])
def test_licence_classes(licence, expected):
    assert licence_policy.classify(licence) == expected


def test_everything_shipped_in_the_repository_is_class_a_or_official():
    with connect() as db:
        rows = licence_policy.bundled(db)
    assert len(rows) >= 10 and {r["class"] for r in rows} <= {"A", "official"}
    assert all(r["url"].startswith("https://") for r in rows), [r["dataset"] for r in rows if not r["url"].startswith("https://")]


def test_register_uses_only_class_a_for_sources_marked_in_use_and_the_admin_sees_it():
    for s in open_lists.register()["sources"]:
        assert s["class"] == "A" if s["state"] in ("in_use", "ready") else s["class"] in ("B", "C"), s["name"]
    app.dependency_overrides[get_current_user] = lambda: SUPER
    from app import central_intel_routes
    central_intel_routes._cache.clear()
    d = TestClient(app).get("/api/v1/admin/central-intel/sources").json()
    assert {x["dataset"]: x["class"] for x in d["datasets"]}["MBAL"] == "C" and len(d["licence_policy"]) == 3 and d["bundled"]


def test_freshness_flags_old_missing_and_failed_updates():
    from datetime import datetime, timedelta, timezone
    now = datetime(2026, 12, 23, tzinfo=timezone.utc)
    with connect() as db:
        licence_policy.freshness(db, now)
        for i, (source, hours, status) in enumerate((("FRESH", 10, "success"), ("OLD", 60, "success"), ("OLD", 1, "failed"), ("NEVER", 1, "failed"))):
            db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,status) VALUES (?,?,'u',?,?)",
                       (f"f{i}", source, (now - timedelta(hours=hours)).isoformat(), status))
        rows = {r["dataset"]: r for r in licence_policy.freshness(db, now)}
        later = licence_policy.freshness(db, now + timedelta(days=400))
    assert [rows[k]["out_of_date"] for k in ("FRESH", "OLD", "NEVER")] == [False, True, True]
    assert rows["OLD"]["last_attempt_failed"] and rows["OLD"]["age_days"] == 2 and rows["NEVER"]["age_days"] is None
    assert all(r["out_of_date"] for r in later)


def test_sec_section_uses_the_recorded_number_and_never_shows_a_persons_name():
    d = build()["filings"]["data"]
    assert (d["company"]["name"], d["company"]["cik"], d["company"]["former_names"]) == ("ACME GLOBAL, INC.", 1234567, ["OLD ACME"])
    assert [f["form"] for f in d["company"]["filings"]] == ["8-K", "10-K"]                       # insider forms left out
    assert d["company"]["filings"][0]["url"].endswith("/1234567/000123456726000001/0001234567-26-000001-index.htm")
    assert d["releases"] == {"checked": 3, "matches": [{"number": "LR-26501", "published": "2026-12-15",
                             "url": "https://www.sec.gov/enforcement-litigation/litigation-releases/lr-26501", "stage": "unclear"}]}
    assert "Jane" not in str(d)


def test_sec_partial_answers_are_marked_and_asked_again():
    d = build(fail=("data.sec.gov",))["filings"]
    assert d["status"] == "ok" and d["data"]["company_failed"] and d["data"]["company"] is None and d["data"]["releases"]["matches"]
    assert build()["filings"]["data"]["company"]                                                 # the partial answer was not kept
    ep._cache.clear()
    r = build(fail=("data.sec.gov", "www.sec.gov"))["filings"]
    assert r["status"] == "unavailable" and r["open_url"].startswith("https://www.sec.gov/edgar/search/")


def test_sec_requests_carry_the_published_contact_when_there_is_one(monkeypatch):
    monkeypatch.setenv("AMLPRO_CONTACT_EMAIL", "contact@example.test")
    assert ep.sec_agent() == "AMLPro contact@example.test"
    monkeypatch.delenv("AMLPRO_CONTACT_EMAIL")
    assert ep.sec_agent() == ep.AGENT


def test_hostile_release_xml_is_refused():
    with pytest.raises(Exception) as err:
        ep.parse_releases(b'<!DOCTYPE x [<!ENTITY a "b">]><rss><item><title>&a;</title></item></rss>', "Acme")
    assert "Entities" in type(err.value).__name__


def test_stored_crypto_complaints_match_whole_names_and_hold_no_consumer_rows():
    import gzip
    import hashlib
    raw = gzip.decompress((open_lists.HERE / "crypto_complaints.json.gz").read_bytes())
    m, data = open_lists.complaints_meta(), open_lists._complaints()
    assert hashlib.sha256(raw).hexdigest() == m["sha256"] and sum(c["total"] for c in data.values()) == m["complaints"] == 23500 and len(data) == m["companies"]
    assert all(set(c) == {"total", "last", "issues", "years"} and c["total"] == sum(c["issues"].values()) == sum(c["years"].values()) for c in data.values())
    top = open_lists.crypto_complaints("coinbase")["companies"][0]
    assert top["company"] == "Coinbase, Inc." and top["total"] == 6713
    assert open_lists.crypto_complaints("coin")["companies"] == [] or all("coin" in c["company"].lower().split() for c in open_lists.crypto_complaints("coin")["companies"])
    assert open_lists.crypto_complaints("Gemini", "Winklevoss Exchange LLC")["companies"][0]["company"] == "Winklevoss Exchange LLC"
    assert open_lists.crypto_complaints("", None)["companies"] == []


def test_stored_complaints_are_part_of_the_profile_when_the_regulator_does_not_answer():
    r = build("Coinbase", fail=("www.consumerfinance.gov",))
    assert r["complaints"]["status"] == "unavailable" and r["crypto_complaints"]["companies"][0]["total"] == 6713


def test_sec_company_index_keeps_companies_and_drops_people():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("build_sec_cases", Path(__file__).parents[2] / "scripts/build_sec_cases.py")
    build_cases = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_cases)
    c = build_cases.companies
    assert c("Jane Roe, John Doe, Jr., Acme Coin, Inc., and Beta Trading LLC, et al.") == ["Acme Coin Inc", "Beta Trading LLC"]
    assert c("John Doe d/b/a Doe Mining LLC (a/k/a Gamma Pool Ltd.)") == ["Doe Mining LLC", "Gamma Pool Ltd"]
    assert c("Jane Roe in the Matter of Delta Bank Corp") == ["Delta Bank Corp"]
    assert c("Jane Roe and John Doe") == c("Unknown Purchasers of Options of Acme Inc") == c("Inc") == []


def test_stored_sec_cases_match_whole_names_and_link_to_the_regulator():
    import gzip
    import hashlib
    raw = gzip.decompress((open_lists.HERE / "sec_company_cases.tsv.gz").read_bytes())
    m = open_lists.sec_meta()
    assert hashlib.sha256(raw).hexdigest() == m["sha256"] and len(open_lists._sec_cases()) == m["releases"] > 4000 and m["since"] == "1995"
    r = open_lists.sec_cases("binance")
    assert r["cases"] and all(x["url"].startswith("https://www.sec.gov/") and x["number"].startswith("LR-") for x in r["cases"])
    assert any("Binance Holdings Limited" in x["companies"] for x in r["cases"])
    assert open_lists.sec_cases("binan")["matched"] == open_lists.sec_cases("", None)["matched"] == 0
    assert build("Ripple")["sec_cases"]["matched"] >= 2


def test_the_profile_does_not_wait_for_news_and_news_refuses_people(monkeypatch):
    calls = []
    monkeypatch.setattr(ep, "_client", lambda: client(calls=calls))
    monkeypatch.setattr(ep, "HOURLY_LIMIT", 2)
    c = TestClient(app)
    r = c.get("/api/v1/osint/entity-profile", params={"q": "Acme Exchange"}).json()
    assert r["news"]["status"] == "loading" and "api.gdeltproject.org" not in {h for h, _ in calls}
    n = c.get("/api/v1/osint/entity-profile/news", params={"q": "Acme Exchange"}).json()
    assert n["status"] == "ok" and n["data"]["articles"][0]["title"] == "Acme hack"
    calls.clear()
    assert c.get("/api/v1/osint/entity-profile/news", params={"q": "Jane Person"}).status_code == 422
    assert "api.gdeltproject.org" not in {h for h, _ in calls}
    assert c.get("/api/v1/osint/entity-profile/news", params={"q": "a@b.com"}).status_code == 422
    c.get("/api/v1/osint/entity-profile/news", params={"q": "Acme Exchange"})
    assert c.get("/api/v1/osint/entity-profile/news", params={"q": "Acme Exchange"}).status_code == 429


def test_a_brand_finds_the_records_kept_under_its_legal_names():
    r = build("Binance")
    assert "BAM Management US Holdings Inc." in [c["company"] for c in r["crypto_complaints"]["companies"]]
    link = next(c for c in r["connections"] if c["kind"] == "known_name")
    assert "BAM Trading Services Inc" in link["text"] and link["url"].startswith("https://www.sec.gov/")
    assert build("Kraken")["sec_cases"]["matched"] >= 3
    assert open_lists.crypto_complaints("Crypto.com", *open_lists.known_names("crypto.com")["legal"])["companies"][0]["company"] == "Foris DAX, Inc."


def test_known_names_need_the_full_brand_a_source_and_a_stored_record():
    for other in ("Bin", "Binance Kitchen Supplies", "Cash", "", "Gemini"):
        assert open_lists.known_names(other) is None
    for n in open_lists._company_names()["names"]:
        assert n["url"].startswith("https://") and n["source"] and n["relation"]
        assert all(open_lists.crypto_complaints(x)["companies"] or open_lists.sec_cases(x)["matched"] for x in n["legal"]), n["brand"]
