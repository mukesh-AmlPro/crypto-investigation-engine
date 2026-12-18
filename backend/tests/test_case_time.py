"""S8.17.04/.08 time records and billing records (no payments)."""
from app.auth import get_current_user
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}


def test_time_invoice_lifecycle(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Billable case"}).json()["id"]
    url = f"/api/v1/cases/{cid}"
    assert client.post(f"{url}/time", json={"work_date": "2999-01-01", "minutes": 30, "description": "future"}).status_code == 422
    client.post(f"{url}/time", json={"work_date": "2026-12-01", "minutes": 90, "description": "Tracing"})
    client.post(f"{url}/time", json={"work_date": "2026-12-02", "minutes": 30, "description": "Internal review", "billable": False})
    inv = client.post(f"{url}/invoices", json={"hourly_rate": "100.00", "currency": "USD"}).json()
    assert inv["minutes"] == 90 and inv["amount"] == "150.00" and inv["status"] == "draft"
    assert client.post(f"{url}/invoices", json={"hourly_rate": "100", "currency": "USD"}).status_code == 409
    assert client.patch(f"{url}/invoices/{inv['id']}", json={"status": "void"}).json()["status"] == "void"
    assert client.get(f"{url}/time").json()["billable_uninvoiced_minutes"] == 90
    assert client.patch(f"{url}/invoices/{inv['id']}", json={"status": "issued"}).status_code == 409
    client.post(f"{url}/members", json={"email": "analyst@example.test", "access": "editor"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert client.post(f"{url}/time", json={"work_date": "2026-12-03", "minutes": 15, "description": "Editor time"}).status_code == 201
    assert client.post(f"{url}/invoices", json={"hourly_rate": "100", "currency": "USD"}).status_code == 403
