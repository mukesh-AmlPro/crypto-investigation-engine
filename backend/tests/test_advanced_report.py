"""The Advanced Investigation Report (S7.21.16) and the rights to both reports (S7.21.17). All data is TEST FIXTURE data; no provider is asked."""
import csv
import hashlib
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import entitlements
from app.chains.base import transfer
from app.db import connect
from app.intel import advanced, advanced_report, advanced_words, forensic_report, risk, routes, screening
from app.main import app
from test_quick_report import chain, page_count, paper, report, screen  # noqa: F401  (chain and paper are fixtures)
from test_screening import CLEAN, PEER, SANCTIONED, Fake

client = TestClient(app)


def trace_of(address, *flagged, truncated=False):
    """A trace in the shape of app/intel/trace.py with one payment to each flagged address, over a middle one for the second hop."""
    def edge(a, b, hop, i):
        return {"from": a, "to": b, "tx_hash": f"{i:064x}", "asset": "BTC", "contract": None, "amount": "1", "timestamp": f"2026-01-0{i}T00:00:00+00:00", "hop": hop, "direction": "forward", "block": i, "status": "success", "kind": "native", "source": "TEST FIXTURE", "source_url": None, "retrieved_at": "2026-02-01T00:00:00+00:00"}

    def node(a, hop, bad=False):
        return {"address": a, "hop": hop, "labels": [{"label": "TEST scam", "category": "scam", "classification": "INDEPENDENTLY VERIFIED", "source": "TEST FIXTURE"}] if bad else [], "sanctions": "No match found", "flagged": bad, "expanded": hop < 2}
    nodes, edges = [node(address, 0), node("tb1-middle", 1)], [edge(address, "tb1-middle", 1, 1)]
    for i, a in enumerate(flagged, 2):
        nodes.append(node(a, 2, True))
        edges.append(edge("tb1-middle", a, 2, i))
    return {"network": "bitcoin", "seed": address, "direction": "both", "max_hops": 2, "generated_at": "2026-02-01T00:00:00+00:00", "nodes": nodes, "edges": edges, "exposures": [{"address": a, "hop": 2, "exposure": "Indirect exposure", "sanctions": "No match found", "labels": ["TEST scam"], "path": [address, "tb1-middle", a]} for a in flagged],
            "summary": {"addresses": len(nodes), "transfers": len(edges), "expanded": 2, "truncated": truncated, "flagged_addresses": len(flagged), "sanctions_dataset": True, "coverage_status": "COMPLETE", "history_requests": 2, "failed_histories": 0}, "errors": [], "source": "TEST FIXTURE",
            "data_coverage": {"status": "COMPLETE", "unique_sources": []}, "received_reads": {}, "record_reconciliation": {}, "limitations": [], "filters": {}, "target": None, "target_history": None}


@pytest.fixture()
def engines(chain, monkeypatch):  # noqa: F811
    """The engines of the collection, answering from fixtures. ``asked`` counts how often a trace was read."""
    asked = []

    async def trace(network, address, **more):
        asked.append((address, more))
        return trace_of(address, "tb1-flagged-two")

    async def anchors(_network, _steps):
        return {"status": "SKIPPED", "anchors": [], "note": "TEST FIXTURE"}

    async def cluster(*_a, **_k):
        return {"candidates": [{"address": "tb1-together", "shared_input_transaction_count": 2, "evidence": [{"tx_hash": "cc" * 32}]}]}
    import app.intel.trace as module
    monkeypatch.setattr(module, "trace", trace)
    monkeypatch.setattr(forensic_report, "block_anchors", anchors)
    monkeypatch.setattr(routes, "_utxo_cluster", cluster)
    monkeypatch.setattr(advanced, "get_adapter", lambda _n: Fake())
    return asked


def collect(kind, sid, **more):
    return client.post(f"/api/v1/intel/screen/advanced/{kind}/{sid}", params=more)


def get(kind, sid, form):
    return client.get(f"/api/v1/intel/screen/report/{kind}/{sid}", params={"format": form, "product": "advanced"})


def test_the_sample_stays_in_the_database_and_never_changes(engines):
    row = screen(PEER)[0]
    assert "_sample" not in json.dumps(row)
    with connect() as db:
        kept = advanced.sample_of(db, row["screening_id"], {"id": "test-user", "tenant_id": "default"}) or advanced._opened(db.execute("SELECT * FROM screening_samples WHERE screening_id=?", (row["screening_id"],)).fetchone())
        assert len(kept["moves"]) == row["check"]["exposure"]["transfers"] and kept["inputs"]["methodology_version"] == risk.METHODOLOGY_VERSION
        for sql in ("UPDATE screening_samples SET sha256='x' WHERE screening_id=?", "DELETE FROM screening_samples WHERE screening_id=?"):
            with pytest.raises(Exception, match="never changed"):
                db.execute(sql, (row["screening_id"],))


