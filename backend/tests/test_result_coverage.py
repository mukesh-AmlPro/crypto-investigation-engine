"""Unknown versus low risk on export surfaces (S7.21.05). All data is TEST FIXTURE data."""
import csv
import io

import pytest

from app.intel import kyt_report, result_coverage, screening_case_evidence, screening_queue
from tests.test_kyt_report import fake, report, result_id, screen  # noqa: F401  (fixture reused)
from tests.test_screening import CLEAN, SANCTIONED


@pytest.mark.parametrize("status,read,state", [
    ("Official Sanctions Match", True, "finding"),
    ("Verified Illicit Attribution", None, "finding"),
    ("High-Risk Exposure", None, "finding"),
    ("Suspicious / Under Review", None, "finding"),
    ("Insufficient Data", True, "insufficient"),
    ("No Direct Match Found", True, "no_direct_match"),
    ("No Direct Match Found", None, "no_direct_match"),
    ("No Direct Match Found", False, "no_direct_match_partial"),
    ("Low Risk", True, "unrecognized"),
    ("", True, "unrecognized"),
    (None, None, "unrecognized"),
    ("   ", None, "unrecognized"),
])
def test_every_saved_result_maps_to_one_coverage_state(status, read, state):
    c = result_coverage.coverage(status, transactions_read=read)
    assert c["state"] == state
    assert c["known_result"] is (state != "unrecognized")
    if state != "finding":
        assert "not low risk" in c["statement"] or "not as clean or low risk" in c["statement"]


def test_findings_follow_the_queue_order_and_nothing_else_is_a_finding():
    assert result_coverage.FINDINGS == {k for k, v in screening_queue.PRIORITY.items() if v <= 4}
    assert set(screening_queue.PRIORITY) <= result_coverage.FINDINGS | {"Insufficient Data", "No Direct Match Found"}


def test_unrecognized_value_is_quoted_bounded_and_never_formatted():
    c = result_coverage.coverage("{gap} " + "x" * 500)
    assert c["state"] == "unrecognized" and "{gap}" in c["statement"] and len(c["statement"]) < 300


def _row(status, complete):
    return {"id": "a" * 36, "network": "bitcoin", "address": "TESTFIXTUREADDR", "status": status, "complete": complete,
            "reasons_json": "[]", "gaps_json": "[]", "methodology_version": "screening-0.1",
            "sanctions_snapshot_id": None, "created_at": "2026-12-19T00:00:00+00:00"}


@pytest.mark.parametrize("status,complete,state", [
    ("No Direct Match Found", 0, "no_direct_match_partial"),
    ("Insufficient Data", 1, "insufficient"),
    ("Legacy Clean", 1, "unrecognized"),
])
def test_case_evidence_and_report_state_unknown_coverage_first(status, complete, state):
    statement = result_coverage.coverage(status, transactions_read=bool(complete))["statement"]
    fields = screening_case_evidence.evidence_fields("address", _row(status, complete))
    assert fields["limitations"].startswith(statement)
    rep = kyt_report.build("address", _row(status, complete), [], {"email": "t@example.test"}, "2026-12-19T00:00:00+00:00")
    assert rep["screening"]["coverage"]["state"] == state
    assert rep["limitations"][len(kyt_report.GENERAL_LIMITS)] == statement
    assert kyt_report.digest(rep) == rep["content_sha256"]


def test_exported_reports_carry_coverage_in_json_and_csv():
    screen(SANCTIONED)
    screen(CLEAN, check_exposure=False)
    d = report("address", result_id(SANCTIONED)).json()
    assert d["report_version"] == "kyt-report-4" and d["screening"]["coverage"]["state"] == "finding"
    clean = report("address", result_id(CLEAN)).json()["screening"]["coverage"]
    assert clean["state"] in ("no_direct_match_partial", "insufficient") and "not low risk" in clean["statement"]
    rows = list(csv.reader(io.StringIO(report("address", result_id(CLEAN), "csv").text)))
    assert ("screening", "coverage.state", clean["state"]) in [tuple(r) for r in rows]
