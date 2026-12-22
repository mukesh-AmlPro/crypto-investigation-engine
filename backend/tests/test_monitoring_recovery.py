"""Monitoring missed-page recovery, outages, replay and idempotency (#139). Chain data is TEST FIXTURE data."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import ChainAdapter, SourceUnavailable, transfer
from app.db import connect
from app.intel import monitoring
from app.main import app

W = "tb1-watched"
INV = {"id": "inv-r1", "email": "inv-r1@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


class PagedChain(ChainAdapter):
    """Newest-first history with real cursors over PagedChain.rows; optional failure on a given page."""
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test data"}]
    rows: list = []
    fail_on_page: int | None = None
    calls: list = []

    def validate(self, a):
        return a

    async def history(self, address, limit=50, cursor=None):
        offset = int(cursor or 0)
        page_no = offset // limit + 1
        PagedChain.calls.append(page_no)
        if PagedChain.fail_on_page == page_no:
            raise SourceUnavailable("TEST FIXTURE outage")
        chunk = PagedChain.rows[offset:offset + limit]
        items = [transfer("bitcoin", h, from_address=f"tb1-peer-{h}", to_address=W, amount="1", asset="BTC", timestamp=ts,
                          source="TEST FIXTURE", address=address) for h, ts in chunk]
        more = offset + limit < len(PagedChain.rows)
        return self.history_result(address, items, next_cursor=str(offset + limit) if more else None, complete=not more)


def rows(prefix, n, ts=None):
    from datetime import datetime, timezone
    ts = ts or datetime.now(timezone.utc).isoformat()  # new activity is newer than the previous check
    return [(f"{prefix}{i}", ts) for i in range(n)]


@pytest.fixture()
def client(monkeypatch):
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    monkeypatch.setattr(monitoring, "get_adapter", lambda n: PagedChain())
    monkeypatch.setattr("app.intel.workspace.validate", lambda n, a: a)
    monkeypatch.delenv("AMLPRO_MONITOR_CATCHUP_PAGES", raising=False)
    # The baseline here is dated 2025; dormancy (S6.14) is tested in test_monitor_behaviour.py, not in recovery tests.
    monkeypatch.setenv("AMLPRO_DORMANT_DAYS", "100000")
    PagedChain.rows, PagedChain.fail_on_page, PagedChain.calls = rows("old", 3, "2025-01-01T00:00:00+00:00"), None, []
    with connect() as db:
        db.execute("INSERT OR IGNORE INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                   "VALUES (?,?,?,'x','x','investigator',1,'2026','2026')", (INV["id"], INV["email"], INV["id"]))
    app.dependency_overrides[get_current_user] = lambda: INV
    c = TestClient(app)
    yield c
    app.dependency_overrides.pop(get_current_user, None)


def setup_watch(client):
    wid = client.post("/api/v1/workspace/watchlist", json={"network": "bitcoin", "address": W, "kind": "watch"}).json()["id"]
    r = client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_activity": True, "alert_new_counterparty": False})
    assert r.status_code == 200, r.text
    first = asyncio.run(monitoring.check_watch(wid))
    assert first["status"] == "baseline" and first["alerts"] == 0
    return wid


def alert_types(client):
    return [a["alert_type"] for a in client.get("/api/v1/monitoring/alerts", params={"limit": 500}).json()["items"]]


def test_burst_larger_than_one_page_is_recovered(client):
    wid = setup_watch(client)
    PagedChain.rows = rows("new", 120) + PagedChain.rows
    PagedChain.calls = []
    out = asyncio.run(monitoring.check_watch(wid))
    assert out["pages_read"] == 3 and out["coverage_gap"] is False
    assert alert_types(client).count("activity") == 120 and "coverage_gap" not in alert_types(client)


def test_burst_beyond_the_bound_raises_a_coverage_gap_alert(client, monkeypatch):
    wid = setup_watch(client)
    monkeypatch.setenv("AMLPRO_MONITOR_CATCHUP_PAGES", "2")
    PagedChain.rows = rows("new", 150) + PagedChain.rows
    out = asyncio.run(monitoring.check_watch(wid))
    assert out["pages_read"] == 2 and out["coverage_gap"] is True
    types = alert_types(client)
    assert types.count("activity") == 100 and types.count("coverage_gap") == 1
    gap = next(a for a in client.get("/api/v1/monitoring/alerts").json()["items"] if a["alert_type"] == "coverage_gap")
    assert "more than 100 transfers" in gap["details"]["reason"] and gap["severity"] == "medium"


def test_outage_on_a_later_page_keeps_page_one_and_reports_the_gap(client):
    wid = setup_watch(client)
    PagedChain.rows = rows("new", 80) + PagedChain.rows
    PagedChain.fail_on_page = 2
    out = asyncio.run(monitoring.check_watch(wid))
    assert out["status"] == "checked" and out["coverage_gap"] is True
    types = alert_types(client)
    assert types.count("activity") == 50 and types.count("coverage_gap") == 1


def test_outage_on_the_first_page_is_an_error_not_an_alert(client):
    wid = setup_watch(client)
    PagedChain.fail_on_page = 1
    out = asyncio.run(monitoring.check_watch(wid))
    assert out["status"] == "error" and "outage" in out["error"]
    assert "coverage_gap" not in alert_types(client) and "activity" not in alert_types(client)
    PagedChain.fail_on_page = None
    PagedChain.rows = rows("late", 2) + PagedChain.rows
    assert asyncio.run(monitoring.check_watch(wid))["alerts"] == 2  # recovered on the next check


def test_replayed_and_reorged_transfers_never_alert_twice(client):
    wid = setup_watch(client)
    PagedChain.rows = rows("new", 5) + PagedChain.rows
    assert asyncio.run(monitoring.check_watch(wid))["alerts"] == 5
    # Same transfers delivered again (replay), then dropped and re-included (reorg re-mined with the same hash).
    assert asyncio.run(monitoring.check_watch(wid))["alerts"] == 0
    kept = PagedChain.rows
    PagedChain.rows = [r for r in kept if r[0] != "new2"]
    assert asyncio.run(monitoring.check_watch(wid))["alerts"] == 0
    PagedChain.rows = kept
    assert asyncio.run(monitoring.check_watch(wid))["alerts"] == 0
    assert alert_types(client).count("activity") == 5


def test_walk_stops_at_transfers_older_than_the_last_successful_check(client):
    wid = setup_watch(client)
    # Provider re-keyed old transfers (no overlap with seen keys), but they predate the last successful check.
    PagedChain.rows = rows("new", 10) + rows("rekeyed", 200, "2020-01-01T00:00:00+00:00")
    PagedChain.calls = []
    out = asyncio.run(monitoring.check_watch(wid))
    assert out["pages_read"] == 1 and out["coverage_gap"] is False


def test_lagged_transfer_just_before_the_previous_check_is_still_read(client):
    from datetime import datetime, timedelta, timezone
    wid = setup_watch(client)
    lagged = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    PagedChain.rows = rows("new", 50) + rows("lagged", 3, lagged) + PagedChain.rows
    out = asyncio.run(monitoring.check_watch(wid))
    assert out["pages_read"] == 2 and alert_types(client).count("activity") == 53


def test_status_discloses_polling_and_recovery_bound(client, monkeypatch):
    monkeypatch.setenv("AMLPRO_MONITOR_BSC_SUBSCRIPTIONS", "off")
    s = client.get("/api/v1/monitoring/status").json()
    assert s["mode"] == "polling" and s["real_time"] is False
    assert s["missed_page_recovery"] == {"max_pages_per_check": 5, "page_size": 50}
    assert "coverage gap" in s["coverage"] and "not real-time" in s["coverage"]


def test_restart_finishes_incomplete_history_without_duplicate_alerts(client):
    wid = setup_watch(client)
    rule_url = f"/api/v1/monitoring/rules/{wid}"
    baseline = client.get(rule_url).json()["last_success_at"]
    PagedChain.rows = rows("restart", 80) + PagedChain.rows
    PagedChain.fail_on_page = 2
    failed = asyncio.run(monitoring.check_watch(wid))
    assert failed["coverage_gap"]
    assert client.get(rule_url).json()["last_success_at"] == baseline

    child = """
