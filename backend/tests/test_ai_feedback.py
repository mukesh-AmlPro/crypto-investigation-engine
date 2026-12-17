"""S9.13.04 analyst feedback on AI checks. TEST FIXTURE data."""
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.intel.ai_feedback import rule_of
from app.main import app

INV = {"id": "inv-fb", "email": "fb@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "inv-other", "email": "other@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
ADMIN = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}


def _setup():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    app.dependency_overrides[get_current_user] = lambda: INV
    client = TestClient(app)
    return client, client.post("/api/v1/cases", json={"title": "TEST FIXTURE"}).json()["id"]


def test_rules_are_grouped_by_what_produced_the_check():
    assert rule_of("flag", "name 'Coinbase' is not in E3") == "name_not_in_evidence"
    assert rule_of("flag", "'99' is not in E2") == "number_not_in_evidence"
    assert rule_of("prompt_injection", "E2 (override, action_request)") == "override"
    assert rule_of("attribution_removed", "anything") == "attribution_removed"


def test_feedback_is_recorded_audited_and_summarised_for_the_super_admin():
    client, cid = _setup()
    for verdict in ("wrong", "wrong", "correct"):
        r = client.post(f"/api/v1/case-ai/{cid}/feedback", json={"kind": "flag", "item": "name 'Binance' is not in E1",
                                                                  "verdict": verdict, "note": "Binance is in E1 as a label"})
        assert r.status_code == 201 and r.json()["rule"] == "name_not_in_evidence"
    assert client.post(f"/api/v1/case-ai/{cid}/feedback", json={"kind": "attribution_removed", "item": "x",
                                                                 "verdict": "correct"}).status_code == 201
    app.dependency_overrides[get_current_user] = lambda: ADMIN
    summary = TestClient(app).get("/api/v1/admin/ai-feedback").json()
    top = summary["rules"][0]
    assert (top["rule"], top["wrong"], top["correct"], top["false_alarm_share"]) == ("name_not_in_evidence", 2, 1, 0.667)
    assert top["recent_wrong_examples"][0]["note"] == "Binance is in E1 as a label"
    assert "nothing changes automatically" in summary["note"]


def test_feedback_needs_case_access_and_valid_values():
    client, cid = _setup()
    assert client.post(f"/api/v1/case-ai/{cid}/feedback", json={"kind": "flag", "item": "x", "verdict": "maybe"}).status_code == 422
    assert client.post(f"/api/v1/case-ai/{cid}/feedback", json={"kind": "other", "item": "x", "verdict": "wrong"}).status_code == 422
    app.dependency_overrides[get_current_user] = lambda: OTHER
    assert TestClient(app).post(f"/api/v1/case-ai/{cid}/feedback",
                                json={"kind": "flag", "item": "x", "verdict": "wrong"}).status_code == 404
