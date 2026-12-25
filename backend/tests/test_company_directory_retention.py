"""S7.22.02, S7.22.05, S10.6, S10.6.03, S1.14, S12.17.03. TEST FIXTURE records; no request leaves the machine."""
import json
import re
import sqlite3
from datetime import date, timedelta

import pytest

from app.auth import require_recent_authentication
from app.db import connect
from app.evidence_vault import vault_root
from app.intel import directory, legal_stage
from app.intel.entity_profile import parse_gdelt, parse_releases
from app.main import app
from test_case_bundle import MATE, OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, STRANGER, be

LEGAL = {"company": "Fixture Exchange Ltd", "kind": "legal", "stage": "charge", "source": "Fixture court", "source_url": "https://example.org/case/1", "published_on": "2025-01-01", "observed_on": "2025-01-02", "summary": "A complaint was filed."}
POLICY = {"company": "fixture  exchange ltd", "kind": "policy", "topic": "sanctions", "says": "says_yes", "source": "Its website", "source_url": "https://example.org/aml", "observed_on": "2025-01-02", "summary": "The page says that customers are screened."}


@pytest.mark.parametrize("text,want", [
    ("Founder pleads guilty to money laundering", "conviction"), ("Exchange convicted of fraud", "conviction"), ("Acme settles SEC charges", "settlement"), ("Acme agrees to pay $50 million", "settlement"),
    ("SEC charges Acme with fraud", "charge"), ("Acme sued by customers", "charge"), ("CEO pleads not guilty", "charge"), ("Acme accused of fraud", "allegation"), ("Police investigate alleged scam at Acme", "allegation"),
    ("Judge dismisses lawsuit against Acme", "cleared"), ("Acme acquitted", "cleared"), ("Conviction of Acme founder overturned", "unclear"), ("Acme denies settlement with SEC", "unclear"), ("Acme could be convicted", "unclear"),
    ("Acme not convicted", "unclear"), ("Was Acme convicted?", "unclear"), ("Acme charges fees on withdrawals", "unclear"), ("Acme adds a settlement layer", "unclear"), ("Acme hacked", "unclear"), ("", "unclear"), (None, "unclear")])
def test_stages_are_kept_apart(text, want):
    assert legal_stage.stage(text) == want


def test_headlines_and_releases_carry_the_stage_without_the_title():
    a = parse_gdelt({"articles": [{"url": "https://n.test/1", "title": "Acme settles lawsuit", "seendate": "20260101T000000Z"}]})
    assert a[0]["stage"] == "settlement"
    xml = b"<rss><channel><item><title>Jane Doe and Acme</title><link>https://www.sec.gov/x/lr-12345</link><pubDate>Mon, 05 Jan 2026 10:00:00 GMT</pubDate><description>The SEC charged with fraud Acme and Jane Doe</description></item></channel></rss>"
    r = parse_releases(xml, "Acme")["matches"][0]
    assert r["stage"] == "charge" and "Jane" not in str(r)


def test_every_directory_entry_has_source_date_and_no_invented_licence():
    items = directory.entries()
    assert {"Binance", "Bitfinex", "Uniswap", "Tornado Cash", "Kraken"} <= {i["name"] for i in items}
    for i in items:
        assert i["licence_status"] == "not known" and i["sources"]
        assert len({s["url"] for s in i["sources"]}) == len(i["sources"]) <= 40
        for s in i["sources"]:
            assert s["url"].startswith("https://") and re.fullmatch(r"\d{4}-\d\d-\d\d", s["date"]) and s["date_means"] and s["name"]
        assert (i["court_release_count"] is None) == (i["legal"] is None)      # not looked up is not "none"
        assert all(c["date"] and "read the release" in c["stage"] for c in i["court_releases"])
    assert not re.search(r"0x[0-9a-fA-F]{40}", json.dumps(items))               # wallets are counted, not listed


def test_references_are_dated_and_no_filing_is_a_finding():
    items = directory.official()
    assert [i["date"] for i in items] == sorted((i["date"] for i in items), reverse=True) and len(items) >= 10
    for i in items:
        assert re.fullmatch(r"\d{4}-\d\d-\d\d", i["date"]) and i["url"].startswith("https://") and ("Not a finding" in i["stage"] or "Not a court decision" in i["stage"])


