"""S11.6.01 alert outcomes and false-positive register."""
import json
import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import monitoring
from app.main import app


def _alert(alert_type="large_transaction"):
    now, aid = datetime.now(timezone.utc).isoformat(), str(uuid.uuid4())
    with connect() as db:
        monitoring.ensure_schema(db)
        db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,
                      details_json,tx_hash,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (aid, "default", "admin-1", "w", "bitcoin", "a", alert_type, "medium", "t", json.dumps({}), aid, now, now))
    return aid


def test_outcomes_feed_register_only_with_enough_judged_alerts():
    c = TestClient(app)
    ids = [_alert() for _ in range(6)]
    assert c.put(f"/api/v1/monitoring/alerts/{ids[0]}/outcome", json={"outcome": "false_positive"}).status_code == 422
    for aid in ids[:3]:
        assert c.put(f"/api/v1/monitoring/alerts/{aid}/outcome", json={"outcome": "false_positive", "reason": "exchange payout"}).status_code == 200
    c.put(f"/api/v1/monitoring/alerts/{ids[3]}/outcome", json={"outcome": "confirmed"})
    row = next(i for i in c.get("/api/v1/admin/quality/alert-outcomes").json()["items"] if i["alert_type"] == "large_transaction")
    assert row["false_positive_rate"] is None and "needs 5" in row["rate_note"] and row["without_outcome"] == 2
    c.put(f"/api/v1/monitoring/alerts/{ids[4]}/outcome", json={"outcome": "confirmed"})
    c.put(f"/api/v1/monitoring/alerts/{ids[0]}/outcome", json={"outcome": "confirmed"})   # changed judgement replaces the old one
    row = next(i for i in c.get("/api/v1/admin/quality/alert-outcomes").json()["items"] if i["alert_type"] == "large_transaction")
    assert (row["confirmed"], row["false_positive"], row["false_positive_rate"]) == (3, 2, 0.4)
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='monitoring.alert_outcome_set'").fetchone()[0] == 6


def test_outcome_needs_alert_visibility():
    assert TestClient(app).put("/api/v1/monitoring/alerts/missing/outcome", json={"outcome": "confirmed"}).status_code == 404


def test_rule_effectiveness_median_hours_to_resolve():
    from datetime import timedelta
    from app.intel.alert_outcomes import register
    ids = [_alert("velocity_spike") for _ in range(3)]
    base = datetime.now(timezone.utc)
    with connect() as db:
        for aid, hours in zip(ids[:2], (2, 4)):
            db.execute("UPDATE monitor_alerts SET status='resolved', created_at=?, resolved_at=? WHERE id=?",
                       ((base - timedelta(hours=hours)).isoformat(), base.isoformat(), aid))
        row = next(i for i in register(db, "default")["items"] if i["alert_type"] == "velocity_spike")
    assert row["raised"] == 3 and row["resolved"] == 2 and row["median_hours_to_resolve"] == 3.0
