"""S7.23 backtest of a wallet risk policy against confirmed human judgements. Synthetic golden cases and TEST FIXTURE rows only."""
import json
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import risk, risk_history
from app.main import app
from tests.test_screening_queue import become

sys.path.insert(0, str(Path(__file__).parent / "golden"))
from risk_harness import CASES, run  # noqa: E402

client = TestClient(app)
MEDIUM = run(next(c for c in CASES if c["expect"] == ["Medium"]))
CRITICAL = run(CASES[0])


@pytest.fixture(autouse=True)
def user():
    previous = app.dependency_overrides.get(get_current_user)
    yield
    if previous is None:
        app.dependency_overrides.pop(get_current_user, None)
    else:
        app.dependency_overrides[get_current_user] = previous


def store(assessment, tenant, version=None):
    assessment_id = str(uuid.uuid4())
    address = "TEST-FIXTURE-" + uuid.uuid4().hex
    with connect() as db:
        risk_history.ensure_schema(db)
        db.execute("""INSERT INTO wallet_risk_assessments (id,tenant_id,network,address,address_key,methodology_version,score,band,assessment_json,created_at,assessment_scope)
                      VALUES (?,?,?,?,?,?,?,?,?,?,'wallet')""",
                   (assessment_id, tenant, "bitcoin", address, address, version or risk.METHODOLOGY_VERSION, assessment.get("score"),
                    assessment["band"], json.dumps(assessment), "2026-12-31T00:00:00+00:00"))
        db.commit()
    return assessment_id


def review(tenant, assessment_id, verdict="agree", band=None, decision=None):
    become(f"{tenant}-a", tenant_id=tenant)
    r = client.post("/api/v1/risk-models/reviews", json={"assessment_id": assessment_id, "verdict": verdict, "proposed_band": band,
                                                         "reason": "TEST FIXTURE judgement of the evidence"})
    assert r.status_code == 201, r.text
    if decision:
        become(f"{tenant}-b", tenant_id=tenant)
        assert client.post(f"/api/v1/risk-models/reviews/{r.json()['id']}/decision",
                           json={"decision": decision, "note": "TEST FIXTURE decision"}).status_code == 200
    become(f"{tenant}-a", tenant_id=tenant)


def backtest(candidate=None):
    r = client.post("/api/v1/risk-models/awrm/backtest", json={"candidate": candidate or {}})
    assert r.status_code == 200, r.text
    return r.json()


def test_only_final_judgements_of_the_running_version_and_own_organisation_count():
    t = "bt-org-" + uuid.uuid4().hex[:6]
    agreed = store(MEDIUM, t)
    review(t, agreed)                                             # human: Medium
    raised = store(MEDIUM, t)
    review(t, raised, "too_low", "High", "confirmed")             # human: High
    review(t, store(MEDIUM, t), "too_low", "High", "rejected")    # rejected: not counted
    review(t, store(MEDIUM, t), "too_high", "Low")                # awaiting a second person: not counted
    review(t, store(CRITICAL, t))                                 # human: Critical
    review(t, store(MEDIUM, t, version="risk-0.5-older"))         # other version
    other = "bt-other-" + uuid.uuid4().hex[:6]
    review(other, store(MEDIUM, other), "too_low", "High", "confirmed")
    become(f"{t}-a", tenant_id=t)

    d = backtest()
    assert d["judged"] == 3 and d["other_versions"] == 1 and d["unreadable"] == 0
    assert d["running_policy"] == {"match": 2, "match_percent": None}
    assert d["candidate_policy"]["match"] == 2 and d["fixed"] == 0 and d["broken"] == 0
    assert "Fewer than 5" in d["why_no_share"] and "not a random sample" in d["note"]

    # raising High to the medium score puts both Medium wallets in High: one now matches the confirmed High, one no longer matches Medium
    d = backtest({"bands": {"Medium": 10, "High": MEDIUM["score"], "Critical": 90}})
    assert d["candidate_policy"] == {"match": 2, "match_percent": None, "higher": 1, "lower": 0, "insufficient": 0}
    assert d["fixed"] == 1 and d["broken"] == 1
    by_id = {x["assessment_id"]: x for x in d["examples"]}
    assert by_id[raised]["human_band"] == "High" and by_id[raised]["running_band"] == "Medium" and by_id[raised]["candidate_band"] == "High"
    assert by_id[agreed]["human_band"] == "Medium" and by_id[agreed]["candidate_band"] == "High"
    with connect() as db:
        row = db.execute("SELECT details_json FROM audit_log WHERE action='risk_model.backtested' ORDER BY rowid DESC LIMIT 1").fetchone()
        assert json.loads(row[0])["candidate_match"] == 2
        # nothing stored is changed
        assert db.execute("SELECT band FROM wallet_risk_assessments WHERE id=?", (raised,)).fetchone()[0] == "Medium"

    # shares appear from five judged assessments
    review(t, store(CRITICAL, t))
    review(t, store(CRITICAL, t))
    d = backtest({"bands": {"Medium": 10, "High": MEDIUM["score"], "Critical": 90}})
    assert d["judged"] == 5 and "why_no_share" not in d
    assert d["running_policy"]["match_percent"] == 80.0 and d["candidate_policy"]["match_percent"] == 80.0