def test_the_advanced_report_has_the_score_and_shares_of_the_quick_one(engines, paper):  # noqa: F811
    row = screen(PEER)[0]
    sid = row["screening_id"]
    assert get("address", sid, "pdf").status_code == 409                                                  # nothing collected yet, and the answer says so
    first = collect("address", sid).json()
    assert first["version"] == 1 and first["new"] is True and first["parts"]["trace"] == "Completed" and len(engines) == 1
    assert collect("address", sid).json()["new"] is False and len(engines) == 1                          # asked twice, read once
    quick, deep = report("address", sid, "json").json(), get("address", sid, "json").json()
    same = ("score", "band", "exposure", "findings", "lead", "rating", "figures")
    assert {k: quick["screening"]["check"][k] for k in same} == {k: deep["screening"]["check"][k] for k in same} and deep["report_id"].startswith("AIR-") and quick["report_id"][4:] == deep["report_id"][4:16]
    pdf = get("address", sid, "pdf")
    text = paper()
    assert pdf.status_code == 200 and get("address", sid, "pdf").content == pdf.content                   # the same report is the same file
    for part in ("ADVANCED INVESTIGATION REPORT", "Findings and their evidence", "Overall exposure", "Material counterparties", "Flow of funds", "tb1-flagged-two", "New: seen by the trace only", "tb1-together", "Source of funds", "Destination of funds", "Indirect exposure", "Hop 3 and beyond", "not reviewed", "Conclusion and next steps", "Confirmed by a record", "Other explanations", "Limits of this investigation", "the numbers in the text", "Transfers", "E1"):
        assert part in text, part
    check = client.get("/api/v1/public/issued-file/" + hashlib.sha256(pdf.content).hexdigest()).json()
    assert check["product"] == "Advanced Investigation Report" and PEER not in json.dumps(check)


def test_new_evidence_gives_a_second_number_and_leaves_the_first(engines, monkeypatch):
    row = screen(CLEAN)[0]
    before = row["check"]["score"]
    collect("address", row["screening_id"])
    saved = get("address", row["screening_id"], "json").json()
    again = saved["advanced"]["collection"]["reassessment"]
    assert saved["screening"]["check"]["score"] == before and again["score"] >= before and again["score_method"] == row["check"]["score_method"]
    assert collect("address", row["screening_id"], again=True).json()["version"] == 2
    assert get("address", row["screening_id"], "json").json()["report_id"].endswith("-V2")
    assert advanced.reassessed({"methodology_version": "risk-older"}, trace_of(CLEAN)) is None             # another model gives no second number


def test_every_export_holds_the_same_transfers_and_the_package_proves_its_files(engines):
    sid = screen(PEER)[0]["screening_id"]
    collect("address", sid)
    rows = list(csv.DictReader(io.StringIO(get("address", sid, "transactions").text)))
    full = get("address", sid, "json").json()
    assert sum(r["seen_in"] == "screening" for r in rows) == len(full["advanced"]["sample"]["moves"]) and len({(r["transaction"], r["from"], r["to"]) for r in rows}) == len(rows)
    people = list(csv.DictReader(io.StringIO(get("address", sid, "counterparties").text)))
    assert sum(int(p["transfers_from_it"]) + int(p["transfers_to_it"]) for p in people) == len(full["advanced"]["sample"]["moves"]) and sum(float(p["share_percent"]) for p in people) == pytest.approx(100, abs=0.1)
    assert get("address", sid, "graphml").text.count("<edge ") == len(rows) and b"<svg" in get("address", sid, "svg").content[:2000]
    pack = get("address", sid, "package")
    z = zipfile.ZipFile(io.BytesIO(pack.content))
    root = f"{full['report_id']}/"
    manifest = json.loads(z.read(root + "manifest.json"))
    assert {n.removeprefix(root) for n in z.namelist()} - {"manifest.json"} == set(manifest["files"]) and all(hashlib.sha256(z.read(root + n)).hexdigest() == f["sha256"] for n, f in manifest["files"].items())
    draft = z.read(root + "incident-summary-draft.txt").decode()
    assert "Nothing in it was sent to anybody" in draft and "Nobody can promise that funds are returned" in draft and "[Describe in your own words" in draft
    assert get("address", sid, "package").content == pack.content and report("address", sid, "package").status_code == 422


def test_a_part_that_fails_is_named_and_the_report_still_comes(engines, paper, monkeypatch):  # noqa: F811
    from app.chains.base import ChainError

    async def down(*_a, **_k):
        raise ChainError("TEST FIXTURE is down")
    import app.intel.trace as module
    monkeypatch.setattr(module, "trace", down)
    sid = screen(CLEAN)[0]["screening_id"]
    parts = collect("address", sid).json()["parts"]
    assert parts["trace"] == "Failed" and parts["forensic"] == "Not available"
    assert get("address", sid, "pdf").status_code == 200
    text = paper()
    assert "TEST FIXTURE is down" in text and "Not known" in text and "No flagged address" not in text     # nothing read is not "nothing found"


