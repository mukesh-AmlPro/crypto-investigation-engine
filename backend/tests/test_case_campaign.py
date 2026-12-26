"""S8.11.01: cases connected by a record in common. TEST FIXTURE cases."""
import pytest

from app import case_campaign
from app.db import connect
from test_case_bundle import ADDR, MATE, OWNER, TX, _as, client  # noqa: F401

OTHER = "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"


def case(api, title, *, wallets=(), txs=(), subject=None, sites=(), losses=()):
    cid = api.post("/api/v1/cases", json={"title": title, **({"network": "bitcoin", "subject_address": subject} if subject else {})}).json()["id"]
    for kind, refs in (("wallet", wallets), ("transaction", txs)):
        for ref in refs:
            assert api.post(f"/api/v1/cases/{cid}/links", json={"kind": kind, "network": "bitcoin", "reference": ref}).status_code == 201
    for site in sites:
        assert api.post(f"/api/v1/cases/{cid}/evidence", json={"evidence_type": "URL", "label": "site", "reference": site, "created_by": "x"}).status_code in (200, 201)
    for loss in losses:
        r = api.post(f"/api/v1/cases/{cid}/losses", json={"occurred_on": "2026-01-01", "asset": "BTC", "network": "bitcoin", "basis": "confirmed", **loss})
        assert r.status_code in (200, 201), r.text
    return cid


def get(api, cid):
    r = api.get(f"/api/v1/cases/{cid}/campaign")
    assert r.status_code == 200, r.text
    return r.json()


def test_direct_and_indirect_connections_with_losses_counted_once(client):  # noqa: F811
    a = case(client, "Victim A", subject=ADDR, losses=[{"tx_hash": TX, "amount": "1.5"}])
    b = case(client, "Victim B", wallets=[ADDR], sites=["https://www.Fake-Exchange.example/login"], losses=[{"tx_hash": TX, "amount": "1.5"}, {"amount": "0.5", "basis": "estimated", "basis_note": "client estimate"}])
    c = case(client, "Victim C", sites=["fake-exchange.example"])
    alone = case(client, "Unrelated", wallets=[OTHER])
    d = get(client, a)
    assert [(x["id"], x["steps"]) for x in d["cases"]] == [(a, 0), (b, 1), (c, 2)] and d["cases_compared"] == 4
    kinds = {s["kind"]: s for s in d["shared"]}
    assert kinds["website"]["value"] == "fake-exchange.example" and set(kinds) == {"wallet", "website", "transaction"}
    assert {x["id"]: x["recorded_as"] for x in kinds["wallet"]["cases"]} == {a: ["subject wallet"], b: ["linked wallet"]}
    assert d["losses"] == [{"asset": "BTC", "confirmed": "1.5", "estimated": "0.5", "entries": 2, "without_amount": 0, "cases": 2}]
    lonely = get(client, alone)
    assert lonely["case_count"] == 1 and lonely["shared"] == [] and lonely["losses"] == []


def test_services_and_platforms_connect_nothing(client, monkeypatch):  # noqa: F811
    a = case(client, "Case A", wallets=[ADDR], sites=["https://t.me/scam", "https://fraud.github.io/"])
    case(client, "Case B", wallets=[ADDR], sites=["t.me/other"])
    b = case(client, "Case C", sites=["fraud.github.io"])
    monkeypatch.setattr(case_campaign, "labels_for", lambda db, n, addresses, t: {x: [{"category": "exchange", "label": "TEST exchange"}] for x in addresses})
    d = get(client, a)
    assert [x["id"] for x in d["cases"]] == [a, b] and {s["value"]: s["service"] for s in d["services"]} == {ADDR: "TEST exchange", "t.me": "a site with pages of many people"}


def test_cases_of_others_are_not_mentioned(client, monkeypatch):  # noqa: F811
    mine = case(client, "Mine", wallets=[ADDR])
    _as(monkeypatch, MATE)
    theirs = case(client, "Theirs", wallets=[ADDR])
    assert client.get(f"/api/v1/cases/{mine}/campaign").status_code == 404
    d = get(client, theirs)
    assert d["cases_compared"] == 1 and mine not in str(d) and "Mine" not in str(d) and d["shared"] == []
    _as(monkeypatch, OWNER)
    client.post(f"/api/v1/cases/{mine}/members", json={"email": MATE["email"], "access": "viewer"})
    _as(monkeypatch, MATE)
    assert [x["id"] for x in get(client, theirs)["cases"]] == [theirs, mine]


def test_a_limit_is_said_and_the_open_case_is_always_read(client, monkeypatch):  # noqa: F811
    old = case(client, "Old", wallets=[ADDR])
    case(client, "New", wallets=[ADDR])
    monkeypatch.setattr(case_campaign, "MAX_CASES", 1)
    d = get(client, old)
    assert d["partial"] and d["cases_compared"] == 2 and d["case_count"] == 2


@pytest.mark.parametrize("text,host", [("https://www.A-b.co.uk:8080/x?y=1", "a-b.co.uk"), ("a.example", "a.example"), ("see the site", None), ("", None), ("http://[::1", None),
                                       ("javascript:alert(1)", None), ("127.0.0.1", None)])
def test_hosts(text, host):
    assert case_campaign._host(text) == host


