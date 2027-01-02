"""KYT dispositions and analyst-approved risk decision records (S7.21.08/.09). All data is TEST FIXTURE data."""
import csv
import io
import json
from datetime import datetime, timedelta, timezone
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import kyt_decisions, kyt_report
from app.main import app
from tests.test_kyt_report import fake, report, result_id, screen  # noqa: F401  (autouse fixture)
from tests.test_screening import CLEAN, SANCTIONED, SCAMMER
from tests.test_screening_queue import become
from tests.test_transfer_screenings import DEPOSIT, Chain as TransferChain, deposit, withdrawal

client = TestClient(app)
RATIONALE = "TEST FIXTURE rationale"


@pytest.fixture(autouse=True)
def analyst():
    previous = app.dependency_overrides.get(get_current_user)
    become("analyst-a")
    become("approver-b")
    become("other-tenant", tenant_id="tenant-2")
    become("analyst-a")
    yield
    if previous is None:
        app.dependency_overrides.pop(get_current_user, None)
    else:
        app.dependency_overrides[get_current_user] = previous


def decide(kind, sid, decision="accept_risk", status=201, **extra):
    if decision == "accept_risk":
        extra.setdefault("valid_until", (datetime.now(timezone.utc).date() + timedelta(days=30)).isoformat())
    r = client.post("/api/v1/intel/screen/decisions", json={"kind": kind, "screening_id": sid, "decision": decision,
                                                             "rationale": RATIONALE, **extra})
    assert r.status_code == status, r.text
    return r.json()


def approve(did, outcome="approved", status=201, comment="TEST FIXTURE approval"):
    r = client.post(f"/api/v1/intel/screen/decisions/{did}/approval", json={"outcome": outcome, "comment": comment})
    assert r.status_code == status, r.text
    return r.json()


def listing(**params):
    r = client.get("/api/v1/intel/screen/decisions", params=params)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def test_accepting_risk_on_a_finding_needs_a_second_person_and_stays_awaiting_until_approved():
    screen(SANCTIONED)
    rid = result_id(SANCTIONED)
    refused = decide("address", rid, status=422)
    assert "second person" in refused["detail"]
    decide("address", rid, approver_email="analyst-a@example.test", status=422)  # not yourself
    decide("address", rid, approver_email="other-tenant@example.test", status=422)  # not another organisation
    d = decide("address", rid, approver_email="APPROVER-B@example.test")
    assert (d["state"], d["approval_required"], d["approver"]) == ("awaiting_approval", True, "approver-b@example.test")
    assert d["screening_result"] == "Official Sanctions Match"
    assert d["screening"]["address"] == SANCTIONED and d["screening"]["limitations"]
    assert d["screening_sha256"] == kyt_decisions.screening_sha256(d["screening"])
    assert "not proof" in d["note"]

    approve(d["id"], status=404)  # the analyst cannot approve their own decision
    become("approver-b")
    waiting = listing(awaiting="me")
    assert [x["id"] for x in waiting] == [d["id"]]
    assert waiting[0]["screening"]["result"] == "Official Sanctions Match"  # the approver sees what was decided on
    done = approve(d["id"], comment="Checked the fixture evidence")
    assert done["state"] == "approved" and done["approval"]["by"] == "approver-b@example.test"
    approve(d["id"], "declined", status=409)  # once only
    assert listing(awaiting="me") == []
    become("other-tenant", tenant_id="tenant-2")
    approve(d["id"], status=404)

    become("analyst-a")
    mine = listing(kind="address", screening_id=rid)
    assert [(x["state"], x["approval"]["comment"]) for x in mine] == [("approved", "Checked the fixture evidence")]
    with connect() as db:
        actions = [r[0] for r in db.execute("SELECT action FROM audit_log WHERE action LIKE 'screening.decision%' "
                                            "ORDER BY seq")]
    assert actions == ["screening.decision_recorded", "screening.decision_approval_recorded"]


