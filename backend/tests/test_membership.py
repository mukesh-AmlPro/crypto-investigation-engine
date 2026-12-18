"""S12.19 plans page with live limits and the onboarding checklist."""
from fastapi.testclient import TestClient

from app.entitlements import initialize_entitlements
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)


def test_plans_public():
    initialize_entitlements()
    c = TestClient(app)
    p = c.get("/api/v1/public/plans").json()
    assert [x["plan"] for x in p["plans"]] == ["free", "pro"] and p["checkout"] is False
    assert all(isinstance(x["monthly_wallet_searches"], int) for x in p["plans"])
    assert c.get("/plans").status_code == 200


def test_onboarding_marks_steps_from_records(client):
    o = client.get("/api/v1/onboarding").json()
    assert o["total"] == 5 and o["steps"][0]["step"] == "mfa"
    assert client.post("/api/v1/cases", json={"title": "First"}).status_code == 201
    assert next(s for s in client.get("/api/v1/onboarding").json()["steps"] if s["step"] == "case")["done"] is True
