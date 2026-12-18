"""S8.17.03/.07 case tasks, legal deadlines and the cross-case deadline list."""
from app.auth import get_current_user
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}


def test_tasks_deadlines_and_visibility(client, monkeypatch):
    cid = client.post("/api/v1/cases", json={"title": "Deadline case"}).json()["id"]
    url = f"/api/v1/cases/{cid}/tasks"
    assert client.post(url, json={"title": "File STR", "due_date": "2026-02-30"}).status_code == 422
    t1 = client.post(url, json={"title": "Court filing", "kind": "legal_deadline", "due_date": "2020-01-01",
                                "assignee_email": "analyst@example.test"}).json()
    t2 = client.post(url, json={"title": "Request exchange records", "due_date": "2999-01-01", "assignee_email": "analyst@example.test"}).json()
    assert t1["overdue"] and not t2["overdue"]
    assert client.patch(f"{url}/{t2['id']}", json={"status": "done"}).json()["status"] == "done"
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert client.get("/api/v1/case-deadlines").json()["items"] == []          # assigned, but cannot open the case
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    m = client.post(f"/api/v1/cases/{cid}/members", json={"email": "analyst@example.test", "access": "viewer"})
    assert m.status_code == 201, m.text
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    d = client.get("/api/v1/case-deadlines").json()
    assert [i["title"] for i in d["items"]] == ["Court filing"] and d["overdue"] == 1
    assert client.post(url, json={"title": "viewer cannot add"}).status_code == 404