def test_declined_approval_and_decisions_that_need_no_approval():
    screen(SANCTIONED)
    rid = result_id(SANCTIONED)
    held = decide("address", rid, "hold")
    assert (held["state"], held["approval_required"]) == ("recorded", False)
    esc = decide("address", rid, "escalate", approver_email="approver-b@example.test")
    assert (esc["state"], esc["approval_required"]) == ("awaiting_approval", False)
    become("approver-b")
    assert approve(esc["id"], "declined")["state"] == "approval_declined"


def test_clean_complete_screening_can_be_accepted_alone_but_an_incomplete_one_cannot():
    screen(CLEAN)
    assert decide("address", result_id(CLEAN))["state"] == "recorded"
    screen(CLEAN, check_exposure=False)  # transactions not read: not a complete check
    with connect() as db:
        latest = db.execute("SELECT id FROM screening_results WHERE complete=0 ORDER BY created_at DESC").fetchone()[0]
    decide("address", latest, status=422)
    assert kyt_decisions.needs_approval("address", {"result": "Insufficient Data"}, "accept_risk")
    assert kyt_decisions.needs_approval("address", {"result": "Some future status"}, "accept_risk")
    assert not kyt_decisions.needs_approval("address", {"result": "Official Sanctions Match"}, "reject")


def test_transfer_needing_review_needs_approval_and_other_users_screenings_answer_like_missing():
    TransferChain.rows = [(SCAMMER, DEPOSIT, "0.5", "BTC")]
    dep = deposit()["saved"]["id"]
    decide("deposit", dep, status=422)
    decide("withdrawal", dep, "reject", status=404)  # a deposit record is not a withdrawal record
    assert decide("deposit", dep, "reject")["state"] == "recorded"
    wd = withdrawal(CLEAN)["saved"]["id"]
    become("approver-b")
    decide("withdrawal", wd, "reject", status=404)  # someone else's screening
    assert listing() == []


def test_records_are_append_only_and_bound_to_the_saved_screening():
    screen(SANCTIONED)
    d = decide("address", result_id(SANCTIONED), "reject")
    with connect() as db:
        for sql in ("UPDATE kyt_decisions SET decision='accept_risk'", "DELETE FROM kyt_decisions"):
            with pytest.raises(sqlite3.DatabaseError, match="append-only"):
                db.execute(sql)
    tampered = {**d["screening"], "result": "No Direct Match Found"}
    assert kyt_decisions.screening_sha256(tampered) != d["screening_sha256"]


def test_validation_rejects_blank_rationale_unknown_decision_and_half_filters():
    screen(SANCTIONED)
    rid = result_id(SANCTIONED)
    decide("address", rid, "reject", status=422, rationale="   ")
    decide("address", rid, "release_funds", status=422)
    r = client.get("/api/v1/intel/screen/decisions", params={"kind": "address"})
    assert r.status_code == 422
    d = decide("address", rid, "escalate", approver_email="approver-b@example.test")
    become("approver-b")
    approve(d["id"], comment="  ", status=422)


def test_kyt_report_lists_decisions_with_their_approval_state():
    screen(SANCTIONED)
    rid = result_id(SANCTIONED)
    d = decide("address", rid, approver_email="approver-b@example.test")
    decide("address", rid, "hold", rationale="=cmd|' /C calc'!A0")
    become("approver-b")
    approve(d["id"])
    become("analyst-a")
    rep = report("address", rid).json()
    assert rep["report_version"] == "kyt-report-4"
    assert [(x["decision"], x["state"]) for x in rep["risk_decisions"]] == [("accept_risk", "approved"),
                                                                             ("hold", "recorded")]
    assert kyt_report.digest(rep) == rep["content_sha256"]
    rows = list(csv.reader(io.StringIO(report("address", rid, "csv").text)))
    values = [v for s, f, v in rows[1:] if s == "risk_decision" and f.endswith("rationale")]
    assert values[1].startswith("'=")
    with connect() as db:
        details = json.loads(db.execute("SELECT details_json FROM audit_log WHERE action='screening.report_exported' "
                                        "ORDER BY seq DESC LIMIT 1").fetchone()[0])
    assert details["risk_decisions"] == 2
