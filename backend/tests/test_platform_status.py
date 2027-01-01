"""S12.12.01 public platform status and incident history."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app


def test_status_reports_components_without_internal_details():
    d = TestClient(app).get("/api/v1/public/status").json()
    ids = {c["id"] for c in d["components"]}
    assert ids == {"website", "investigations", "screening", "cases"}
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


def test_one_paused_source_is_not_a_service_problem_but_many_are(monkeypatch):
    from app import platform_status
    from app.chains import base
    for paused, expected in ((1, "ok"), (20, "degraded")):
        monkeypatch.setattr(base, "breaker_state", lambda n=paused: {f"s{i}": {"open": True} for i in range(n)})
        assert {c["id"]: c["status"] for c in platform_status.public_components()}["investigations"] == expected


def test_an_unreachable_required_scanner_shows_cases_and_evidence_as_degraded(monkeypatch):
    """2027-01-01 production: uploads answered 503 'Malware scanner unavailable' while /status said Operational."""
    from app import malware, platform_status
    monkeypatch.setenv("AMLPRO_EVIDENCE_SCANNER", "clamd")
    monkeypatch.setenv("AMLPRO_CLAMD_HOST", "127.0.0.1")
    monkeypatch.setenv("AMLPRO_CLAMD_PORT", "1")       # nothing listens here
    monkeypatch.delenv("AMLPRO_EVIDENCE_SCAN_REQUIRED", raising=False)
    monkeypatch.setattr(malware, "_PING_CACHE", {})
    checks = {c["id"]: c for c in platform_status.component_checks()}
    assert checks["evidence_scanner"]["status"] == "degraded"
    assert "paused" in checks["evidence_scanner"]["detail"] and "127.0.0.1" not in str(checks)
    d = TestClient(app).get("/api/v1/public/status").json()
    assert {c["id"]: c["status"] for c in d["components"]}["cases"] == "degraded" and d["overall"] == "degraded"
    monkeypatch.setenv("AMLPRO_EVIDENCE_SCAN_REQUIRED", "false")
    assert "without a malware scan" in {c["id"]: c for c in platform_status.component_checks()}["evidence_scanner"]["detail"]


def test_a_scanner_answering_pong_is_ok_and_no_scanner_adds_no_check(monkeypatch):
    import socket
    import threading

    from app import malware, platform_status
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)

    def serve():
        conn, _ = srv.accept()
        with conn:
            conn.recv(64); conn.sendall(b"PONG\0")
    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setenv("AMLPRO_EVIDENCE_SCANNER", "clamd")
    monkeypatch.setenv("AMLPRO_CLAMD_PORT", str(srv.getsockname()[1]))
    monkeypatch.setattr(malware, "_PING_CACHE", {})
    try:
        assert {c["id"]: c["status"] for c in platform_status.component_checks()}["evidence_scanner"] == "ok"
        assert malware.reachable() is True    # cached: the server answered once only
    finally:
        srv.close()
    monkeypatch.setenv("AMLPRO_EVIDENCE_SCANNER", "none")
    assert "evidence_scanner" not in {c["id"] for c in platform_status.component_checks()}
    assert {c["id"]: c["status"] for c in platform_status.public_components()}["cases"] == "ok"
