"""KYT screening report export (S7.21.07). All data is TEST FIXTURE data."""
import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import kyt_report, screening
from app.main import app
from tests.test_screening import CLEAN, SANCTIONED, SCAMMER, load_dataset
from tests.test_screening_queue import become, queue
from tests.test_transaction_screenings import Chain as TxChain, screen_tx
from tests.test_transfer_screenings import DEPOSIT, Chain as TransferChain, deposit, withdrawal

client = TestClient(app)


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(TxChain, "participants", None)
    monkeypatch.setattr(TransferChain, "rows", None)
    monkeypatch.setattr(TransferChain, "fail", False)
    monkeypatch.setattr(screening, "get_adapter", lambda n: TransferChain())
    monkeypatch.setattr("app.chains.registry.get_adapter", lambda n, include_disabled=False: TransferChain())
    monkeypatch.setattr("app.intel.trace.get_adapter", lambda n, *a, **k: TransferChain())
    load_dataset()


def screen(*addresses, **kw):
    r = client.post("/api/v1/intel/screen", json={"network": "bitcoin", "addresses": list(addresses), **kw})
    assert r.status_code == 200, r.text


def result_id(address):
    return next(i["result_id"] for i in queue("all")["items"] if i["address"] == address)


def report(kind, sid, fmt="json", status=200):
    r = client.get(f"/api/v1/intel/screen/report/{kind}/{sid}", params={"format": fmt})
    assert r.status_code == status, r.text
    return r


def review(subject_type, subject_id, decision="escalate", rationale="TEST FIXTURE rationale"):
    r = client.post("/api/v1/intel/screen/dispositions", json={"network": "bitcoin", "subject_type": subject_type,
                    "subject_id": subject_id, "decision": decision, "rationale": rationale})
    assert r.status_code == 201, r.text


def test_address_report_keeps_saved_result_reviews_limits_and_a_checkable_hash():
    screen(SANCTIONED)
    rid = result_id(SANCTIONED)
    review("address", SANCTIONED)
    r = report("address", rid)
    assert r.headers["content-type"].startswith("application/json")
    assert f'amlpro-quick-address-{rid[:8]}.json' in r.headers["content-disposition"]
    d = r.json()
    s = d["screening"]
    assert (s["kind"], s["id"], s["address"], s["result"]) == ("address", rid, SANCTIONED, "Official Sanctions Match")
    assert s["transactions_read"] is True and s["methodology_version"] == screening.METHODOLOGY
    with connect() as db:
        assert s["screened_at"] == db.execute("SELECT created_at FROM screening_results WHERE id=?", (rid,)).fetchone()[0]
    assert [(x["decision"], x["recorded"]) for x in d["analyst_reviews"]] == [("escalate", "after this screening")]
    assert any("not proof" in x for x in d["limitations"])
    assert any("does not mean low risk" in x for x in d["limitations"])
    assert kyt_report.digest(d) == d["content_sha256"]
    tampered = {**d, "screening": {**s, "result": "No Direct Match Found"}}
    assert kyt_report.digest(tampered) != d["content_sha256"]
    with connect() as db:
        row = db.execute("SELECT details_json FROM audit_log WHERE action='screening.report_exported' "
                         "ORDER BY seq DESC LIMIT 1").fetchone()
    assert json.loads(row[0])["content_sha256"] == d["content_sha256"]


def test_incomplete_address_screening_says_transactions_were_not_read():
    screen(CLEAN, check_exposure=False)
    d = report("address", result_id(CLEAN)).json()
    assert d["screening"]["transactions_read"] is False
    assert kyt_report.INCOMPLETE in d["limitations"]


def test_transaction_report_lists_participants_and_scope(monkeypatch):
    monkeypatch.setattr(screening, "get_adapter", lambda n: TxChain())
    monkeypatch.setattr("app.chains.registry.get_adapter", lambda n, include_disabled=False: TxChain())
    saved = screen_tx()["saved"]["id"]
    d = report("transaction", saved).json()
    assert d["screening"]["tx_hash"] and d["screening"]["participants"]
    assert any("own transactions were not read" in x for x in d["limitations"])


