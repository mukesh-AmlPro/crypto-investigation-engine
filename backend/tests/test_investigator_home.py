"""S11.9 investigator home summary."""
from test_case_management import client  # noqa: F401  (fixture)


def test_home_counts_own_work(client):
    cid = client.post("/api/v1/cases", json={"title": "Home case"}).json()["id"]
    client.post(f"/api/v1/cases/{cid}/tasks", json={"title": "Overdue item", "due_date": "2020-01-01", "assignee_email": "admin@example.test"})
    h = client.get("/api/v1/home").json()
    assert h["cases_by_status"].get("open") == 1 and h["recent_cases"][0]["id"] == cid
    assert h["my_open_tasks"] == 1 and h["my_overdue_tasks"] == 1 and "nothing is estimated" in h["note"]
