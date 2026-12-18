"""S12.12.01 public platform status and incident history."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app


def test_status_reports_components_without_internal_details():
    d = TestClient(app).get("/api/v1/public/status").json()
    ids = {c["id"] for c in d["components"]}
    assert {"api", "database", "evidence_storage", "blockchain_data", "sanctions_lists"} <= ids
    assert d["overall"] in ("operational", "degraded") and d["open_incidents"] == []
    assert "http" not in str(d["components"]).lower()


def test_incident_lifecycle_and_append_only_history():
    c = TestClient(app)   # default test user is the Super Admin
    assert c.post("/api/v1/admin/status-incidents", json={"title": "Slow traces", "impact": "huge", "components": ["api"],
                                                          "message": "Looking into it"}).status_code == 422
    inc = c.post("/api/v1/admin/status-incidents", json={"title": "Slow traces", "impact": "major",
                                                         "components": ["investigations"], "message": "Looking into it"}).json()
    s = c.get("/api/v1/public/status").json()
    assert s["overall"] == "partial_outage" and s["open_incidents"][0]["id"] == inc["id"]
    done = c.post(f"/api/v1/admin/status-incidents/{inc['id']}/updates", json={"state": "resolved", "message": "Fixed and verified"}).json()
    assert done["state"] == "resolved" and done["resolved_at"] and len(done["updates"]) == 2
    assert c.post(f"/api/v1/admin/status-incidents/{inc['id']}/updates", json={"state": "monitoring", "message": "again"}).status_code == 409
    s = c.get("/api/v1/public/status").json()
    assert s["open_incidents"] == [] and s["history"][0]["id"] == inc["id"]
    with connect() as db, pytest.raises(sqlite3.DatabaseError):
        db.execute("UPDATE status_incident_updates SET message='rewritten'")


def test_status_page_is_served():
    r = TestClient(app).get("/status")
    assert r.status_code == 200 and "Platform status" in r.text
