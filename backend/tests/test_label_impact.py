"""S7.13.01: stored results that rest on a disputed label. TEST FIXTURE data."""
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import label_impact
from app.intel.risk_history import record_assessment
from app.main import app
from test_label_disputes import _label

client = TestClient(app)


@pytest.fixture(autouse=True)
def started():
    """Start the application, which creates the case tables."""
    with client:
        yield


LABELLED = "0x00000000000000000000000000000000000000AB"
OTHER, CLEAN = "0x" + "2" * 40, "0x" + "3" * 40


def assess(address, band="High", names=True, tenant="default", score=60, network="ethereum"):
    factors = [{"factor": "label", "address": LABELLED.lower(), "evidence": "Fixture exchange label"}] if names else []
    return record_assessment(network, address, tenant, {"band": band, "score": score, "methodology_version": "t", "factors": factors})


def dispute(label_id):
    r = client.post(f"/api/v1/labels/records/{label_id}/disputes", json={"report_type": "incorrect_attribution", "rationale": "The source names another address."})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def decide(did, decision="correction_required"):
    assert client.post(f"/api/v1/labels/disputes/{did}/review", json={"decision": decision, "rationale": "The evidence was compared by hand."}).status_code == 200


def get(did):
    r = client.get(f"/api/v1/labels/disputes/{did}/affected")
    assert r.status_code == 200, r.text
    return r.json()


def test_results_before_and_after_the_decision():
    label = _label(LABELLED)
    did = dispute(label)
    assert get(did)["wallets"] == []
    assess(LABELLED)
    assess(OTHER)
    assess(CLEAN, names=False)
    assess("0x" + "4" * 40, tenant="elsewhere")
    d = get(did)
    assert d["wallet_count"] == 2 and d["not_checked_since"] is None and d["decided_at"] is None
    assert [w["same_wallet"] for w in d["wallets"]] == [True, False] and all(w["before"]["names_label"] and w["after"] is None for w in d["wallets"])
    decide(did)
    d = get(did)
    assert d["not_checked_since"] == 2 and d["label"]["active"] is True
    assess(OTHER, band="Low", names=False, score=5)
    d = get(did)
    assert d["not_checked_since"] == 1 and d["wallets"][0]["same_wallet"]
    assert (d["wallets"][1]["before"]["band"], d["wallets"][1]["after"]["band"], d["wallets"][1]["after"]["names_label"]) == ("High", "Low", False)


def test_screenings_cases_and_limits(monkeypatch):
    did = dispute(_label(LABELLED))
    with connect() as db:
        label_impact.screening_queue.ensure_schema(db)
        for i, (address, found) in enumerate([(LABELLED, "[]"), (OTHER, f'["direct_exposure:{LABELLED}"]'), (CLEAN, "[]")]):
            db.execute("INSERT INTO screening_results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                       (f"s{i}", "default", "nobody", "ethereum", address, address.lower(), "Suspicious / Under Review", 1, found, "[]", "[]", "t", None, f"2026-01-0{i + 1}"))
        db.commit()
    cid = client.post("/api/v1/cases", json={"title": "Holds it", "network": "ethereum", "subject_address": LABELLED}).json()["id"]
    client.post("/api/v1/cases", json={"title": "Another", "network": "ethereum", "subject_address": OTHER})
    d = get(did)
    assert [s["address"] for s in d["screenings"]] == [OTHER, LABELLED] and [c["id"] for c in d["cases"]] == [cid] and not d["partial"]
    assess(LABELLED)
    assess(OTHER)
    monkeypatch.setattr(label_impact, "MAX_ROWS", 1)
    assert get(did)["partial"] is True


def test_unknown_report():
    assert client.get("/api/v1/labels/disputes/none/affected").status_code == 404
