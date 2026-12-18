"""S1.12.02 client workspace access: clients see only status and updates written for them."""
from app.auth import get_current_user
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "Owner", "role": "investigator",
         "tenant_id": "default", "is_active": True}
CLIENT = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "Client", "role": "investigator",
          "tenant_id": "default", "is_active": True}


def _as(monkeypatch, user):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)


def test_client_sees_only_status_and_client_updates(client, monkeypatch):
    case_id = client.post("/api/v1/cases", json={"title": "Recovery for client"}).json()["id"]
    client.post(f"/api/v1/cases/{case_id}/notes", json={"body": "INTERNAL note: suspect cluster"})
    _as(monkeypatch, CLIENT)
    assert client.get(f"/api/v1/client/cases/{case_id}").status_code == 404
    assert client.get("/api/v1/client/cases").json()["items"] == []

    _as(monkeypatch, OWNER)
    assert client.post(f"/api/v1/cases/{case_id}/clients", json={"email": "analyst@example.test"}).status_code == 201
    assert client.post(f"/api/v1/cases/{case_id}/client-updates", json={"body": "We traced funds to an exchange."}).status_code == 201

    _as(monkeypatch, CLIENT)
    view = client.get(f"/api/v1/client/cases/{case_id}").json()
    assert view["title"] == "Recovery for client" and view["updates"][0]["body"] == "We traced funds to an exchange."
    assert "INTERNAL" not in str(view) and "subject_address" not in view
    assert view["progress"]["tasks_open"] == 0
    assert client.get(f"/api/v1/cases/{case_id}").status_code == 404          # full case stays closed to clients
    assert client.get(f"/api/v1/cases/{case_id}/events").status_code == 404
    assert client.post(f"/api/v1/cases/{case_id}/client-updates", json={"body": "client writing"}).status_code == 404

    _as(monkeypatch, OWNER)
    client.delete(f"/api/v1/cases/{case_id}/clients/analyst-1")
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{case_id}/events").json()]
    assert {"client_access_granted", "client_update_posted", "client_access_revoked"} <= set(events)
    _as(monkeypatch, CLIENT)
    assert client.get(f"/api/v1/client/cases/{case_id}").status_code == 404
