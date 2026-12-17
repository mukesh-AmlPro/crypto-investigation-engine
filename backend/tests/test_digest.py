"""S6.19.03 daily wallet digest. TEST FIXTURE data; no provider calls."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import digest, monitoring
from test_monitoring import INV, INV2, FakeChain, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from app.main import app


def _with_alert():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_activity": True})
    client.post("/api/v1/monitoring/run")
    FakeChain.rows.append(("act-d1", "tb1-old-peer", "tb1-watched", "2"))
    client.post("/api/v1/monitoring/run")
    assert alerts(client)
    return client, wid


def test_digest_counts_new_alerts_open_alerts_and_failing_watches():
    client, wid = _with_alert()
    with connect() as db:
        db.execute("UPDATE monitor_rules SET last_error='Provider rate limited (TEST FIXTURE)' WHERE watch_id=?", (wid,))
    d = client.get("/api/v1/monitoring/digest").json()
    assert d["watches"] == 1 and d["new_alerts"] >= 1 and d["open_alerts"] >= 1 and d["has_news"]
    assert d["failing_watches"][0]["error"].startswith("Provider rate limited")
    assert "not that the wallets carry no risk" in d["note"]


def test_digest_is_private_to_the_owner():
    _with_alert()
    as_user(INV2)
    d = TestClient(app).get("/api/v1/monitoring/digest").json()
    assert d["watches"] == 0 and d["new_alerts"] == 0 and not d["has_news"]


def test_alerts_older_than_the_window_are_not_new():
    client, _ = _with_alert()
    later = datetime.now(timezone.utc) + timedelta(days=3)
    with connect() as db:
        d = digest.build(db, INV["id"], 24, now=later)
    assert d["new_alerts"] == 0 and d["open_alerts"] >= 1


def test_preference_round_trip_and_once_per_day_email(monkeypatch):
    client, _ = _with_alert()
    saved = client.put("/api/v1/monitoring/preferences", json={"email_enabled": False, "min_severity": "high",
                                                                "digest_enabled": True}).json()
    assert saved["digest_enabled"] is True
    sent = []
    monkeypatch.setattr("app.auth.smtp_configured", lambda: True)
    monkeypatch.setattr("app.auth._send_email", lambda to, subject, body: sent.append((to, subject, body)))
    assert digest.send_due() == 1
    assert sent[0][0] == INV["email"] and "AMLPro daily digest" in sent[0][1] and "New alerts:" in sent[0][2]
    assert digest.send_due() == 0  # already sent today
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1, hours=1)
    assert digest.send_due(now=tomorrow) == 0  # nothing new in that window: no e-mail


def test_no_email_without_server_email_configuration(monkeypatch):
    client, _ = _with_alert()
    client.put("/api/v1/monitoring/preferences", json={"email_enabled": False, "min_severity": "high", "digest_enabled": True})
    monkeypatch.setattr("app.auth.smtp_configured", lambda: False)
    assert digest.send_due() == 0