def test_a_payment_shows_both_sides_and_keeps_later_receipts_out(engines, paper, monkeypatch):  # noqa: F811
    import app.intel.trace as module

    async def sides(network, address, *, direction, **_more):
        t = trace_of(address)
        way = ("tb1-early", address) if direction == "backward" else (address, "tb1-later")
        t["edges"] = [{**t["edges"][0], "from": way[0], "to": way[1], "timestamp": when, "tx_hash": h * 32, "amount": amount} for when, h, amount in (("2025-12-01T00:00:00+00:00", "aa", "2"), ("2026-03-01T00:00:00+00:00", "bb", "3"))]
        return t
    monkeypatch.setattr(module, "trace", sides)
    d = client.post("/api/v1/intel/screen/transaction", json={"network": "bitcoin", "tx_hash": "ab" * 32}).json()
    c, sid = d["check"], d["saved"]["id"]
    parts = collect("transaction", sid).json()["parts"]
    assert set(parts) == {"before", "after", "sender", "receiver"}
    assert get("transaction", sid, "pdf").status_code == 200
    text = paper()
    assert "The parties, then and now" in text and "no single" in text and "Where the funds came from and where they went later is not part of this check" not in text
    move = {"asset": "BTC", "contract": None}
    both = {"edges": [{"from": "a", "to": "me", "hop": 1, "timestamp": t, "asset": "BTC", "contract": None, "amount": n, "tx_hash": t} for t, n in (("2026-01-01", "2"), ("2026-03-01", "9"))], "nodes": []}
    assert [r["amount"] for r in advanced.around(both, "me", move, "2026-02-01", "in")["rows"]] == ["2"] and advanced.around(both, "me", move, None, "in")["rows"] == [] and c["score"] is not None


def test_the_figures_of_the_report_add_up():
    def move(way, other, usd, day, asset="USDT"):
        return {"way": way, "kind": "unknown", "usd": usd, "tx": day, "other": other, "time": f"{day}T10:00:00+00:00", "block": 1, "asset": asset, "contract": None, "amount": usd or "7", "name": None}
    kept = {"moves": [move("in", "a", "60", "2026-01-05"), move("in", "b", "40", "2026-03-05"), move("out", "a", "50", "2026-03-06"), move("in", "c", None, "2026-03-07", "ODD")], "codes": {"c": "Token"}, "known": {}, "address": "me"}
    p, people, kinds = advanced.profile(kept), advanced.counterparties(kept), advanced.kinds(kept)
    assert (p["in_usd"], p["out_usd"], p["net_usd"], p["average_usd"], p["active_days"], p["senders"], p["recipients"], p["contracts"]) == (100.0, 50.0, 50.0, 50.0, 4, 3, 1, 1)
    assert [(q["address"], q["share_pct"]) for q in people] == [("a", 73.33), ("b", 26.67), ("c", 0.0)] and people[2]["in_usd"] is None                       # no price is not zero
    assert [m["month"] for m in advanced.months(kept)] == ["2026-01", "2026-02", "2026-03"] and advanced.months(kept)[1]["in"] == 0 and sum(advanced.hours(kept)) == 4
    assert {(k["way"], k["share_pct"]) for k in kinds} == {("in", 100.0), ("out", 100.0)} and advanced.months({"moves": []}) == []


def test_evidence_numbers_are_stable_and_no_reference_repeats():
    ev = advanced_words.Evidence()
    assert (ev.tx("a", "b"), ev.tx("b"), ev.source("List", "https://x.test"), ev.tx()) == ("E1, E2", "E2", "E3", "–") and [r["id"] for r in ev.rows] == ["E1", "E2", "E3"]


def test_an_older_screening_says_what_to_do(engines):
    sid = screen(CLEAN)[0]["screening_id"]
    with connect() as db:
        db.execute("DROP TRIGGER screening_samples_no_delete")
        db.execute("DELETE FROM screening_samples WHERE screening_id=?", (sid,))
    r = collect("address", sid)
    assert r.status_code == 409 and "Screen this one address again" in r.json()["detail"] and collect("address", "0" * 36).status_code == 404


def test_another_person_gets_neither_sample_nor_collection(engines):
    sid = screen(PEER)[0]["screening_id"]
    collect("address", sid)
    with connect() as db:
        for stranger in ({"id": "stranger", "tenant_id": "default"}, {"id": "test-user", "tenant_id": "elsewhere"}):
            assert advanced.sample_of(db, sid, stranger) is None and advanced.collection_of(db, sid, stranger) is None


