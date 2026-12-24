"""S6.15.01 temporary monitoring: a last day, then a visible stop. TEST FIXTURE transfers."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import monitoring
from app.main import app
from test_monitoring import INV, W, FakeChain, alerts, as_user, watch
from test_monitoring import setup as monitoring_setup  # noqa: F401


def day(offset):
    return (datetime.now(timezone.utc).date() + timedelta(days=offset)).isoformat()


def start(ends_on):
    as_user(INV)
    c = TestClient(app)
    url = f"/api/v1/monitoring/rules/{watch(c)}"
    r = c.put(url, json={"ends_on": ends_on, "alert_activity": True})
    assert r.status_code == 200, r.text
    c.post("/api/v1/monitoring/run")
    return c, url


def _expire(value):
    with connect() as db:
        db.execute("UPDATE monitor_rules SET ends_on=?", (value,))


def test_the_last_day_is_still_monitored_then_checks_stop_with_one_alert():
    c, url = start(day(0))
    FakeChain.rows.append(("t1", "tb1-a", W, "1"))
    c.post("/api/v1/monitoring/run")
    assert "t1" in {a["tx_hash"] for a in alerts(c)}
    _expire(day(-1))
    FakeChain.rows.append(("t2", "tb1-a", W, "1"))
    assert c.post("/api/v1/monitoring/run").json()["checked"] == 0
    c.post("/api/v1/monitoring/run")
    found = alerts(c, limit=100)
    assert "t2" not in {a["tx_hash"] for a in found}
    [ended] = [a for a in found if a["alert_type"] == "monitoring_ended"]
    assert day(-1) in ended["title"] and c.get(url).json()["enabled"] == 0


def test_a_later_day_or_no_day_restarts_it_and_a_past_day_is_refused():
    c, url = start(day(3))
    _expire(day(-1))
    c.post("/api/v1/monitoring/run")
    assert c.put(url, json={"enabled": True}).status_code == 422            # the old last day still applies
    assert c.put(url, json={"enabled": True, "ends_on": day(-1)}).status_code == 422
    assert c.put(url, json={"enabled": True, "ends_on": None}).json()["ends_on"] is None
    assert c.post("/api/v1/monitoring/run").json()["checked"] == 1
    assert c.put(url, json={"enabled": True, "ends_on": "2026-02-30"}).status_code == 422


def test_a_save_that_does_not_mention_the_last_day_keeps_it():
    c, url = start(day(5))
    assert c.put(url, json={"alert_activity": False}).json()["ends_on"] == day(5)
    with connect() as db:                                                    # a normal check must not lose it either
        assert db.execute("SELECT ends_on FROM monitor_rules").fetchone()[0] == day(5)
        assert monitoring.end_expired(db, day(5)) == 0 and monitoring.end_expired(db, day(6)) == 1