@pytest.mark.parametrize("limited, invalid, fields", [
    (False, 0, []),
    (True, 0, ["participant_limit_reached"]),
    (False, 2, ["invalid_participants"]),
    (True, 2, ["participant_limit_reached", "invalid_participants"]),
])
def test_transaction_gap_citations_in_both_exports(limited, invalid, fields):
    row = dict(id="fixture", network="bitcoin", created_at="2026-12-21", status="Insufficient Data",
               reasons_json="[]", methodology_version="fixture", sanctions_snapshot_id=None,
               tx_hash="fixture", participants_json="[]", counts_json="{}", transaction_source="fixture",
               participants_truncated=limited, invalid_count=invalid)
    data = kyt_report.build("transaction", row, [], {}, "2026-12-22")
    gaps = [f for f in data["factor_explanations"] if f["factor"] == "data_gaps"]
    rows = list(csv.reader(io.StringIO(kyt_report.to_csv(data))))
    refs = [json.loads(v) for s, k, v in rows if s == "factor_explanation" and k == "2.evidence"]
    assert refs == ([fields] if fields else [])
    assert len(gaps) == int(bool(fields))
    if fields:
        assert gaps[0]["evidence"] == [f"/screening/{key}" for key in fields]
        for key in fields:
            assert ["screening", key, json.dumps(data["screening"][key])] in rows


def test_deposit_and_withdrawal_reports_and_no_review_required_is_not_clearance():
    TransferChain.rows = [(SCAMMER, DEPOSIT, "0.5", "BTC")]
    dep = deposit()["saved"]["id"]
    d = report("deposit", dep).json()
    assert d["screening"]["review_required"] is True and d["screening"]["received"]
    assert [x["address"] for x in d["screening"]["screened_addresses"]] == [SCAMMER]
    wd = withdrawal(CLEAN)
    w = report("withdrawal", wd["saved"]["id"]).json()
    if not w["screening"]["review_required"]:
        assert "'No review required' is not clearance." in w["limitations"]
    assert any("does not credit, block or release funds" in x for x in w["limitations"])
    report("deposit", wd["saved"]["id"], status=404)  # a withdrawal record is not a deposit record


def test_csv_report_is_neutralised_against_spreadsheet_formulas():
    screen(SANCTIONED)
    rid = result_id(SANCTIONED)
    review("address", SANCTIONED, rationale="=HYPERLINK(\"http://example.test\")")
    r = report("address", rid, "csv")
    assert r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == ["section", "field", "value"]
    rationale = next(v for s, f, v in rows[1:] if s == "analyst_review" and f.endswith("rationale"))
    assert rationale.startswith("'=")
    assert any(s == "limitation" for s, _, _ in rows[1:])
    assert all(not v.startswith(("=", "+", "-", "@")) for _, _, v in rows[1:])


def test_only_the_investigator_who_screened_can_download_and_bad_input_is_rejected():
    screen(SANCTIONED)
    rid = result_id(SANCTIONED)
    report("transaction", rid, status=404)
    report("address", "0" * 8 + "-0000-0000-0000-" + "0" * 12, status=404)
    assert client.get("/api/v1/intel/screen/report/wallet/" + rid).status_code == 422
    assert client.get(f"/api/v1/intel/screen/report/address/{rid}", params={"format": "docx"}).status_code == 422
    become("analyst-1")
    report("address", rid, status=404)
    become("admin-2", tenant_id="tenant-other", role="super_admin")
    report("address", rid, status=404)


def test_free_plan_cannot_download_a_report(monkeypatch):
    screen(SANCTIONED)
    rid = result_id(SANCTIONED)
    become("analyst-free")
    screen(SANCTIONED)
    mine = result_id(SANCTIONED)
    monkeypatch.delenv("AMLPRO_TEST_ALLOW_FREE_DOWNLOADS")
    r = report("address", mine, status=402)
    assert "Pro plan" in r.json()["detail"]
    assert rid != mine


