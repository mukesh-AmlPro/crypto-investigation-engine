"""S7.23 saved wallet risk profiles. All inputs are the synthetic golden cases or TEST FIXTURE rows."""
import json
import sqlite3
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import risk, risk_profiles, risk_simulation
from app.main import app
from tests.test_risk_simulation import store
from tests.test_screening_queue import become

sys.path.insert(0, str(Path(__file__).parent / "golden"))
from risk_harness import CASES, run  # noqa: E402

client = TestClient(app)
URL = "/api/v1/risk-models/profiles"


@pytest.fixture(autouse=True)
def user():
    previous = app.dependency_overrides.get(get_current_user)
    become("profile-user", tenant_id="tenant-profiles-" + uuid.uuid4().hex[:8])
    yield
    if previous is None:
        app.dependency_overrides.pop(get_current_user, None)
    else:
        app.dependency_overrides[get_current_user] = previous


def tenant():
    return app.dependency_overrides[get_current_user]()["tenant_id"]


def save(name="Stricter exposure", note="TEST FIXTURE: try a higher exposure weight", **policy):
    return client.post(URL, json={"name": name, "note": note, "policy": policy})


def test_saving_keeps_the_whole_policy_and_versions_each_change():
    r = save(bands={"Medium": 20, "High": 55, "Critical": 90})
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["version"] == 1 and first["saved_with_version"] == risk.METHODOLOGY_VERSION
    assert first["policy"]["weights"] == risk.WEIGHTS  # the missing part is filled from the running policy
    assert first["policy_sha256"] == risk_profiles.policy_hash(first["policy"]) and "does not change how AMLPro scores" in first["note_on_use"]
    # the same policy again is refused: nothing new to keep
    assert save(bands={"Medium": 20, "High": 55, "Critical": 90}).status_code == 409
    weights = {**risk.WEIGHTS, "sanctions": risk.WEIGHTS["sanctions"] - 5, "exposure": risk.WEIGHTS["exposure"] + 5}
    second = save(note="TEST FIXTURE: exposure up", weights=weights, bands={"Medium": 20, "High": 55, "Critical": 90}).json()
    assert second["id"] == first["id"] and second["version"] == 2
    listed = client.get(URL).json()
    assert [(p["name"], p["version"]) for p in listed["profiles"]] == [("Stricter exposure", 2)]
    assert listed["running"] == risk_simulation.running_policy()
    d = client.get(f"{URL}/{first['id']}").json()
    assert [v["version"] for v in d["versions"]] == [2, 1]
    assert d["versions"][1]["changes"] == []
    assert {(c["name"], c["from"], c["to"]) for c in d["versions"][0]["changes"]} == {
        ("sanctions", risk.WEIGHTS["sanctions"], weights["sanctions"]), ("exposure", risk.WEIGHTS["exposure"], weights["exposure"])}
    with connect() as db:
        actions = [r[0] for r in db.execute("SELECT action FROM audit_log WHERE target_id=? ORDER BY rowid", (first["id"],))]
    assert actions == ["risk_profile.saved", "risk_profile.saved"]


def test_saved_versions_cannot_be_changed_or_removed():
    profile = save().json()
    with connect() as db:
        with pytest.raises(sqlite3.DatabaseError, match="kept as saved"):
            db.execute("UPDATE risk_profile_versions SET policy_json='{}' WHERE profile_id=?", (profile["id"],))
        with pytest.raises(sqlite3.DatabaseError, match="kept as saved"):
            db.execute("DELETE FROM risk_profile_versions WHERE profile_id=?", (profile["id"],))
        with pytest.raises(sqlite3.DatabaseError, match="kept as saved"):
            db.execute("UPDATE risk_profiles SET name='other' WHERE id=?", (profile["id"],))


