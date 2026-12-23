"""S8.19.11 report comparison: authenticity first, then changes matched by identifier. TEST FIXTURE reports."""
import copy

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import report_compare as rc
from app.auth import get_current_user
from app.db import connect
from app.main import app
from app.report_signing import recompute_content_hash, sign_report

USER = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


def _report(at="2026-12-01T00:00:00+00:00", rid="RPT-1", **over):
    r = {"report_id": rid, "generated_at": at, "case": {"id": "C1", "title": "T", "status": "open"},
         "wallets": [{"network": "ethereum", "address": "0xa", "score": 40}, {"network": "ethereum", "address": "0xb", "score": 5}],
         "transactions": [{"network": "ethereum", "tx_hash": "0x1", "note": ""}], "limitations": ["one", "two"], "timeline": [], **over}
    r["content_sha256"] = recompute_content_hash(r)
    return r


def _later(**over):
    return _report("2026-12-09T00:00:00+00:00", "RPT-2", **over)


def _changes(d):
    return {(c["section"], c["path"], c["change"], c["before"], c["after"]) for c in d["changes"]}


def test_changes_are_matched_by_identifier_not_by_position():
    later = _later(case={"id": "C1", "title": "T", "status": "closed"}, limitations=["two", "three"],
                   wallets=[{"network": "ethereum", "address": "0xc", "score": 1}, {"network": "ethereum", "address": "0xa", "score": 90}],
                   transactions=[{"network": "ethereum", "tx_hash": "0x1", "note": ""}, {"network": "ethereum", "tx_hash": "0x2", "note": "n"}])
    d = rc.compare(_report(), later)
    assert ("case", "status", "changed", "open", "closed") in _changes(d) and ("wallets", "ethereum 0xa › score", "changed", "40", "90") in _changes(d)
    assert {(c["section"], c["path"], c["change"]) for c in d["changes"]} == {
        ("case", "status", "changed"), ("wallets", "ethereum 0xa › score", "changed"), ("wallets", "ethereum 0xb", "removed"), ("wallets", "ethereum 0xc", "added"),
        ("transactions", "0x2", "added"), ("limitations", "", "removed"), ("limitations", "", "added")}
    assert d["total_changes"] == 7 and not d["identical"] and any("not signed" in w for w in d["warnings"])


def test_same_content_is_identical_even_with_new_report_ids_and_export_events():
    d = rc.compare(_report(), _later(timeline=[{"event_type": "report_generated", "created_at": "x"}]))
    assert d["identical"] and d["changes"] == []


def test_only_a_real_change_of_order_is_reported_as_reordered():
    d = rc.compare(_report(), _later(limitations=["two", "one"]))
    assert [(c["section"], c["change"]) for c in d["changes"]] == [("limitations", "reordered")]


def test_edited_files_different_documents_and_non_reports_are_refused():
    edited = _later()
    edited["wallets"][0]["score"] = 0
    forensic = {"title": "AMLPro forensic evidence report", "report_id": "F", "network": "tron", "seed": "T1", "generated_at": "x"}
    forensic["content_sha256"] = recompute_content_hash(forensic)
    for a, b, text in ((_report(), edited, "later file cannot be compared"), (edited, _report(), "earlier file cannot"), (_report(), forensic, "different documents"),
                       (_report(), {"x": 1}, "not an AMLPro report"), (_report(), None, "later file")):
        with pytest.raises(HTTPException) as exc:
            rc.compare(a, b)
        assert exc.value.status_code == 422 and text in exc.value.detail


def test_wrong_order_and_another_case_are_pointed_out():
    d = rc.compare(_later(), _report(case={"id": "C9", "title": "T", "status": "open"}))
    assert any("different subjects" in w for w in d["warnings"]) and any("Swap them" in w for w in d["warnings"])


def test_signed_reports_are_shown_as_signed_and_values_that_only_look_equal_still_differ():
    a, b = _report(), _later(flag=True)
    a["flag"] = 1
    a["content_sha256"] = recompute_content_hash(a)
    with connect() as db:
        sign_report(db, a, "C1")
        sign_report(db, b, "C1")
    d = rc.compare(a, b)
    assert d["earlier"]["verdict"] == d["later"]["verdict"] == "authentic" and d["warnings"] == []
    assert _changes(d) == {("flag", "", "changed", "1", "true")}


def test_long_lists_are_capped_and_say_so():
    many = [{"network": "ethereum", "tx_hash": f"0x{i}", "note": ""} for i in range(700)]
    d = rc.compare(_report(), _later(transactions=many))
    assert d["truncated"] and len(d["changes"]) == rc.MAX_CHANGES and d["total_changes"] == 699


def test_route_needs_sign_in_validates_and_audits_without_storing(monkeypatch):
    client = TestClient(app)
    url, body = "/api/v1/reports/compare", {"earlier": _report(), "later": _later()}
    app.dependency_overrides.pop(get_current_user, None)
    assert client.post(url, json=body).status_code == 401
    app.dependency_overrides[get_current_user] = lambda: USER
    assert client.post(url, json=body).json()["identical"] is True
    for bad in ([], {"earlier": _report()}, {**body, "extra": 1}):
        assert client.post(url, json=copy.deepcopy(bad)).status_code == 422
    assert client.post(url, content=b"{").status_code == 422
    assert client.post(url, content=b"[" * 200_000).status_code == 422
    monkeypatch.setattr(rc, "MAX_DOCUMENT_BYTES", 100)
    assert client.post(url, json=body).status_code == 413
    with connect() as db:
        rows = db.execute("SELECT details_json FROM audit_log WHERE action='report.compared'").fetchall()
    assert len(rows) == 1 and "0xa" not in rows[0][0]
