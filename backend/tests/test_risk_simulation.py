"""S7.23 risk policy simulation on stored wallet assessments. All inputs are the synthetic golden cases or TEST FIXTURE rows."""
import json
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import risk, risk_history, risk_simulation
from app.main import app
from tests.test_screening_queue import become

sys.path.insert(0, str(Path(__file__).parent / "golden"))
from risk_harness import CASES, run  # noqa: E402

client = TestClient(app)
# each sums to 100, like the running weights, so the "half of the weight" rule means the same in both
CANDIDATES = [
    {"sanctions": 40, "exposure": 20, "behaviour": 5, "attribution": 15, "source_reliability": 5, "relationships": 10, "recency": 5},
    {"sanctions": 10, "exposure": 10, "behaviour": 40, "attribution": 10, "source_reliability": 20, "relationships": 5, "recency": 5},
    {"sanctions": 25, "exposure": 35, "behaviour": 0, "attribution": 25, "source_reliability": 0, "relationships": 10, "recency": 5},
]


@pytest.fixture(autouse=True)
def user():
    previous = app.dependency_overrides.get(get_current_user)
    become("simulation-user")
    yield
    if previous is None:
        app.dependency_overrides.pop(get_current_user, None)
    else:
        app.dependency_overrides[get_current_user] = previous


def store(assessment, tenant="default", version=None, band=None, address=None):
    address = address or "TEST-FIXTURE-" + uuid.uuid4().hex
    with connect() as db:
        risk_history.ensure_schema(db)
        db.execute("""INSERT INTO wallet_risk_assessments (id,tenant_id,network,address,address_key,methodology_version,score,band,assessment_json,created_at,assessment_scope)
                      VALUES (?,?,?,?,?,?,?,?,?,?,'wallet')""",
                   (str(uuid.uuid4()), tenant, "bitcoin", address, address, version or assessment.get("methodology_version", risk.METHODOLOGY_VERSION),
                    assessment.get("score"), band or assessment["band"], json.dumps(assessment), "2026-12-31T00:00:00+00:00"))
        db.commit()
    return address


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_running_policy_reproduces_every_golden_band(case):
    stored = run(case)
    score, band, _ = risk_simulation.rescore(stored, risk_simulation.running_policy())
    assert band == stored["band"] and score == stored["score"], case["id"]


@pytest.mark.parametrize("weights", CANDIDATES)
def test_candidate_weights_agree_with_the_scoring_code(weights, monkeypatch):
    """Rescoring stored factors must give what the real model would give with those weights, unless the wallet is flagged uncertain."""
    stored = [run(case) for case in CASES]
    monkeypatch.setattr(risk, "WEIGHTS", weights)
    truth = [run(case) for case in CASES]
    policy = {"weights": weights, "bands": risk_simulation.running_policy()["bands"]}
    checked = 0
    for case, old, new in zip(CASES, stored, truth):
        score, band, uncertain = risk_simulation.rescore(old, policy)
        if uncertain:
            assert score is not None and band in risk_simulation.BAND_NAMES  # flagged, may be too low
            continue
        assert band == new["band"], f"{case['id']}: simulated {band} ({score}), model {new['band']} ({new['score']})"
        checked += 1
    assert checked >= len(CASES) // 2


def test_band_limits_move_bands_and_stay_four():
    assessment = run(next(c for c in CASES if c["expect"] == ["Medium"]))
    _, band, _ = risk_simulation.rescore(assessment, {"weights": dict(risk.WEIGHTS), "bands": {"Medium": 10, "High": assessment["score"], "Critical": 99}})
    assert band == "High"
    assert risk_simulation.band_of(0, {"Medium": 1, "High": 2, "Critical": 3}) == "Low"


def test_endpoint_counts_moves_only_for_the_running_version_of_the_own_organisation():
    medium = run(next(c for c in CASES if c["expect"] == ["Medium"]))
    critical = run(CASES[0])
    insufficient = run(next(c for c in CASES if c["expect"] == ["Insufficient data"]))
    moved = store(medium)
    store(critical)
    store(insufficient)
    store(medium, version="risk-0.5-older")                   # other version: skipped
    store(medium, tenant="tenant-2")                          # other organisation: never read
    store({"factors": [], "band": "Low"})                     # unreadable
    older = store(critical, address="TEST-FIXTURE-latest-wins")
    store(medium, address=older)                              # newest row of that wallet is the one used
    r = client.post("/api/v1/risk-models/awrm/simulate", json={"candidate": {"bands": {"Medium": 10, "High": medium["score"], "Critical": 90}}})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["version"] == risk.METHODOLOGY_VERSION and d["candidate"]["weights"] == risk.WEIGHTS
    assert d["wallets"] == 4 and d["other_versions"] == 1 and d["unreadable"] == 1
    assert d["reproduced"] == {**d["reproduced"], "same_band": 4, "different_band": 0}
    assert d["before"]["Medium"] == 2 and d["before"]["Critical"] == 1 and d["before"]["Insufficient data"] == 1
    assert d["after"]["High"] == 2 and d["after"]["Critical"] == 1
    assert d["moved"] == [{"from": "Medium", "to": "High", "wallets": 2}] and d["same_band"] == 2
    assert moved in {x["address"] for x in d["examples"]} and "not which policy is right" in d["note"]
    with connect() as db:
        row = db.execute("SELECT details_json FROM audit_log WHERE action='risk_model.simulated' ORDER BY rowid DESC LIMIT 1").fetchone()
    assert row is not None and json.loads(row[0])["moved"] == 2
    # the stored rows are untouched
    with connect() as db:
        assert db.execute("SELECT band FROM wallet_risk_assessments WHERE address=?", (moved,)).fetchone()[0] == "Medium"


def test_no_stored_scores_gives_an_empty_answer():
    become("empty-org", tenant_id="tenant-empty")
    d = client.post("/api/v1/risk-models/awrm/simulate", json={}).json()
    assert d["wallets"] == 0 and d["moved"] == [] and d["running"] == risk_simulation.running_policy()


@pytest.mark.parametrize("body", [
    {"candidate": {"weights": {"sanctions": 100}}},
    {"candidate": {"weights": {k: 0 for k in risk.WEIGHTS}}},
    {"candidate": {"weights": {**risk.WEIGHTS, "sanctions": 101}}},
    {"candidate": {"bands": {"Medium": 60, "High": 25, "Critical": 90}}},
    {"candidate": {"bands": {"Medium": 25, "High": 60, "Critical": 90, "Severe": 95}}},
    {"candidate": {"bands": {"Medium": 0, "High": 60, "Critical": 90}}},
    {"candidate": {}, "extra": 1},
])
def test_bad_policies_are_refused(body):
    assert client.post("/api/v1/risk-models/awrm/simulate", json=body).status_code == 422


def test_sign_in_required():
    app.dependency_overrides.pop(get_current_user, None)
    assert client.post("/api/v1/risk-models/awrm/simulate", json={}).status_code == 401
