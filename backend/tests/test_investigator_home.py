"""S11.9 investigator home summary."""
from test_case_management import client  # noqa: F401  (fixture)
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.entitlements import finish, reserve
from app.main import app


def test_home_counts_own_work(client):
    cid = client.post("/api/v1/cases", json={"title": "Home case"}).json()["id"]
    client.post(f"/api/v1/cases/{cid}/tasks", json={"title": "Overdue item", "due_date": "2020-01-01", "assignee_email": "admin@example.test"})
    h = client.get("/api/v1/home").json()
    assert h["cases_by_status"].get("open") == 1 and h["recent_cases"][0]["id"] == cid
    assert h["my_open_tasks"] == 1 and h["my_overdue_tasks"] == 1 and "nothing is estimated" in h["note"]


def test_home_membership_usage_is_current_and_private(make_user, monkeypatch):
    monkeypatch.setenv("AMLPRO_FREE_WALLET_SEARCHES", "3")
    monkeypatch.setenv("AMLPRO_FREE_TRANSACTION_SEARCHES", "4")
    user = make_user("home-user", "home@example.test", "FixturePassword123!")
    other = make_user("home-other", "other@example.test", "FixturePassword123!", tenant_id="other")
    monkeypatch.setattr("app.entitlements.period_key", lambda: "2026-11")
    finish(reserve(user, "wallet_searches"), True)
    monkeypatch.setattr("app.entitlements.period_key", lambda: "2026-12")
    finish(reserve(user, "wallet_searches"), True)
    reserve(user, "wallet_searches")
    finish(reserve(user, "transaction_searches"), False)
    finish(reserve(other, "transaction_searches"), True)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    c = TestClient(app)
    response = c.get("/api/v1/home")
    assert response.status_code == 200
    usage = response.json()["plan_usage"]
    assert usage == c.get("/api/v1/entitlements/me").json()
    assert usage["period"] == "2026-12" and usage["plan"] == "free"
    assert usage["usage"]["wallet_searches"] == {"used": 1, "reserved": 1, "remaining": 1, "limit": 3}
    assert usage["usage"]["transaction_searches"] == {"used": 0, "reserved": 0, "remaining": 4, "limit": 4}


def test_home_membership_unavailable_preserves_summary(client, monkeypatch):
    def unavailable(user):
        raise RuntimeError("fixture usage unavailable")

    monkeypatch.setattr("app.entitlements.snapshot", unavailable)
    response = client.get("/api/v1/home")
    assert response.status_code == 200
    assert response.json()["plan_usage"] is None
    assert "cases_by_status" in response.json()