def test_latest_final_judgement_of_an_assessment_counts_once():
    t = "bt-latest-" + uuid.uuid4().hex[:6]
    a = store(MEDIUM, t)
    review(t, a)
    become(f"{t}-c", tenant_id=t)
    r = client.post("/api/v1/risk-models/reviews", json={"assessment_id": a, "verdict": "too_low", "proposed_band": "Critical",
                                                         "reason": "TEST FIXTURE second judgement"})
    become(f"{t}-b", tenant_id=t)
    client.post(f"/api/v1/risk-models/reviews/{r.json()['id']}/decision", json={"decision": "confirmed", "note": "TEST FIXTURE"})
    d = backtest()
    assert d["judged"] == 1 and d["running_policy"]["match"] == 0
    assert d["examples"][0]["human_band"] == "Critical"


def test_saved_profile_version_is_backtested_and_other_organisations_cannot_run_it():
    t = "bt-prof-" + uuid.uuid4().hex[:6]
    review(t, store(MEDIUM, t), "too_low", "High", "confirmed")
    policy = {"weights": dict(risk.WEIGHTS), "bands": {"Medium": 10, "High": MEDIUM["score"], "Critical": 90}}
    r = client.post("/api/v1/risk-models/profiles", json={"name": "TEST FIXTURE strict", "note": "TEST FIXTURE profile", "policy": policy})
    assert r.status_code in (200, 201), r.text
    pid = r.json()["id"]
    d = client.post(f"/api/v1/risk-models/profiles/{pid}/versions/1/backtest")
    assert d.status_code == 200, d.text
    d = d.json()
    assert d["profile"]["name"] == "TEST FIXTURE strict" and d["profile"]["same_model_version"] is True
    assert d["judged"] == 1 and d["fixed"] == 1 and d["candidate_policy"]["match"] == 1
    assert client.post(f"/api/v1/risk-models/profiles/{pid}/versions/9/backtest").status_code == 404
    become("bt-outsider", tenant_id="bt-outsider-org")
    assert client.post(f"/api/v1/risk-models/profiles/{pid}/versions/1/backtest").status_code == 404


def test_empty_organisation_and_bad_policy_and_sign_in():
    become("bt-empty", tenant_id="bt-empty-org")
    d = backtest()
    assert d["judged"] == 0 and d["examples"] == [] and d["running_policy"]["match_percent"] is None
    assert client.post("/api/v1/risk-models/awrm/backtest", json={"candidate": {"bands": {"Medium": 60, "High": 25, "Critical": 90}}}).status_code == 422
    app.dependency_overrides.pop(get_current_user, None)
    assert client.post("/api/v1/risk-models/awrm/backtest", json={}).status_code == 401
