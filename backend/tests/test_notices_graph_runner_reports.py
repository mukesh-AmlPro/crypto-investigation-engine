"""S10.14.02 notices, S10.10 knowledge graph, S9.10.01 automatic checklist steps, S13.5 community reports. TEST FIXTURE records; nothing is fetched."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from app import case_notices, playbook_runner
from app.db import connect
from app.intel import directory, documented_incidents
from app.intel.labels import add_label
from app.main import app
from test_case_bundle import MATE, OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, STRANGER, be, review, write

URL = "https://authority.example/notice?id=7"
ADDR, TX = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed", "0x" + "ab" * 32      # the public EIP-55 test vector


# ---------------------------------------------------------------- official notices

@pytest.fixture()
def case(client):  # noqa: F811
    from app.evidence_vault import initialize_vault_store
    initialize_vault_store()
    be(OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Notice case", "network": "ethereum", "subject_address": ADDR}).json()["id"]
    return client, cid


def put(api, cid, text, name="notice.txt"):
    return api.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": (name, text if isinstance(text, bytes) else text.encode(), "text/plain")}, data={"label": name}).json()["id"]


def copy(api, cid, text, day, url=URL, complete=True, name="notice.txt"):
    r = api.post(f"/api/v1/cases/{cid}/notices", json={"file_id": put(api, cid, text, name), "url": url, "title": "Warning", "observed_at": f"2026-01-{day:02d}T10:00:00+05:30", "complete": complete})
    assert r.status_code == 201, r.text
    return max((c for n in r.json()["notices"] for c in n["copies"]), key=lambda c: c["added_at"])["id"]


OLD = f"Warning about Fixture Exchange\n\nThe firm is not   registered.\nWallet: {ADDR}\nContact the office.\nLast line."
NEW = "Warning about Fixture Exchange\nThe firm is not registered.\nWallet: 0x" + "9" * 40 + " and https://fixture-scam.example/login\nLast line.\nContact the office.\nA new paragraph."


def test_two_copies_show_what_changed(case):
    api, cid = case
    second, first = copy(api, cid, NEW, 20), copy(api, cid, OLD, 5)
    d = api.get(f"/api/v1/cases/{cid}/notices/compare", params={"first": second, "second": first}).json()          # the older reading comes first whatever was asked
    assert (d["first"]["id"], d["second"]["id"]) == (first, second) and d["status"] == "changed" and d["both_complete"] and d["warning"] is None
    kinds = [(c["kind"], (c["before"] or {}).get("text"), (c["after"] or {}).get("text")) for c in d["changes"]]
    assert ("changed", f"Wallet: {ADDR}", NEW.splitlines()[2]) in kinds and ("added", None, "A new paragraph.") in kinds and len(kinds) == 2
    assert d["moved_lines"] == 1                                                                                     # another place, other spaces: not a change
    assert {(c["kind"], c["reference"].lower()) for c in d["named"]["new"]} == {("wallet", "0x" + "9" * 40), ("website", "fixture-scam.example")} and [c["reference"] for c in d["named"]["gone"]] == [ADDR]
    assert "opens no page" in d["note"]


def test_the_same_text_is_unchanged_and_an_incomplete_copy_says_so(case):
    api, cid = case
    a, b = copy(api, cid, OLD, 5), copy(api, cid, OLD.replace("\n", "\r\n") + "\n\n", 6, complete=False)
    d = api.get(f"/api/v1/cases/{cid}/notices/compare", params={"first": a, "second": b}).json()
    assert d["status"] == "unchanged" and d["changes"] == [] and "missing in the copy" in d["warning"]


def test_copies_that_cannot_be_compared(case):
    api, cid = case
    a, other = copy(api, cid, OLD, 5), copy(api, cid, NEW, 6, url="https://authority.example/notice?id=8")
    same_time = copy(api, cid, NEW, 5)
    go = lambda x, y, c=cid: api.get(f"/api/v1/cases/{c}/notices/compare", params={"first": x, "second": y}).status_code  # noqa: E731
    assert go(a, a) == go(a, other) == go(a, same_time) == 422 and go(a, "00000000-none") == 404
    with pytest.raises(Exception, match="4000 lines"):
        case_notices.compare_text("x\n" * 4001, "y")
    second_case = api.post("/api/v1/cases", json={"title": "Second"}).json()["id"]
    assert go(a, same_time, second_case) == 404


@pytest.mark.parametrize("change,code", [({"url": "http://authority.example/x"}, 422), ({"url": "https://localhost/notice"}, 422), ({"url": "https://a:b@authority.example/"}, 422), ({"url": "https://authority.example/#x"}, 422), ({"url": "https://authority.example:8443/x"}, 422),
                                         ({"url": "javascript:alert(1)//xx"}, 422), ({"observed_at": "2999-01-01T00:00:00Z"}, 422), ({"observed_at": "2026-01-01T00:00:00"}, 422), ({"file_id": "00000000-none"}, 404), ({"extra": 1}, 422)])
def test_bad_notice_entries_are_refused(case, change, code):
    api, cid = case
    body = {"file_id": put(api, cid, OLD), "url": URL, "title": "Warning", "observed_at": "2026-01-01T00:00:00Z", "complete": True}
    assert api.post(f"/api/v1/cases/{cid}/notices", json={**body, **change}).status_code == code


def test_only_text_is_taken_and_a_correction_replaces_the_entry(case):
    api, cid = case
    body = {"url": URL, "title": "Warning", "observed_at": "2026-01-01T00:00:00Z", "complete": True}
    post = lambda **kw: api.post(f"/api/v1/cases/{cid}/notices", json={**body, **kw})  # noqa: E731
    assert post(file_id=put(api, cid, b"%PDF-1.4 fixture\n%%EOF", "a.pdf")).status_code == 415 and post(file_id=put(api, cid, " \n \n")).status_code == 422
    f = put(api, cid, OLD)
    post(file_id=f)
    d = post(file_id=f, observed_at="2026-01-03T00:00:00Z").json()
    assert [c["observed_at"][:10] for c in d["notices"][0]["copies"]] == ["2026-01-03"]
    with connect() as db, pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("DELETE FROM case_notice_copies")
    with connect() as db:
        db.execute("UPDATE cases SET status='closed' WHERE id=?", (cid,))
    assert post(file_id=f).status_code == 409 and api.get(f"/api/v1/cases/{cid}/notices").status_code == 200


@pytest.mark.parametrize("user", [STRANGER, OUTSIDER])
def test_notices_belong_to_the_case(case, user):
    api, cid = case
    a, b = copy(api, cid, OLD, 5), copy(api, cid, NEW, 6)
    f = put(api, cid, OLD)
    be(user)
    assert api.get(f"/api/v1/cases/{cid}/notices").status_code in (403, 404) and api.get(f"/api/v1/cases/{cid}/notices/compare", params={"first": a, "second": b}).status_code in (403, 404)
    assert api.post(f"/api/v1/cases/{cid}/notices", json={"file_id": f, "url": URL, "title": "Warning", "observed_at": "2026-01-01T00:00:00Z", "complete": True}).status_code in (403, 404)


# ---------------------------------------------------------------- knowledge graph

GRAPH = "/api/v1/intel/knowledge-graph"


def report(api, **kw):
    body = {"network": "ethereum", "address": ADDR, "scam_type": "rug pull", "description": "A fixture description of what happened.", "consent": True, **kw}
    return api.post("/api/v1/public/scam-reports", json=body)


def accept(api, ref, decision="accept"):
    be(ADMIN)
    assert api.post(f"/api/v1/admin/scam-reports/{ref}/review", json={"decision": decision, "note": "checked"}).status_code == 200


def graph(api, **params):
    r = api.get(GRAPH, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_wallet_links_to_what_sources_say_with_dates_expiry_and_conflicts(client):  # noqa: F811
    from app.intel.sanctions import ensure_schema
    now = datetime.now(timezone.utc)
    with connect() as db:
        for kw in ({"label": "Hot wallet", "category": "exchange", "entity": "Fixture Exchange", "confidence": "high", "publication_date": "2025-05-05", "expires_at": now + timedelta(days=9)}, {"label": "Drainer", "category": "scam", "entity": "Other Name"},
                   {"label": "Old", "category": "hack", "entity": "Long Ago", "expires_at": now - timedelta(days=1)}, {"label": "Private", "category": "other", "tenant_id": "other", "entity": "OTHER-TENANT"}):
            add_label(db, network="ethereum", address=ADDR, classification="COMMUNITY LABEL", source="Fixture list", source_url="https://example.org/list", **kw)
        ensure_schema(db)
        for name, typ, active in (("SECRET PERSON", "Individual", 1), ("Bad Org", "Entity", 0)):
            db.execute("INSERT INTO sanctions_addresses (id,source,address,address_key,currency_code,networks,entity_uid,entity_name,entity_type,programs,first_version,last_version,active) VALUES (?,?,?,?,?,'[\"ethereum\"]','1',?,?,'[\"X\"]','v1','v2',?)",
                       (name, "OFAC SDN" + name[:1], ADDR, ADDR.lower(), "ETH", name, typ, active))
    ref = report(client, evidence_urls="https://news.example/story", tx_hash=TX, contact="reporter@example.test", description="PRIVATE STORY of the reporter").json()["reference"]
    waiting = report(client, evidence_urls="https://unchecked.example/").json()["reference"]
    accept(client, ref)
    be(OWNER)
    d = graph(client, kind="wallet", network="ethereum", ref=ADDR)
    by = {next(n["name"] for n in d["nodes"] if n["id"] == x["to"]): x for x in d["links"]}
    assert by["Fixture Exchange"]["date"] == "2025-05-05" and by["Fixture Exchange"]["expires"] and by["Fixture Exchange"]["confidence"] == "high" and by["Other Name"]["date_means"] == "added on"
    assert by["Long Ago"]["state"] == "expired" and by["OFAC SDNB listing (Bad Org)"]["state"] == "removed"
    assert by["news.example"]["from"].startswith("incident:") and by[TX.lower() if TX.lower() in by else TX]["relation"] == "reported transaction"
    assert all(x["source"] and "expires" in x and "date" in x for x in d["links"])
    text = client.get(GRAPH, params={"kind": "wallet", "network": "ethereum", "ref": ADDR}).text
    for private in ("SECRET PERSON", "OTHER-TENANT", "reporter@example.test", "PRIVATE STORY", waiting, "unchecked.example"):
        assert private not in text, private
    said = " ".join(c["text"] for c in d["conflicts"])
    assert "both a service (exchange) and scam" in said and "Fixture Exchange; Other Name" in said and "official list names this address" in said and "hack" not in said     # an expired label is in no conflict


def test_website_transaction_and_organisation(client):  # noqa: F811
    from app.intel import open_lists
    ref = report(client, evidence_urls="https://www.news.example/story", tx_hash=TX).json()["reference"]
    accept(client, ref)
    be(OWNER)
    d = graph(client, kind="website", ref="https://news.example/other")
    assert {n["kind"] for n in d["nodes"]} == {"website", "incident", "wallet", "transaction"}
    listed = sorted(open_lists.domains())[0]
    assert graph(client, kind="website", ref=listed)["links"][0]["date"] == open_lists.meta()["date"]
    assert [x["relation"] for x in graph(client, kind="transaction", network="ethereum", ref=TX)["links"]][0] == "named in a reviewed report"
    (net, tx), known = next(iter(documented_incidents._index().items()))
    assert graph(client, kind="transaction", network=net, ref=tx)["links"][0]["source_url"] == known["source_url"]
    named = next(i for i in directory.entries() if i["legal"] and i["court_releases"])
    o = graph(client, kind="organisation", ref=named["legal"]["names"][0])
    assert o["subject"]["name"] == named["name"] and any(n["kind"] == "official text" for n in o["nodes"])
    nothing = graph(client, kind="organisation", ref="Jane Person")
    assert nothing["links"] == [] and "not that there is none" in nothing["note"]


def test_graph_refuses_bad_input_and_writes_nothing(client):  # noqa: F811
    be(OWNER)
    graph(client, kind="wallet", network="ethereum", ref=ADDR)
    with connect() as db:
        before = db.execute("SELECT COUNT(*) FROM address_labels").fetchone()[0]
    for params, code in (({"kind": "person", "ref": "Jane Doe"}, 422), ({"kind": "wallet", "ref": ADDR}, 404), ({"kind": "wallet", "ref": ADDR, "network": "nochain"}, 404), ({"kind": "wallet", "ref": "0x12", "network": "ethereum"}, 422),
                         ({"kind": "transaction", "ref": "a' OR 1=1 --", "network": "ethereum"}, 422), ({"kind": "website", "ref": "no site"}, 422)):
        assert client.get(GRAPH, params=params).status_code == code, params
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM address_labels").fetchone()[0] == before
    app.dependency_overrides.clear()
    assert client.get(GRAPH, params={"kind": "website", "ref": "news.example"}).status_code in (401, 403)


# ---------------------------------------------------------------- automatic steps of a checklist

STEPS = ["Talk to the client", "Compare with the lists [auto:sanctions]", "Collect labels [auto:labels]", "Reports [auto:incidents]", "Files [auto:evidence_files]", "Traces [auto:saved_traces]", "Quality [auto:report_quality]"]


def used(api, cid, steps=STEPS):
    v = write(api, reviewer_email=MATE["email"], steps=steps)
    review(api, MATE, v)
    be(OWNER)
    r = api.post(f"/api/v1/cases/{cid}/playbooks", json={"version_id": v["id"]})
    assert r.status_code == 201, r.text
    return r.json()["items"][-1]["id"]


def test_a_run_takes_a_few_steps_and_goes_on_where_it_stopped(case):
    api, cid = case
    p = used(api, cid)
    url = f"/api/v1/cases/{cid}/playbooks/{p}/auto"
    first = api.post(url).json()["items"][0]
    assert [r["step"] for r in first["latest"]["results"]] == [2, 3, 4, 5, 6] and first["latest"]["remaining"] == [7] and not first["latest"]["finished"]
    second = api.post(url).json()["items"][0]
    assert second["latest"]["id"] == first["latest"]["id"] and second["latest"]["finished"] and second["runs"] == 1 and second["latest"]["results"][:5] == first["latest"]["results"]
    by = {r["check"]: r for r in second["latest"]["results"]}
    assert by["sanctions"]["state"] == "incomplete" and "No sanctions list is loaded" in by["sanctions"]["gaps"][0] and by["sanctions"]["found"] == []      # nothing loaded is not "no match"
    assert "no label" in by["labels"]["gaps"][0] and by["evidence_files"]["gaps"] == ["The case has no evidence file."] and by["report_quality"]["found"]
    items = api.get(f"/api/v1/cases/{cid}/playbooks").json()["items"]
    assert items[0]["done"] == 0 and api.get(f"/api/v1/cases/{cid}").json()["status"] == "open"                                                       # no step ticked, nothing decided
    assert api.post(url).json()["items"][0]["runs"] == 2                                                                                             # a finished run stays; the next one is new


def test_a_failing_step_is_unknown_and_tried_three_times(case, monkeypatch):
    api, cid = case
    p, calls = used(api, cid, ["Labels [auto:labels]", "Quality [auto:report_quality]"]), []

    def broken(*a):
        calls.append(1)
        raise RuntimeError("secret detail")
    monkeypatch.setitem(playbook_runner.CHECKS, "labels", ("x", broken))
    url = f"/api/v1/cases/{cid}/playbooks/{p}/auto"
    for n in (1, 2, 3):
        r = api.post(url)
        run = r.json()["items"][0]["latest"]
        assert run["results"][0]["state"] == "failed" and run["results"][0]["tries"] == n and run["results"][0]["gaps"] == [playbook_runner.UNKNOWN] and "secret" not in r.text
    assert run["finished"] and run["results"][1]["tries"] == 1 and len(calls) == 3
    with connect() as db, pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("UPDATE playbook_auto_results SET state='checked'")


def test_only_approved_known_marks_run_and_only_for_the_case(case):
    api, cid = case
    be(OWNER)
    for bad in ("Do it [auto:delete_case]", "[auto:labels] in front", "Do it [AUTO:labels]"):
        assert api.post("/api/v1/team-playbooks", json={"title": "Bad marks", "steps": [bad]}).status_code == 422, bad
    assert playbook_runner.check_of("Read [auto:labels]") == "labels" and playbook_runner.check_of("Read labels") is None
    plain, p = used(api, cid, ["Only by hand"]), used(api, cid)
    assert api.post(f"/api/v1/cases/{cid}/playbooks/{plain}/auto").status_code == 404
    other = api.post("/api/v1/cases", json={"title": "Other case"}).json()["id"]
    assert api.post(f"/api/v1/cases/{other}/playbooks/{p}/auto").status_code == 404
    for user in (STRANGER, OUTSIDER):
        be(user)
        assert api.post(f"/api/v1/cases/{cid}/playbooks/{p}/auto").status_code in (403, 404) and api.get(f"/api/v1/cases/{cid}/playbooks/auto").status_code in (403, 404)
    be(OWNER)
    with connect() as db:
        db.execute("UPDATE cases SET status='closed' WHERE id=?", (cid,))
    assert api.post(f"/api/v1/cases/{cid}/playbooks/{p}/auto").status_code == 409 and api.get(f"/api/v1/cases/{cid}/playbooks/auto").status_code == 200


def test_a_changed_trace_is_named(case):
    api, cid = case
    inv = api.post("/api/v1/workspace/investigations", json={"title": "Trace", "network": "ethereum", "address": ADDR, "graph": {}, "snapshot": {"trace_summary": {"coverage_status": "PARTIAL"}}}).json()["id"]
    api.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "network": "ethereum", "reference": inv})
    with connect() as db:
        case_row = db.execute("SELECT * FROM cases WHERE id=?", (cid,)).fetchone()
        r = playbook_runner._traces(db, case_row, OWNER)
        assert r["found"] == [] and "not complete" in r["gaps"][0]
        db.execute("UPDATE investigations SET snapshot_json='{}' WHERE id=?", (inv,))
        assert "does not match its hash" in playbook_runner._traces(db, case_row, OWNER)["found"][0]


# ---------------------------------------------------------------- public reports

BASE = "/api/v1/public/scam-reports"


def test_totals_hold_numbers_only(client):  # noqa: F811
    refs = [report(client).json()["reference"] for _ in range(3)]
    accept(client, refs[0]), accept(client, refs[1], "reject")
    app.dependency_overrides.clear()
    d = client.get(BASE + "/totals").json()
    assert (d["received"], d["checked"], d["accepted"], d["refused"], d["waiting"]) == (3, 2, 1, 1, 1)
    assert all(type(v) is int for k, v in d.items() if k != "note") and refs[0] not in str(d)


def test_a_credit_name_needs_the_tick_and_only_the_super_admin_sees_it(client):  # noqa: F811
    assert report(client, credit_name="Helper One").status_code == 422
    ref = report(client, credit_name=" Helper\u0000  One ", credit_consent=True).json()["reference"]
    plain = report(client, credit_consent=True).json()["reference"]
    be(ADMIN)
    names = {r["id"]: r["credit_name"] for r in client.get("/api/v1/admin/scam-reports").json()["items"]}
    assert names == {ref: "Helper One", plain: ""}
    accept(client, ref)
    be(OWNER)
    assert client.get("/api/v1/admin/scam-reports").status_code == 403
    for url in ("/api/v1/intel/incidents?network=ethereum", BASE + "/totals", BASE + "/stats", GRAPH + f"?kind=wallet&network=ethereum&ref={ADDR}"):
        r = client.get(url)
        assert r.status_code == 200 and "Helper" not in r.text, url


def test_a_correction_changes_nothing_by_itself_and_reveals_nothing(client):  # noqa: F811
    ref = report(client).json()["reference"]
    accept(client, ref)
    body = {"reference": ref.lower(), "wish": "withdraw", "explanation": "I named the wrong wallet.", "contact": "me@example.test", "consent": True}
    known, unknown = client.post(BASE + "/corrections", json=body), client.post(BASE + "/corrections", json={**body, "reference": "RPT-20200101-ABCDEF"})
    assert known.status_code == unknown.status_code == 201 and known.json() == unknown.json()
    for change in ({"consent": False}, {"wish": "delete"}, {"reference": "nonsense-1"}, {"explanation": "short"}):
        assert client.post(BASE + "/corrections", json={**body, **change}).status_code == 422
    trap = client.post(BASE + "/corrections", json={**body, "website": "x"})
    be(ADMIN)
    d = client.get("/api/v1/admin/scam-reports/corrections").json()["items"]
    assert trap.json() == known.json() and len(d) == 2 and "client_hash" not in d[0]
    mine, lost = next(i for i in d if i["report"]), next(i for i in d if not i["report"])
    assert mine["report"]["status"] == "accepted"
    go = lambda i, **kw: client.post(f"/api/v1/admin/scam-reports/corrections/{i['id']}/review", json={"decision": "accept", "note": "It fits the report", **kw})  # noqa: E731
    assert go(lost, refuse_report=True).status_code == 409 and go(mine, decision="reject", refuse_report=True).status_code == 422 and go(mine, note="x").status_code == 422
    assert go(mine, refuse_report=True).json()["report_refused"] is True and go(mine).status_code == 404
    be(OWNER)
    assert client.get("/api/v1/intel/incidents?network=ethereum").json()["total"] == 0                                                            # refused reports leave the library
    assert client.get("/api/v1/admin/scam-reports/corrections").status_code == go(lost).status_code == 403
    t = client.get(BASE + "/totals").json()
    assert (t["accepted"], t["refused"], t["corrections_received"], t["corrections_accepted"]) == (0, 1, 2, 1)


def test_corrections_are_limited_for_each_connection(client):  # noqa: F811
    body = {"reference": "RPT-20200101-ABCDEF", "wish": "more", "explanation": "One more detail for you.", "consent": True}
    assert [client.post(BASE + "/corrections", json=body).status_code for _ in range(6)] == [201] * 5 + [429]


def test_list_dates_are_days_and_issuer_freezes_are_linked(client):  # noqa: F811
    """2027-01-01 production: the OFAC listing's date was a version id, an OFAC label's date read 12/18/2026 and the
    Tether and Circle freezes of the wallet were missing from its graph."""
    from app.intel import issuer_freezes
    from app.intel.sanctions import ensure_schema
    wallet = "0x" + "ab" * 20
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,status) VALUES ('ver-7','OFAC SDN','https://example.org','2026-12-18T10:00:00+00:00','success')")
        db.execute("INSERT INTO sanctions_addresses (id,source,address,address_key,currency_code,networks,entity_uid,entity_name,entity_type,programs,first_version,last_version,active) "
                   "VALUES ('kg1','OFAC SDN',?,?,'ETH','[\"ethereum\"]','1','Fixture Org','Entity','[\"X\"]','ver-7','ver-7',1)", (wallet, wallet))
        add_label(db, network="ethereum", address=wallet, label="OFAC SDN: FIXTURE", category="sanctioned", classification="OFFICIALLY CONFIRMED",
                  source="OFAC SDN List", source_url="https://example.org/sdn", publication_date="12/18/2026")
        issuer_freezes.ensure_schema(db)
        db.execute("INSERT INTO issuer_freezes (network,token,address,frozen_at,frozen_tx) VALUES ('ethereum','USDT',?,1761775583000,'0xfreeze')", (wallet,))
        db.execute("INSERT INTO issuer_freezes (network,token,address,frozen_at,frozen_tx,released_at,released_tx) VALUES ('ethereum','USDC',?,1700000000000,'0xf2',1710000000000,'0xr2')", (wallet,))
    d = graph(client, kind="wallet", network="ethereum", ref=wallet)
    by = {next(n["name"] for n in d["nodes"] if n["id"] == x["to"]): x for x in d["links"]}
    listing = by["OFAC SDN listing (Fixture Org)"]
    assert listing["date"] == "2026-12-18" and listing["date_means"] == "list read on" and listing["facts"]["list_version"] == "ver-7"
    assert by["OFAC SDN: FIXTURE"]["date"] == "2026-12-18"
    usdt, usdc = by["Tether USDT"], by["Circle USDC"]
    assert usdt["relation"] == "frozen by the issuer" and usdt["date"] == "2025-10-29" and usdt["state"] == "current" and usdt["source_url"].endswith("/0xfreeze")
    assert usdc["state"] == "removed" and usdc["facts"]["released_on"] == "2024-03-09"


@pytest.mark.parametrize("raw, day", [("2023-08-16 12:18:52.", "2023-08-16"), ("2022-11-16T08:00:00Z", "2022-11-16"), ("2024-02-26 10:11", "2024-02-26"),
                                      ("12/18/2026", "2026-12-18"), ("2025-05-05", "2025-05-05"), ("spring 2024", "spring 2024"), ("", None)])
def test_label_dates_are_shown_as_days(raw, day):
    """2027-01-01 production: a GraphSense label date read '2023-08-16 12:18:52.' in the knowledge graph."""
    from app.intel.knowledge_graph import _day
    assert _day(raw) == day
