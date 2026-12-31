"""S7.23 reviews of stored risk scores: feedback and four-eyes override review. All rows are TEST FIXTURE data."""
import sqlite3
import uuid

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import risk_history, risk_reviews
from app.main import app
from tests.test_screening_queue import become

client = TestClient(app)
REASON = "TEST FIXTURE: the label is a community report only"


@pytest.fixture(autouse=True)
def users():
    previous = app.dependency_overrides.get(get_current_user)
    become("reviewer-b")
    become("other-tenant", tenant_id="tenant-2")
    become("reviewer-a")
    yield
    if previous is None:
        app.dependency_overrides.pop(get_current_user, None)
    else:
        app.dependency_overrides[get_current_user] = previous


def stored(band="High", version="risk-test", scope="wallet", tenant="default", score=65.0):
    aid = str(uuid.uuid4())
    with connect() as db:
        risk_history.ensure_schema(db)
        db.execute("""INSERT INTO wallet_risk_assessments (id,tenant_id,network,address,address_key,methodology_version,score,band,assessment_json,created_at,assessment_scope)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (aid, tenant, "bitcoin", "TEST-FIXTURE-" + aid, "TEST-FIXTURE-" + aid, version, score, band, "{}", "2026-12-31T00:00:00+00:00", scope))
        db.commit()
    return aid


def review(aid, verdict="too_high", band="Medium", status=201, reason=REASON):
    r = client.post("/api/v1/risk-models/reviews", json={"assessment_id": aid, "verdict": verdict, "proposed_band": band, "reason": reason})
    assert r.status_code == status, r.text
    return r.json()


def decide(rid, decision="confirmed", status=200):
    r = client.post(f"/api/v1/risk-models/reviews/{rid}/decision", json={"decision": decision, "note": "TEST FIXTURE decision"})
    assert r.status_code == status, r.text
    return r.json()


def test_disagreement_waits_for_a_second_person_and_the_stored_score_is_unchanged():
    aid = stored()
    r = review(aid)
    assert r["status"] == "awaiting_second_review" and r["stored_band"] == "High" and r["methodology_version"] == "risk-test"
    assert "does not change the stored score" in r["note"]
    assert "second person" in decide(r["id"], status=403)["detail"]
    listed = client.get("/api/v1/risk-models/reviews", params={"assessment_id": aid}).json()["items"]
    assert [i["you_can_decide"] for i in listed] == [False]
    become("reviewer-b")
    assert client.get("/api/v1/risk-models/reviews", params={"status": "awaiting_second_review"}).json()["items"][0]["you_can_decide"] is True
    done = decide(r["id"])
    assert done["status"] == "confirmed" and done["decided_by"] == "reviewer-b@example.test"
    assert decide(r["id"], "rejected", status=409)["detail"].startswith("This review is confirmed")
    with connect() as db:
        a = db.execute("SELECT band, score FROM wallet_risk_assessments WHERE id=?", (aid,)).fetchone()
        assert (a["band"], a["score"]) == ("High", 65.0)
        actions = [x["action"] for x in db.execute("SELECT action FROM audit_log WHERE target_id=?", (aid,))]
    assert "risk_score.review" in actions and "risk_score.review_decision" in actions


def test_agreeing_is_recorded_at_once_and_names_no_band():
    aid = stored("Medium")
    assert review(aid, "agree", None)["status"] == "recorded"
    assert review(aid, "agree", None, status=409)["detail"] == "You have already reviewed this assessment"
    assert review(stored(), "agree", "Low", status=422)


@pytest.mark.parametrize("stored_band,verdict,band", [("High", "too_high", "Critical"), ("High", "too_low", "Medium"), ("High", "too_high", "High"),
                                                      ("Low", "too_high", "Low"), ("Medium", "too_low", None)])
def test_proposed_band_must_be_on_the_side_of_the_verdict(stored_band, verdict, band):
    review(stored(stored_band), verdict, band, status=422)


def test_unscored_assessments_other_organisations_and_bad_input_are_refused():
    assert "missing evidence is not a score" in review(stored("Insufficient data", score=None), "too_low", "Medium", status=422)["detail"]
    theirs = stored(tenant="tenant-2")
    assert review(theirs, status=404)["detail"] == "Assessment not found"
    mine = review(stored())
    become("other-tenant", tenant_id="tenant-2")
    assert decide(mine["id"], status=404)["detail"] == "Review not found"
    assert client.get("/api/v1/risk-models/reviews").json()["items"] == []
    assert client.get("/api/v1/risk-models/reviews/summary").json()["versions"] == []
    become("reviewer-a")
    review(stored(), "too_high", "Extreme", status=422)
    review(stored(), reason="short", status=422)
    bad = client.post("/api/v1/risk-models/reviews", json={"assessment_id": stored(), "verdict": "agree", "reason": REASON, "score": 1})
    assert bad.status_code == 422


def test_rows_are_decided_once_and_never_deleted():
    rid = review(stored())["id"]
    with connect() as db:
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("UPDATE risk_score_reviews SET proposed_band='Low' WHERE id=?", (rid,))
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("DELETE FROM risk_score_reviews WHERE id=?", (rid,))


def test_summary_counts_final_judgements_per_version_and_hides_small_shares():
    for _ in range(4):
        review(stored(version="risk-a"), "agree", None)
    pending = review(stored(version="risk-a"))
    rejected = review(stored(version="risk-a"), "too_low", "Critical")
    s = client.get("/api/v1/risk-models/reviews/summary").json()
    a = s["versions"][0]
    assert (a["judged_assessments"], a["awaiting_second_review"], a["disagreement_percent"]) == (4, 2, None) and "Fewer than 5" in a["why_no_share"]
    become("reviewer-b")
    decide(pending["id"])
    decide(rejected["id"], "rejected")
    a = client.get("/api/v1/risk-models/reviews/summary").json()["versions"][0]
    assert (a["reviews"], a["judged_assessments"], a["agree"], a["too_high"], a["too_low"], a["rejected"], a["awaiting_second_review"]) == (6, 5, 4, 1, 0, 1, 0)
    assert a["disagreement_percent"] == 20.0 and a["methodology_version"] == "risk-a" and a["scope"] == "wallet"
    assert s["min_judged"] == risk_reviews.MIN_JUDGED and "not calibration" in s["note"]


def test_sign_in_is_required():
    app.dependency_overrides.pop(get_current_user, None)
    assert TestClient(app).get("/api/v1/risk-models/reviews/summary").status_code == 401