def test_directory_api(client):  # noqa: F811
    be(OWNER)
    d = client.get("/api/v1/intel/directory", params={"q": "bam trading"}).json()
    assert [i["name"] for i in d["items"]] == ["Binance"] and d["total"] > 100
    assert {i["kind"] for i in client.get("/api/v1/intel/directory?kind=defi").json()["items"]} == {"defi"}
    none = client.get("/api/v1/intel/directory?q=nosuchname").json()
    assert none["items"] == [] and "says nothing about it" in none["note"]
    assert client.get("/api/v1/intel/directory?kind=bank").status_code == 422
    r = client.get("/api/v1/intel/regulatory-references?q=Kraken").json()
    assert r["sec"]["cases"] and "Payward Ventures Inc" in r["sec"]["legal_names_used"] and all(c["published"] and c["url"].startswith("https://www.sec.gov/") for c in r["sec"]["cases"])
    everything = client.get("/api/v1/intel/regulatory-references").json()
    assert everything["sec"] is None and len(everything["items"]) >= 10 and everything["sec_list"]["updated"]


def new_case(api):
    be(OWNER)
    cid = api.post("/api/v1/cases", json={"title": "Company case"}).json()["id"]
    return cid, f"/api/v1/cases/{cid}/company-records"


def test_company_records_stay_apart_and_keep_their_history(client):  # noqa: F811
    cid, url = new_case(client)
    for stage in ("allegation", "charge", "settlement", "conviction", "cleared"):
        assert client.post(url, json={**LEGAL, "stage": stage}).status_code == 201
    d = client.post(url, json=POLICY).json()
    assert len(d["companies"]) == 1 and d["verified_by_amlpro"] is False                    # one company in two spellings
    c = d["companies"][0]
    assert all(len(v) == 1 for v in c["legal"].values()) and len(c["policy"]["sanctions"]) == 1 and c["policy"]["travel_rule"] == []
    old = c["legal"]["charge"][0]
    fix = {**LEGAL, "stage": "settlement", "correction_of": old["id"], "correction_reason": "It was settled"}
    d = client.post(url, json=fix).json()["companies"][0]
    assert d["legal"]["charge"] == [] and len(d["legal"]["settlement"]) == 2 and [x["id"] for x in d["corrected"]] == [old["id"]]
    assert client.post(url, json=fix).status_code == 409
    other = d["legal"]["allegation"][0]["id"]
    assert client.post(url, json={**fix, "correction_of": other, "company": "Another Ltd"}).status_code == 422
    assert client.post(new_case(client)[1], json=fix).status_code == 404                    # an entry of another case
    with connect() as db:
        for sql in ("DELETE FROM case_company_records", "UPDATE case_company_records SET author='x'"):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(sql)
    assert any(ev["event_type"] == "company_record_corrected" for ev in client.get(f"/api/v1/cases/{cid}").json()["events"])
    assert client.patch(f"/api/v1/cases/{cid}/status", json={"status": "closed"}).status_code in (200, 404, 405, 409, 422)


@pytest.mark.parametrize("change", [{"stage": None}, {"stage": "guilty"}, {"stage": "unclear"}, {"topic": "kyc"}, {"published_on": None}, {"published_on": "2025-02-01"}, {"observed_on": (date.today() + timedelta(days=3)).isoformat()},
                                    {"source_url": "http://example.org/a"}, {"source_url": "https://localhost/a"}, {"source_url": "javascript:alert(1)"}, {"source_url": "https://example.org/a?token=x"}, {"summary": " "}, {"licence": "yes"},
                                    {"correction_reason": "no target"}, {**POLICY, "says": None}, {**POLICY, "stage": "charge"}])
def test_bad_company_records_are_refused(client, change):  # noqa: F811
    assert client.post(new_case(client)[1], json={**LEGAL, **change}).status_code == 422


def test_company_records_belong_to_the_case(client):  # noqa: F811
    cid, url = new_case(client)
    with connect() as db:
        db.execute("UPDATE cases SET status='closed' WHERE id=?", (cid,))
    assert client.post(url, json=LEGAL).status_code == 409 and client.get(url).status_code == 200
    for user in (STRANGER, OUTSIDER):
        be(user)
        assert client.get(url).status_code in (403, 404) and client.post(url, json=LEGAL).status_code in (403, 404)


RETENTION = "/api/v1/admin/evidence-retention"


