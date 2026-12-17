"""S6.14 behavioural and multi-event detection. TEST FIXTURE transfers; no provider calls."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import monitor_behaviour as behaviour
from test_monitoring import INV, W, FakeChain, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from app.main import app

NOW = datetime.now(timezone.utc)


def _watch(rules=None):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    if rules:
        client.put(f"/api/v1/monitoring/rules/{wid}", json=rules)
    return client, wid


def _types(client):
    return [a["alert_type"] for a in alerts(client)]


def test_dormant_wallet_waking_up_is_flagged_once():
    FakeChain.stamps = {"old1": (NOW - timedelta(days=200)).isoformat()}
    client, _ = _watch()
    client.post("/api/v1/monitoring/run")                                  # baseline remembers day -200
    FakeChain.rows.append(("wake1", "tb1-old-peer", W, "1"))
    FakeChain.stamps["wake1"] = NOW.isoformat()
    client.post("/api/v1/monitoring/run")
    dormant = [a for a in alerts(client) if a["alert_type"] == "dormant_reactivated"]
    assert len(dormant) == 1 and dormant[0]["details"]["idle_days"] >= 199 and "not evidence" in dormant[0]["details"]["note"]


def test_recent_activity_is_not_dormant():
    FakeChain.stamps = {"old1": (NOW - timedelta(days=3)).isoformat()}
    client, _ = _watch()
    client.post("/api/v1/monitoring/run")
    FakeChain.rows.append(("next1", "tb1-old-peer", W, "1"))
    client.post("/api/v1/monitoring/run")
    assert "dormant_reactivated" not in _types(client)


def test_transfers_just_under_the_threshold_suggest_structuring():
    client, _ = _watch({"large_threshold": "10"})
    client.post("/api/v1/monitoring/run")
    FakeChain.rows += [(f"s{i}", f"tb1-p{i}", W, a) for i, a in enumerate(("9.5", "9.9", "8.1"))] + [("big", "tb1-px", W, "12")]
    client.post("/api/v1/monitoring/run")
    s = [a for a in alerts(client) if a["alert_type"] == "possible_structuring"]
    assert len(s) == 1 and sorted(s[0]["details"]["transfers"]) == ["s0", "s1", "s2"] and s[0]["details"]["direction"] == "in"


def test_two_near_threshold_transfers_are_not_structuring():
    client, _ = _watch({"large_threshold": "10"})
    client.post("/api/v1/monitoring/run")
    FakeChain.rows += [("n1", "tb1-a", W, "9.5"), ("n2", "tb1-b", W, "9.0"), ("n3", "tb1-c", W, "2")]
    client.post("/api/v1/monitoring/run")
    assert "possible_structuring" not in _types(client)


def test_velocity_spike_needs_a_baseline_and_a_large_jump():
    client, wid = _watch()
    client.post("/api/v1/monitoring/run")
    with connect() as db:
        behaviour.ensure_schema(db)
        for d in range(1, 9):                     # eight earlier active days with 2 transfers each
            db.execute("INSERT INTO monitor_daily_activity VALUES (?,?,?)",
                       (wid, (NOW - timedelta(days=d)).date().isoformat(), 2))
    FakeChain.rows += [(f"v{i}", f"tb1-v{i}", W, "1") for i in range(21)]
    for i in range(21):
        FakeChain.stamps[f"v{i}"] = NOW.isoformat()
    client.post("/api/v1/monitoring/run")
    v = [a for a in alerts(client) if a["alert_type"] == "velocity_spike"]
    assert len(v) == 1 and v[0]["details"]["transfers"] == 21 and v[0]["details"]["limit"] == 20


def test_three_serious_alert_types_within_an_hour_are_correlated():
    from app.intel.labels import add_label
    client, _ = _watch({"large_threshold": "5"})
    client.post("/api/v1/monitoring/run")
    with connect() as db:
        add_label(db, network="bitcoin", address="tb1-scam", label="Scam (test)", category="scam",
                  classification="PUBLICLY REPORTED", source="TEST FIXTURE", source_url="https://example.test",
                  created_by="test", tenant_id="default")
    FakeChain.rows += [("c1", "tb1-scam", W, "6")] + [(f"c{i}", f"tb1-q{i}", W, a) for i, a in ((2, "4.5"), (3, "4.6"), (4, "4.9"))]
    client.post("/api/v1/monitoring/run")
    types = _types(client)
    assert {"high_risk_counterparty", "large_transaction", "possible_structuring"} <= set(types)
    assert types.count("correlated_alerts") == 1