def test_saved_investigations_count(client):  # noqa: F811
    a = case(client, "Case A", wallets=[OTHER])
    b = case(client, "Case B")
    inv = client.post("/api/v1/workspace/investigations", json={"title": "Trace", "network": "bitcoin", "address": ADDR, "snapshot": {}, "graph": {"nodes": [{"address": OTHER}]}}).json()
    client.post(f"/api/v1/cases/{b}/links", json={"kind": "investigation", "reference": inv["id"]})
    d = get(client, a)
    assert d["case_count"] == 2
    assert {tuple(x["recorded_as"]) for x in d["shared"][0]["cases"]} == {("linked wallet",), ("saved investigation",)}
    with connect() as db:
        assert case_campaign._losses(db, set()) == []


def test_facts_in_common_and_different(client, monkeypatch):  # noqa: F811
    a = case(client, "Victim A", wallets=[ADDR], sites=["https://t.me/x", "same.example"], losses=[{"amount": "1.5", "tx_hash": TX}, {"amount": "3", "tx_hash": "b" * 64, "occurred_on": "2026-02-01"}])
    b = case(client, "Victim B", wallets=[ADDR], sites=["https://t.me/x", "same.example"], losses=[{"amount": "2", "tx_hash": "c" * 64}, {"asset": "USDT", "basis": "unknown", "basis_note": "not known"}])
    c = case(client, "Victim C", wallets=[ADDR])
    for cid, kind in ((a, "phishing_or_wallet_drainer"), (b, "investment_scam")):
        with connect() as db:
            from app.case_client_intake import ensure_schema
            ensure_schema(db)
            for v, k in ((1, "other"), (2, kind)):
                db.execute("INSERT INTO case_client_intake_versions VALUES (?,?,?,?,'','x','x','x')", (f"{cid}{v}", cid, v, '{"incident_type": "%s"}' % k))
    d = get(client, a)["facts"]
    common = {(r["kind"], r["value"]): (r["cases"], r["recorded_in"]) for r in d["common"]}
    assert common == {("network", "bitcoin"): (3, 3), ("asset", "BTC"): (2, 2), ("website", "same.example"): (2, 2)}
    by = {x["id"]: x for x in d["cases"]}
    assert by[a]["amounts"] == [{"asset": "BTC", "entries": 2, "lowest": "1.5", "highest": "3"}] and (by[a]["first_loss_on"], by[a]["last_loss_on"]) == ("2026-01-01", "2026-02-01")
    assert by[a]["kind_of_incident"] == ["phishing or wallet drainer"] and by[b]["losses_without_amount"] == 1 and by[b]["asset"] == ["BTC", "USDT"]
    assert by[c]["not_recorded"] == ["asset", "website", "kind of incident", "loss"] and by[c]["first_loss_on"] is None
    alone = case(client, "Alone")
    assert get(client, alone)["facts"] is None
    _as(monkeypatch, MATE)
    theirs = case(client, "Theirs", wallets=[ADDR])
    assert get(client, theirs)["facts"] is None                      # nothing of the owner's cases is read


def test_filings_and_phishing_sites_link_the_group(client, monkeypatch):  # noqa: F811
    """S10.15: TEST FIXTURE filing and phishing list, no real address or site."""
    url = "https://example.test/TEST-filing.pdf"
    monkeypatch.setattr(case_campaign, "filing_index", lambda: {("bitcoin", OTHER): ({"url": url, "where": "TEST paragraph 3", "label": "TEST label"},)})
    monkeypatch.setattr(case_campaign, "_documents", lambda: {url: {"title": "TEST complaint", "authority": "TEST court", "date": "2026-01-02", "url": url, "stage": "TEST allegation", "wallet_count": 5}})
    monkeypatch.setattr(case_campaign, "listed_site", lambda host: {"listed": host.endswith("bad-wallet.example"), "matched": "bad-wallet.example"})
    a = case(client, "Victim A", wallets=[ADDR], sites=["https://login.bad-wallet.example/x", "https://t.me/x"])
    b = case(client, "Victim B", wallets=[ADDR, OTHER], sites=["clean.example"])
    c = case(client, "Victim C", wallets=[OTHER])                       # connected to A through B
    outside = case(client, "Outside", wallets=["1Ez69SnzzmePmZX3WpEzMKTrcBF2gpNQ55"], sites=["bad-wallet.example"])
    r = get(client, a)["public_records"]
    assert r["checked"] == {"wallets": 2, "websites": 3} and r["filing_count"] == 1
    f = r["filings"][0]
    assert (f["title"], f["date"], f["stage"], f["wallets_in_filing"]) == ("TEST complaint", "2026-01-02", "TEST allegation", 5)
    assert f["wallets"] == [{"network": "bitcoin", "address": OTHER, "where": "TEST paragraph 3", "label": "TEST label", "cases": sorted([{"id": b, "recorded_as": ["linked wallet"]}, {"id": c, "recorded_as": ["linked wallet"]}], key=lambda x: x["id"])}]
    assert outside not in str(r)                                       # a case outside the group is not read
    assert r["phishing_sites"] == [{"host": "login.bad-wallet.example", "matched": "bad-wallet.example", "cases": [{"id": a, "recorded_as": ["evidence reference"]}]}]
    assert "not a finding of guilt" in r["note"] and "not shown to be safe" in r["note"]
    none = get(client, case(client, "Nothing", wallets=["1CounterpartyXXXXXXXXXXXXXXXUWLpVr"]))["public_records"]
    assert none["filings"] == [] and none["phishing_sites"] == [] and none["checked"] == {"wallets": 1, "websites": 0}


def test_bundled_filings_index_every_official_wallet():
    """The real bundled packs: every wallet is found under its normalised address and points at a known document."""
    index, docs = case_campaign.filing_index(), case_campaign._documents()
    assert len(index) >= 100 and all(hit["url"] in docs for hits in index.values() for hit in hits)
    assert all(d["stage"] and d["wallet_count"] > 0 for d in docs.values())
