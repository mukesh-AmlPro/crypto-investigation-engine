"""S9.13.03 uncertainty explanation: deterministic, from stored case records only. TEST FIXTURE data."""
from fastapi.testclient import TestClient

from app.intel import llm


def test_each_gap_in_a_case_is_explained():
    report = {"findings": {"Source-backed but unverified": [{"text": "a"}], "Hypothesis": [{}, {}], "Automated finding": [{}]},
              "sanctions_dataset": None,
              "wallets": [{"address": "a", "labels": []}, {"address": "b", "labels": [{"label": "x"}]}],
              "investigations": [{"id": "i", "missing": True}], "evidence_references": [], "evidence_files": [],
              "final_decision": {"decision": None}}
    topics = [u["topic"] for u in llm.uncertainty(report)]
    assert topics == ["unverified findings", "hypotheses", "automated findings", "sanctions data", "unattributed wallets",
                      "missing investigations", "no source evidence", "no decision", "coverage"]
    text = " ".join(u["statement"] for u in llm.uncertainty(report))
    assert "1 of 2 wallet(s) have no attribution label" in text and "unknown is not the same as low risk" in text
    assert "unknown, not negative" in text


def test_a_well_supported_case_keeps_only_the_coverage_statement():
    report = {"findings": {"Verified fact": [{}]}, "sanctions_dataset": "2026-12-17",
              "wallets": [{"labels": [{"label": "x"}]}], "investigations": [], "evidence_references": [{"label": "r"}],
              "final_decision": {"decision": "Monitor"}}
    assert [u["topic"] for u in llm.uncertainty(report)] == ["coverage"]


def test_handover_includes_uncertainty_without_any_model():
    from app.auth import get_current_user, initialize_auth_store
    from app.case_management import initialize_case_store
    from app.main import app
    initialize_auth_store()
    initialize_case_store()
    app.dependency_overrides[get_current_user] = lambda: {"id": "inv-u", "email": "u@example.test", "role": "investigator",
                                                          "tenant_id": "default", "is_active": True}
    client = TestClient(app)
    cid = client.post("/api/v1/cases", json={"title": "TEST FIXTURE case"}).json()["id"]
    body = client.get(f"/api/v1/case-ai/{cid}/handover").json()
    topics = {u["topic"] for u in body["uncertainty"]}
    assert {"no decision", "no source evidence", "coverage"} <= topics