def test_running_a_saved_version_reproduces_the_simulation_of_that_policy():
    medium = run(next(c for c in CASES if c["expect"] == ["Medium"]))
    store(medium, tenant=tenant())
    store(run(CASES[0]), tenant=tenant())
    bands = {"Medium": 10, "High": medium["score"], "Critical": 90}
    v1 = save(bands=bands).json()
    save(note="TEST FIXTURE: back to the running limits", bands=risk_simulation.running_policy()["bands"])
    r = client.post(f"{URL}/{v1['id']}/versions/1/simulate")
    assert r.status_code == 200, r.text
    d = r.json()
    direct = client.post("/api/v1/risk-models/awrm/simulate", json={"candidate": {"bands": bands}}).json()
    assert {k: d[k] for k in ("before", "after", "moved", "wallets")} == {k: direct[k] for k in ("before", "after", "moved", "wallets")}
    assert d["moved"] == [{"from": "Medium", "to": "High", "wallets": 1}]
    assert d["profile"] == {"id": v1["id"], "name": "Stricter exposure", "version": 1, "policy_sha256": v1["policy_sha256"],
                            "saved_with_version": risk.METHODOLOGY_VERSION, "same_model_version": True}
    # version 2 holds the running limits: nothing moves
    assert client.post(f"{URL}/{v1['id']}/versions/2/simulate").json()["moved"] == []
    with connect() as db:
        row = db.execute("SELECT details_json FROM audit_log WHERE action='risk_profile.simulated' ORDER BY rowid DESC LIMIT 1").fetchone()
    assert json.loads(row[0])["version"] == 2


def test_profiles_of_another_organisation_are_never_shown_or_run():
    profile = save().json()
    become("other-user", tenant_id="tenant-profiles-other-" + uuid.uuid4().hex[:8])
    assert client.get(URL).json()["profiles"] == []
    assert client.get(f"{URL}/{profile['id']}").status_code == 404
    assert client.post(f"{URL}/{profile['id']}/versions/1/simulate").status_code == 404
    # the same name is free in another organisation and starts at version 1
    assert save().json()["version"] == 1


def test_missing_version_and_changed_model_factors():
    profile = save().json()
    assert client.post(f"{URL}/{profile['id']}/versions/9/simulate").status_code == 404
    with connect() as db:
        risk_profiles.ensure_schema(db)
        policy = {"weights": {"sanctions": 50, "retired_factor": 50}, "bands": risk_simulation.running_policy()["bands"]}
        db.execute("""INSERT INTO risk_profile_versions (profile_id,version,tenant_id,model,saved_with_version,policy_json,policy_sha256,note,created_by,created_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?)""", (profile["id"], 2, tenant(), "AWRM", "risk-0.1", risk_profiles.canonical(policy),
                                                      risk_profiles.policy_hash(policy), "TEST FIXTURE old", "t@example.test", "2026-01-01T00:00:00+00:00"))
        db.commit()
    r = client.post(f"{URL}/{profile['id']}/versions/2/simulate")
    assert r.status_code == 409 and "other factors" in r.json()["detail"]


@pytest.mark.parametrize("body", [
    {"name": "ab", "note": "TEST FIXTURE note", "policy": {}},
    {"name": "Fine name", "note": "no", "policy": {}},
    {"name": "Fine name", "note": "TEST FIXTURE note", "policy": {"weights": {"sanctions": 100}}},
    {"name": "Fine name", "note": "TEST FIXTURE note", "policy": {"bands": {"Medium": 60, "High": 25, "Critical": 90}}},
    {"name": "Fine name", "note": "TEST FIXTURE note", "policy": {"bands": {"Medium": 25, "High": 60, "Critical": 90, "Severe": 95}}},
    {"name": "Fine name", "note": "TEST FIXTURE note", "policy": {}, "apply": True},
])
def test_bad_profiles_are_refused(body):
    assert client.post(URL, json=body).status_code == 422


def test_limits_on_profiles(monkeypatch):
    monkeypatch.setattr(risk_profiles, "MAX_PROFILES", 1)
    assert save().status_code == 201
    assert save(name="Second profile").status_code == 409


def test_saving_does_not_change_the_running_model():
    before = (dict(risk.WEIGHTS), risk.METHODOLOGY_VERSION)
    save(weights={k: (100 if k == "behaviour" else 0) for k in risk.WEIGHTS})
    assert (dict(risk.WEIGHTS), risk.METHODOLOGY_VERSION) == before


def test_sign_in_required():
    app.dependency_overrides.pop(get_current_user, None)
    assert client.get(URL).status_code == 401
    assert save().status_code == 401