# ------------------------------------------------------------------ the rights
def test_the_two_reports_are_two_rights(monkeypatch):
    monkeypatch.delenv("AMLPRO_TEST_ALLOW_FREE_DOWNLOADS", raising=False)
    user, plan = {"id": "rights-user", "role": "investigator", "tenant_id": "default"}, ["free"]
    with connect() as db:
        entitlements.ensure_schema(db)
        db.execute("DELETE FROM report_rights")
        monkeypatch.setattr(entitlements, "_assigned_plan", lambda _db, _id: plan[0])
        assert entitlements.report_rights(db, user) == {"quick": False, "advanced": False} and entitlements.report_rights(db, {**user, "role": entitlements.SUPER_ADMIN}) == {"quick": True, "advanced": True}
        plan[0] = "pro"
        assert entitlements.report_rights(db, user) == {"quick": True, "advanced": True}
        db.execute("INSERT INTO report_rights VALUES ('plan:pro','advanced',0,'now','t')")
        assert entitlements.report_rights(db, user) == {"quick": True, "advanced": False}
    with pytest.raises(Exception) as refused:
        entitlements.require_report(user, "advanced")
    assert refused.value.status_code == 402 and "shows every finding" in refused.value.detail
    with connect() as db:
        db.execute("INSERT INTO report_rights VALUES ('user:rights-user','advanced',1,'now','t')")
    entitlements.require_report(user, "advanced")                                                          # the person's own right wins over the plan
    with connect() as db:
        db.execute("DELETE FROM report_rights")


def test_without_the_right_neither_the_page_nor_the_interface_gives_the_report(engines, monkeypatch):
    sid = screen(PEER)[0]["screening_id"]
    collect("address", sid)

    def refuse(_user, product):
        if product == "advanced":
            raise screening.HTTPException(status_code=402, detail="no right")
    from app.intel import kyt_report
    monkeypatch.setattr(kyt_report, "require_report", refuse)
    monkeypatch.setattr(advanced, "require_report", refuse)
    assert get("address", sid, "pdf").status_code == 402 and collect("address", sid).status_code == 402 and report("address", sid, "pdf").status_code == 200
    assert screen(SANCTIONED)[0]["check"]["findings"][0]["kind"] == "sanctions"                             # a serious finding is never behind a right


def test_no_advanced_report_is_longer_than_ten_pages_and_none_has_an_appendix(engines, paper, monkeypatch):  # noqa: F811
    async def history(self, address, limit=50, cursor=None):
        rows = [transfer("bitcoin", f"{i:064x}", from_address=f"tb1-p{i % 90}", to_address=address, amount="1", asset="BTC", timestamp=f"2026-0{1 + i % 9}-{1 + i % 27:02d}T0{i % 9}:00:00+00:00", source="TEST FIXTURE", address=address) for i in range(400)]
        return self.history_result(address, rows, complete=True)
    monkeypatch.setattr(Fake, "history", history)
    sid = screen(CLEAN)[0]["screening_id"]
    collect("address", sid)
    pdf = get("address", sid, "pdf")
    text, n = paper(), page_count(pdf.content)
    assert n <= 10 and f"Page {n} of {n}" in text and "Appendix" not in text and "The counterparty file (CSV) of this report holds all" in text and "8 of 90" in text
    assert get("address", sid, "counterparties").text.count("\n") == 91 and get("address", sid, "transactions").text.count("\n") >= 401         # what the PDF shortens stands in the files
    rep = json.loads(json.dumps(get("address", sid, "json").json()))
    c = rep["screening"]["check"]
    c["findings"] = [{"kind": "label", "level": "high", "title": f"Finding {i}", "text": "word " * 60, "source": "S"} for i in range(40)]
    c["dates"] = [{"at": f"2026-01-{1 + i % 27:02d}T00:00:00", "level": "high", "text": "event " * 20, "url": None} for i in range(30)]
    paper()
    crowded = advanced_report.render(rep)
    text = paper()
    assert page_count(crowded) <= 10 and "26 further findings" in text and "Conclusion and next steps" in text and "Method, limits and verification" in text


def test_a_shorter_layout_keeps_the_numbers_of_the_evidence(engines):
    sid = screen(PEER)[0]["screening_id"]
    collect("address", sid)
    rep = get("address", sid, "json").json()
    full = advanced_report._wallet_story(rep, {})[3]
    numbers = {r["value"]: r["id"] for r in full.rows}
    short = advanced_report._wallet_story(rep, {}, 4, full)[3]
    assert short is full and {r["value"]: r["id"] for r in short.rows} == numbers and any(r["seen"] for r in short.rows)
    listed = list(csv.DictReader(io.StringIO(get("address", sid, "evidence").text)))
    assert {r["record"]: r["evidence"] for r in listed} == numbers and all(r["page"] == "" or r["page"].startswith("https://") for r in listed)
