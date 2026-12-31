"""S6.9.04 time-limited alert mutes. TEST FIXTURE transfers; no provider calls."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import alert_mutes, alert_outcomes, monitoring
from app.main import app
from test_monitoring import INV, INV2, SUPER, W, FakeChain, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

M = "/api/v1/monitoring"
WHY = {"days": 7, "reason": "Known payroll wallet"}


@pytest.fixture
def notified(monkeypatch):
    sent = []
    monkeypatch.setattr(monitoring, "_notify", lambda db, owner, alert, repeat=None: sent.append(alert["tx_hash"]))
    return sent


def _started():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.post(f"{M}/run")
    return client, wid


def _new_peer(client, name):
    FakeChain.rows.append((name, f"tb1-{name}", W, "1"))
    client.post(f"{M}/run")
    return next(a for a in alerts(client) if a["alert_type"] == "new_counterparty" and a["tx_hash"] == name)


def test_a_muted_type_is_recorded_without_notification_until_the_mute_ends(notified):
    client, wid = _started()
    first = _new_peer(client, "a1")
    assert first["status"] == "open" and "a1" in notified
    assert client.put(f"{M}/alerts/{first['id']}/mute", json=WHY).status_code == 200
    second = _new_peer(client, "a2")
    assert second["status"] == "resolved" and second["details"]["muted"]["reason"] == WHY["reason"]
    assert "a2" not in notified
    [item] = client.get(f"{M}/mutes").json()["items"]
    assert (item["watch_id"], item["alert_type"], item["muted_alerts"]) == (wid, "new_counterparty", 1)
    with connect() as db:
        db.execute("UPDATE monitor_mutes SET muted_until=?", ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),))
    third = _new_peer(client, "a3")
    assert third["status"] == "open" and "muted" not in third["details"] and "a3" in notified
    assert client.get(f"{M}/mutes").json()["items"] == []


def test_removing_a_mute_restores_alerts_and_both_steps_are_audited(notified):
    client, wid = _started()
    first = _new_peer(client, "b1")
    client.put(f"{M}/alerts/{first['id']}/mute", json=WHY)
    assert client.delete(f"{M}/mutes/{wid}/new_counterparty").status_code == 200
    assert client.delete(f"{M}/mutes/{wid}/new_counterparty").status_code == 404
    assert _new_peer(client, "b2")["status"] == "open" and "b2" in notified
    with connect() as db:
        actions = [r[0] for r in db.execute("SELECT action FROM audit_log WHERE action LIKE 'monitoring.alert_type_%'")]
    assert sorted(actions) == ["monitoring.alert_type_muted", "monitoring.alert_type_unmuted"]


def test_serious_alerts_and_coverage_gaps_can_never_be_muted(notified):
    client, wid = _started()
    first = _new_peer(client, "c1")
    now = datetime.now(timezone.utc)
    for alert_type in ("sanctions_match", "high_risk_counterparty", "coverage_gap", "domain_changed"):
        with connect() as db:
            db.execute("UPDATE monitor_alerts SET alert_type=? WHERE id=?", (alert_type, first["id"]))
        assert client.put(f"{M}/alerts/{first['id']}/mute", json=WHY).status_code == 422
    with connect() as db:                 # even a stored row does not silence a serious alert
        db.execute("INSERT INTO monitor_mutes VALUES (?,?,?,?,?,?,?,?)", (wid, "sanctions_match", "default", INV["id"], "stale row", "x",
                                                                         now.isoformat(), (now + timedelta(days=5)).isoformat()))
        row = db.execute("SELECT * FROM watchlist WHERE id=?", (wid,)).fetchone()
        assert monitoring._raise_alert(db, dict(row), "sanctions_match", "TEST FIXTURE", {}, "c2")
        assert db.execute("SELECT status FROM monitor_alerts WHERE tx_hash='c2'").fetchone()[0] == "open"
    assert "c2" in notified


def test_a_mute_needs_a_reason_a_limit_and_the_owner():
    client, wid = _started()
    url = f"{M}/alerts/{_new_peer(client, 'd1')['id']}/mute"
    for bad in ({"days": 7}, {"days": 31, "reason": "Known wallet"}, {"days": 0, "reason": "Known wallet"}, {"days": 7, "reason": "        "}):
        assert client.put(url, json=bad).status_code == 422
    client.put(url, json=WHY)
    as_user(INV2)
    assert client.put(url, json=WHY).status_code == 404
    assert client.get(f"{M}/mutes").json()["items"] == [] and client.delete(f"{M}/mutes/{wid}/new_counterparty").status_code == 404
    with connect() as db:                 # an assignee can see the alert but cannot mute it for its owner
        db.execute("UPDATE monitor_alerts SET assigned_user_id=?", (INV2["id"],))
    assert client.put(url, json=WHY).status_code == 403
    as_user({**SUPER, "tenant_id": "other"})
    assert client.get(f"{M}/mutes").json()["items"] == [] and client.delete(f"{M}/mutes/{wid}/new_counterparty").status_code == 404
    as_user(SUPER)
    assert len(client.get(f"{M}/mutes").json()["items"]) == 1


def test_muted_alerts_do_not_shorten_the_time_to_resolve():
    client, _ = _started()
    first = _new_peer(client, "e1")
    client.put(f"{M}/alerts/{first['id']}/mute", json=WHY)
    _new_peer(client, "e2")
    with connect() as db:
        item = next(i for i in alert_outcomes.register(db, "default")["items"] if i["alert_type"] == "new_counterparty")
        assert json.loads(db.execute("SELECT details_json FROM monitor_alerts WHERE tx_hash='e2'").fetchone()[0])["muted"]
    assert item["raised"] == 2 and item["resolved"] == 0 and item["median_hours_to_resolve"] is None
    assert not alert_mutes.can_mute("coverage_gap", "medium")
