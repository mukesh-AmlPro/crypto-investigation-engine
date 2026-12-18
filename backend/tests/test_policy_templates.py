"""S7.17.01 workspace policy templates: versioned, audited, review triggers only (TEST FIXTURE values)."""
from app.policy_templates import TEMPLATES, evaluate
from test_case_management import client  # noqa: F401


def test_policy_save_version_and_validation(client):
    c = client
    g = c.get("/api/v1/workspace/policy").json()
    assert g["policy"]["version"] == 0 and {"generic", "in", "us", "uk"} <= set(g["templates"])
    assert c.put("/api/v1/workspace/policy", json={"jurisdiction": "mars", "review_score": 50}).status_code == 400
    assert c.put("/api/v1/workspace/policy", json={"jurisdiction": "in", "review_score": 50, "always_review": ["nope"]}).status_code == 400
    assert c.put("/api/v1/workspace/policy", json={"jurisdiction": "in", "review_score": 0}).status_code == 422
    p = c.put("/api/v1/workspace/policy", json={"jurisdiction": "in", "review_score": 45, "always_review": ["mixer"], "retention_years": 5}).json()["policy"]
    assert p["version"] > 0 and p["authority"].startswith("Financial Intelligence Unit") and p["saved_by"]
    c.put("/api/v1/workspace/policy", json={"jurisdiction": "uk", "review_score": 70})
    h = c.get("/api/v1/workspace/policy/history").json()["versions"]
    assert [v["jurisdiction"] for v in h[:2]] == ["uk", "in"]


def test_evaluate_reasons_and_no_clearance():
    pol = {**TEMPLATES["generic"], "version": 3, "review_score": 50, "always_review": ["mixer"]}
    r = evaluate(pol, {"score": 20}, ["mixer"])
    assert r["review_required"] and "mixer" in r["reasons"][0]
    assert evaluate(pol, {"score": 55}, [])["review_required"]
    ok = evaluate(pol, {"score": 10}, [])
    assert not ok["review_required"] and "not clearance" in ok["note"]
    assert evaluate(pol, {"score": None}, [])["review_required"]