def test_transfer_reports_keep_each_saved_source_when_ofac_coverage_differs(monkeypatch):
    original = screening.screen_one

    async def varied(network, address, *args, **kwargs):
        result = await original(network, address, *args, **kwargs)
        if address == CLEAN:
            result["sanctions"]["dataset_version"] = {}
        return result

    monkeypatch.setattr(screening, "screen_one", varied)
    TransferChain.rows = [(SANCTIONED, DEPOSIT, "1", "BTC"), (CLEAN, DEPOSIT, "2", "BTC")]
    dep = deposit()["saved"]["id"]
    wd = withdrawal(SANCTIONED)["saved"]["id"]
    with connect() as db:
        db.execute("UPDATE sanctions_addresses SET last_version='later-version'")
    saved = report("deposit", dep).json()["screening"]
    assert saved["sanctions_snapshot_id"] == "no shared OFAC snapshot recorded"
    assert any("varied across senders" in reason for reason in saved["reasons"])
    by_address = {s["address"]: s for s in saved["screened_addresses"]}
    assert by_address[CLEAN]["ofac_snapshot_id"] is None
    assert by_address[SANCTIONED]["ofac_snapshot_id"] == "v1"
    assert by_address[SANCTIONED]["match_sources"] == ["confirmed: OFAC (last listed in v1)"]
    destination = report("withdrawal", wd).json()["screening"]
    assert destination["screened_addresses"] == [by_address[SANCTIONED]]


def test_report_explains_saved_factors_with_resolvable_citations_and_hash():
    screen(SANCTIONED)
    rid = result_id(SANCTIONED)
    saved = report("address", rid).json()
    factor = saved["factor_explanations"][0]
    assert "exact network-specific" in factor["explanation"]
    assert "/screening/reasons/0" in factor["evidence"]
    rows = list(csv.reader(io.StringIO(report("address", rid, "csv").text)))
    assert ["factor_explanation", "1.explanation", factor["explanation"]] in rows
    refs = json.loads(next(v for s, k, v in rows if s == "factor_explanation" and k == "1.evidence"))
    assert "reasons[1]" in refs and "coverage.statement" in refs
    assert set(refs) <= {k for s, k, v in rows if s == "screening"}
    assert kyt_report.digest(saved) == saved["content_sha256"]
    factor["explanation"] = "changed"
    assert kyt_report.digest(saved) != saved["content_sha256"]


def test_deposit_explains_only_matching_senders_and_separates_policy():
    TransferChain.rows = [(CLEAN, DEPOSIT, "1", "BTC"), (SANCTIONED, DEPOSIT, "2", "BTC")]
    saved = report("deposit", deposit()["saved"]["id"]).json()
    result, policy = saved["factor_explanations"]
    assert policy["factor"] == "review_policy" and "human review" in policy["explanation"]
    cited = [p for p in result["evidence"] if "/screened_addresses/" in p]
    assert len(cited) == 1
    assert saved["screening"]["screened_addresses"][int(cited[0].split("/")[-1])]["address"] == SANCTIONED
    for factor in (result, policy):
        for pointer in factor["evidence"]:
            value = saved
            for key in pointer.split("/")[1:]:
                value = value[int(key)] if isinstance(value, list) else value[key]


def test_legacy_and_incomplete_reports_do_not_infer_missing_findings():
    section = {"kind": "transaction", "result": "High-Risk Exposure", "participants": [],
               "coverage": {"statement": "fixture"}, "reasons": []}
    assert "No retained address" in kyt_report.factor_explanations(section)[0]["explanation"]
    section.update(result="Legacy Clean", data_gaps=["missing"], coverage={"statement": "Unknown result"})
    result, gaps = kyt_report.factor_explanations(section)
    assert result["explanation"] == "Unknown result"
    assert gaps["evidence"] == ["/screening/data_gaps/0"]