import asyncio
import json
import sys
from tests.test_monitoring_recovery import PagedChain, monitoring

PagedChain.rows = json.loads(sys.argv[2])
monitoring.get_adapter = lambda network: PagedChain()
print(json.dumps(asyncio.run(monitoring.check_watch(sys.argv[1]))))
"""
    restarted = subprocess.run(
        [sys.executable, "-c", child, wid, json.dumps(PagedChain.rows)],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=30,
    )
    assert restarted.returncode == 0, restarted.stderr
    completed = json.loads(restarted.stdout.strip().splitlines()[-1])
    assert completed["coverage_gap"] is False
    assert completed["alerts"] == 30
    assert client.get(rule_url).json()["last_success_at"] > baseline
    items = client.get("/api/v1/monitoring/alerts", params={"limit": 500}).json()["items"]
    hashes = [item["tx_hash"] for item in items if item["alert_type"] == "activity"]
    assert len(hashes) == len(set(hashes)) == 80


def test_health_distinguishes_partial_success_from_reconciled_history(client):
    wid = setup_watch(client)
    PagedChain.rows = rows("new", 80) + PagedChain.rows
    PagedChain.fail_on_page = 2
    assert asyncio.run(monitoring.check_watch(wid))["coverage_gap"]
    url = f"/api/v1/monitoring/health/{wid}"
    impact = client.get(url).json()["outage_impact"]
    assert impact["status"] == "gap_reported"
    assert impact["unresolved_gap_alerts"] == 1
    PagedChain.fail_on_page = None
    assert asyncio.run(monitoring.reconcile_watch(wid))["window_closed"]
    recovered = client.get(url).json()["outage_impact"]
    assert recovered["unresolved_gap_alerts"] == 0
    assert recovered["status"] == "no_disruption_reported"
