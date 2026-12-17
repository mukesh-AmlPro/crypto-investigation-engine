"""S6.18 alert delivery verification and retries. Channels and alerts are TEST FIXTURE data; nothing is sent."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import alert_channels as ac
from test_monitoring import INV, INV2, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from test_monitoring import FakeChain
from app.main import app

SLACK = "https://hooks.slack.com/services/T0000/B0000/" + "x" * 24


@pytest.mark.parametrize("status,retry", [
    ("error: HTTP 503", True), ("error: HTTP 429", True), ("error: ConnectTimeout", True),
    ("error: HTTP 404", False), ("error: HTTP 403", False),
    ("error: webhook host does not resolve to a public address", False), ("ok", False),
])
def test_only_transient_failures_are_retried(status, retry):
    assert (status != "ok" and ac._transient(status)) is retry


def _alert_with_channel(monkeypatch, first_status):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_activity": True})
    with connect() as db:
        ac.ensure_schema(db)
        db.execute("""INSERT INTO alert_channels (id,tenant_id,user_id,kind,label,config_enc,hint,min_severity,enabled,created_at)
                      VALUES ('ch1','default',?,'slack','Team Slack',?,'h','low',1,'now')""",
                   (INV["id"], ac.encrypt_text(json.dumps({"url": SLACK}))))
    sent = []
    monkeypatch.setattr(ac, "send", lambda kind, config, alert, client=None: sent.append(alert["id"]) or first_status)
    client.post("/api/v1/monitoring/run")
    FakeChain.rows.append(("del1", "tb1-old-peer", "tb1-watched", "2"))
    client.post("/api/v1/monitoring/run")
    alert = next(a for a in alerts(client) if a["alert_type"] == "activity")
    return client, alert, sent


def test_successful_delivery_is_verifiable(monkeypatch):
    client, alert, sent = _alert_with_channel(monkeypatch, "ok")
    d = client.get(f"/api/v1/monitoring/alerts/{alert['id']}/deliveries").json()["deliveries"]
    assert d[0]["channel"] == "Team Slack" and d[0]["status"] == "ok" and d[0]["delivered_at"] and d[0]["next_retry_at"] is None


def test_transient_failure_is_retried_until_delivered(monkeypatch):
    client, alert, sent = _alert_with_channel(monkeypatch, "error: HTTP 503")
    d = client.get(f"/api/v1/monitoring/alerts/{alert['id']}/deliveries").json()["deliveries"]
    assert d[0]["attempts"] == 1 and d[0]["next_retry_at"] and d[0]["delivered_at"] is None
    assert ac.retry_due() == 0                                  # not due yet
    monkeypatch.setattr(ac, "send", lambda kind, config, alert, client=None: "ok")
    assert ac.retry_due(now=time.time() + 61) == 1
    d = client.get(f"/api/v1/monitoring/alerts/{alert['id']}/deliveries").json()["deliveries"]
    assert d[0]["attempts"] == 2 and d[0]["status"] == "ok" and d[0]["delivered_at"] and d[0]["next_retry_at"] is None


def test_retries_stop_after_three_and_permanent_errors_are_not_retried(monkeypatch):
    client, alert, sent = _alert_with_channel(monkeypatch, "error: HTTP 500")
    later = time.time()
    for step in (61, 400, 2200):
        later += step
        ac.retry_due(now=later)
    d = client.get(f"/api/v1/monitoring/alerts/{alert['id']}/deliveries").json()["deliveries"]
    assert d[0]["attempts"] == 4 and d[0]["next_retry_at"] is None and d[0]["delivered_at"] is None
    assert ac.retry_due(now=later + 100000) == 0


def test_delivery_status_is_private_to_the_alert_owner(monkeypatch):
    client, alert, _ = _alert_with_channel(monkeypatch, "ok")
    as_user(INV2)
    assert TestClient(app).get(f"/api/v1/monitoring/alerts/{alert['id']}/deliveries").status_code == 404
