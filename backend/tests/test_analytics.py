from datetime import date

from fastapi.testclient import TestClient

from app import audit
from app.db import connect
from app.intel import analytics
from app.main import app

TODAY = date(2026, 12, 11)
ADMIN = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default"}
INV = {"id": "inv-a", "email": "inv-a@example.test", "role": "investigator", "tenant_id": "default"}


def seed(db):
    from app.intel import monitoring
    monitoring.ensure_schema(db)
    audit.ensure_audit_schema(db)
    rows = [("2026-12-10T10:00:00+00:00", "inv-a", "screening.run", "ethereum", '{"counts": {"Official Sanctions Match": 1, "No Direct Match Found": 3}}'),
            ("2026-12-09T10:00:00+00:00", "admin-1", "screening.transaction_run", "tron:abc", '{"counts": {"High-Risk Exposure": 2}}'),
            ("2026-11-01T10:00:00+00:00", "inv-a", "screening.run", "bitcoin", '{"counts": {"No Direct Match Found": 2}}')]
    for i, (ts, uid, action, target, details) in enumerate(rows):
        db.execute("""INSERT INTO audit_log (event_id,created_at,tenant_id,actor_user_id,action,outcome,target_id,details_json,prev_hash,entry_hash)
                      VALUES (?,?,?,?,?,?,?,?,?,?)""", (f"ev{i}", ts, "default", uid, action, "success", target, details, f"p{i}x", f"h{i}x"))
    for i, (sev, status, created, resolved, owner) in enumerate([
            ("high", "resolved", "2026-12-10T00:00:00+00:00", "2026-12-10T04:00:00+00:00", "inv-a"),
            ("low", "open", "2026-12-08T00:00:00+00:00", None, "inv-b")]):
        db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,
                      status,created_at,updated_at,resolved_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (f"al{i}", "default", owner, f"w{i}", "ethereum", "0x1", "t", sev, "t", status, created, created, resolved))


def test_team_and_personal_scopes_and_summary():
    with connect() as db:
        seed(db)
        team = analytics.build(db, ADMIN, 30, TODAY)
        mine = analytics.build(db, INV, 30, TODAY)
    assert team["scope"] == "team" and mine["scope"] == "mine"
    assert team["screening"]["total"] == 6 and team["totals"]["flagged"] == 3
    assert team["screening"]["by_network"] == {"ethereum": 4, "tron": 2}
    assert mine["screening"]["total"] == 4 and "tron" not in mine["screening"]["by_network"]
    assert team["alerts"]["raised"] == 2 and team["alerts"]["median_hours_to_resolve"] == 4.0
    assert mine["alerts"]["raised"] == 1
    assert len(team["series"]) == 30 and team["series"][-1]["date"] == "2026-12-11"
    text = " ".join(team["summary"])
    assert "6 address result(s) screened" in text and "1 official sanctions match" in text
    assert team["previous"]["screened"] == 2


def test_route_limits():
    client = TestClient(app)
    assert client.get("/api/v1/analytics?days=30").status_code == 200
    assert client.get("/api/v1/analytics?days=3").status_code == 422
