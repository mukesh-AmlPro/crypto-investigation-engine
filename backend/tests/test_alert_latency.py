"""S6.12 measured alert latency per network. TEST FIXTURE alerts only."""
import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import alert_latency, monitoring
from app.main import app


def _alert(db, network, delay, tenant="default", days_ago=0):
    created = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    details = {"alert_delay_seconds": delay} if delay is not None else {}
    db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,
                  details_json,tx_hash,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (str(uuid.uuid4()), tenant, "u", "w", network, "a", "activity", "low", "t", json.dumps(details),
                str(uuid.uuid4()), created, created))


def test_per_network_median_p90_worst_and_unmeasured():
    with connect() as db:
        monitoring.ensure_schema(db)
        for d in (10, 20, 30, 40, 100):
            _alert(db, "bitcoin", d)
        _alert(db, "bitcoin", None)                 # e.g. a rescreen alert: not measurable
        _alert(db, "ethereum", 5)
        _alert(db, "ethereum", 50, days_ago=30)     # outside the 7-day window
        _alert(db, "ethereum", 7, tenant="tenant-b")
        s = alert_latency.summary(db, "default")
    btc, eth = s["networks"]
    assert (btc["network"], btc["measured"], btc["unmeasured"], btc["median_seconds"], btc["p90_seconds"], btc["max_seconds"]) == \
        ("bitcoin", 5, 1, 30.0, 76.0, 100.0)
    assert (eth["measured"], eth["median_seconds"]) == (1, 5.0)


def test_admin_endpoint_and_overview_carry_the_summary():
    with connect() as db:
        monitoring.ensure_schema(db)
        _alert(db, "tron", 12)
    client = TestClient(app)  # default test user is the Super Admin
    assert client.get("/api/v1/admin/alert-latency").json()["networks"][0]["network"] == "tron"
    from app.entitlements import initialize_entitlements
    from test_control_centre import setup_stores
    setup_stores()
    initialize_entitlements()
    assert client.get("/api/v1/admin/overview").json()["alert_latency"]["networks"][0]["median_seconds"] == 12.0
