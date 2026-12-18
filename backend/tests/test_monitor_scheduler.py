"""S6.15 adaptive quota-aware monitoring schedule. TEST FIXTURE watches; no provider calls."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.chains import base
from app.db import connect
from app.intel import monitor_behaviour, monitor_scheduler as ms, monitoring
from test_monitoring import INV, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from app.main import app

NOW = datetime.now(timezone.utc)


def _watches(n, network="bitcoin"):
    as_user(INV)
    client = TestClient(app)
    ids = []
    for _ in range(n):
        r = client.post("/api/v1/workspace/watchlist", json={"network": "bitcoin", "address": f"tb1-sched-{uuid.uuid4().hex[:8]}",
                                                             "kind": "watch"})
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    return ids


def _set(db, wid, *, checked=None, error=None, activity=None, baseline=1):
    monitoring.ensure_schema(db)
    monitoring._save_rules(db, monitoring._rules(db, wid))
    db.execute("UPDATE monitor_rules SET last_checked_at=?, last_error=?, baseline_done=? WHERE watch_id=?",
               (checked, error, baseline, wid))
    monitor_behaviour.ensure_schema(db)
    if activity:
        db.execute("INSERT OR REPLACE INTO monitor_behaviour_state VALUES (?,?)", (wid, activity))


def _alert(db, wid, severity):
    db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,
                  details_json,tx_hash,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (str(uuid.uuid4()), "default", INV["id"], wid, "bitcoin", "a", "large_transaction", severity, "t", "{}",
                str(uuid.uuid4()), NOW.isoformat(), NOW.isoformat()))


def test_priority_order_serious_alerts_then_failures_then_recent_activity():
    quiet_old, active, failing, serious = _watches(4)
    with connect() as db:
        _set(db, quiet_old, checked=(NOW - timedelta(days=1)).isoformat(), activity=(NOW - timedelta(days=5)).isoformat())
        _set(db, active, checked=(NOW - timedelta(minutes=5)).isoformat(), activity=(NOW - timedelta(hours=1)).isoformat())
        _set(db, failing, checked=(NOW - timedelta(minutes=5)).isoformat(), error="Provider rate limited (TEST)")
        _set(db, serious, checked=(NOW - timedelta(minutes=5)).isoformat())
        _alert(db, serious, "critical")
        plan = ms.plan(db, [quiet_old, active, failing, serious], NOW)
    assert plan["run"] == [serious, failing, active, quiet_old] and plan["deferred"] == []


def test_quiet_wallets_move_to_a_slower_cycle_but_new_ones_always_run():
    quiet, never_checked, no_baseline = _watches(3)
    with connect() as db:
        _set(db, quiet, checked=(NOW - timedelta(minutes=30)).isoformat(), activity=(NOW - timedelta(days=60)).isoformat())
        _set(db, never_checked, checked=None)
        _set(db, no_baseline, checked=(NOW - timedelta(minutes=30)).isoformat(), baseline=0)
        plan = ms.plan(db, [quiet, never_checked, no_baseline], NOW)
        later = ms.plan(db, [quiet], NOW + timedelta(hours=7))
    assert set(plan["run"]) == {never_checked, no_baseline}
    assert plan["deferred"] == [{"watch_id": quiet, "network": "bitcoin", "reason": "quiet wallet: checked on a slower cycle"}]
    assert later["run"] == [quiet]


def test_paused_provider_and_per_network_budget_defer_with_reasons(monkeypatch):
    ids = _watches(3)
    monkeypatch.setenv("AMLPRO_MONITOR_MAX_CHECKS_PER_NETWORK", "2")
    with connect() as db:
        for wid in ids:
            _set(db, wid, checked=None)
        plan = ms.plan(db, ids, NOW)
        assert len(plan["run"]) == 2 and plan["deferred"][0]["reason"] == "network check budget for this cycle used"
        from app.chains.registry import get_adapter
        from urllib.parse import urlsplit
        host = urlsplit(get_adapter("bitcoin").base_url).hostname
        base._BREAKER[host] = [base.BREAKER_THRESHOLD, 10 ** 12]
        try:
            paused = ms.plan(db, ids, NOW)
        finally:
            base._BREAKER.clear()
    assert paused["run"] == [] and {d["reason"] for d in paused["deferred"]} == {"provider paused after repeated failures"}


def test_scheduled_cycle_reports_deferrals_and_manual_runs_check_everything():
    quiet, = _watches(1)
    with connect() as db:
        _set(db, quiet, checked=(NOW - timedelta(minutes=10)).isoformat(), activity=(NOW - timedelta(days=90)).isoformat())
    summary = asyncio.run(monitoring.run_monitoring())
    assert summary["deferred"] == 1 and summary["deferred_reasons"] == {"quiet wallet: checked on a slower cycle": 1}
    manual = asyncio.run(monitoring.run_monitoring(owner_user_id=INV["id"]))
    assert manual["deferred"] == 0 and manual["checked"] >= 1