@pytest.fixture()
def files(client):  # noqa: F811
    from app.evidence_vault import initialize_vault_store
    initialize_vault_store()
    cid, _ = new_case(client)
    out = {}
    for name in ("due", "hold", "retained", "deleted"):
        out[name] = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": (f"{name}.txt", name.encode() * 5, "text/plain")}, data={"label": name}).json()["id"]
    with connect() as db:
        db.execute("UPDATE evidence_files SET retention_until='2020-01-01T00:00:00+00:00' WHERE id IN (?,?,?)", (out["due"], out["hold"], out["deleted"]))
        db.execute("UPDATE evidence_files SET legal_hold=1 WHERE id=?", (out["hold"],))
    app.dependency_overrides[require_recent_authentication] = lambda: True
    be(ADMIN)
    assert client.delete(f"/api/v1/cases/{cid}/evidence/files/{out['deleted']}").status_code == 200
    yield client, cid, out
    app.dependency_overrides.pop(require_recent_authentication, None)


def test_the_retention_list_says_what_the_delete_route_does(files):
    api, cid, ids = files
    for state, code in (("retained", 409), ("hold", 409), ("deleted", 410), ("due", 200)):
        d = api.get(RETENTION, params={"state": state}).json()
        assert [i["id"] for i in d["items"]] == [ids[state]] and d["counts"][state] == 1 and "storage_key" not in d["items"][0]
        assert api.delete(f"/api/v1/cases/{cid}/evidence/files/{ids[state]}").status_code == code
    d = api.get(RETENTION, params={"state": "deleted"}).json()
    assert d["counts"] == {"due": 0, "hold": 1, "retained": 1, "deleted": 2} and all(i["sha256"] and i["deleted_by"] == ADMIN["email"] for i in d["items"])
    assert len(list(vault_root().rglob("*.enc"))) == 2


def test_a_hold_on_the_case_is_shown_as_a_hold(files):
    api, cid, ids = files
    with connect() as db:
        db.execute("UPDATE cases SET legal_hold=1 WHERE id=?", (cid,))
    d = api.get(RETENTION).json()
    assert d["items"] == [] and d["counts"]["hold"] == 3
    refused = api.delete(f"/api/v1/cases/{cid}/evidence/files/{ids['due']}")
    assert refused.status_code == 409 and "whole case" in refused.json()["detail"]
    with connect() as db:
        db.execute("UPDATE cases SET legal_hold=0 WHERE id=?", (cid,))
    assert api.delete(f"/api/v1/cases/{cid}/evidence/files/{ids['due']}").status_code == 200


def test_the_retention_list_is_for_the_own_super_admin_and_changes_nothing(files):
    api, cid, ids = files
    with connect() as db:
        before = db.execute("SELECT COUNT(*), MAX(deleted_at) FROM evidence_files").fetchone()[:]
    for state in ("due", "hold", "retained", "deleted"):
        api.get(RETENTION, params={"state": state})
    assert api.get(RETENTION, params={"state": "all"}).status_code == 422
    for user in (OWNER, MATE):
        be(user)
        assert api.get(RETENTION).status_code == 403
    be(OUTSIDER)
    assert sum(api.get(RETENTION).json()["counts"].values()) == 0
    with connect() as db:
        assert db.execute("SELECT COUNT(*), MAX(deleted_at) FROM evidence_files").fetchone()[:] == before


def test_kyt_address_leads_to_the_product_page(client):  # noqa: F811
    r = client.get("/kyt", follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == "/products/risk" and client.get("/kyt").status_code == 200


def test_the_safety_portal_says_what_needs_an_account(client):  # noqa: F811
    page = client.get("/dashboard/public-safety.html").text
    cards = re.findall(r'<article class="card"><span class="tag( open)?">(Sign-in needed|No sign-in)</span><h3>([^<]+)</h3>(.*?)</article>', page)
    for word in ("Wallet", "Transaction", "Token", "Website", "Approvals", "Preview", "Trace", "Watch", "Report"):
        assert any(c[2].startswith(word) for c in cards), word
    for _, tag, title, body in cards:
        for target in re.findall(r'href="([^"]+)"', body):
            assert target.startswith("/dashboard/#") == (tag == "Sign-in needed"), title
            if tag == "No sign-in":
                assert client.get(target).status_code == 200, target
