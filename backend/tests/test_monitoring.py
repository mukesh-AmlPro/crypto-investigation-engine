"""Monitoring and alerts (section 28). All chain data here is TEST FIXTURE data."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app import audit
from app.chains.base import ChainAdapter, SourceUnavailable, now_iso, transfer
from app.db import connect
from app.intel import monitoring
from app.main import app

W = "tb1-watched"
SUPER = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
INV = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
INV2 = {"id": "inv-2", "email": "inv2@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


class FakeChain(ChainAdapter):
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test data"}]
    rows: list = []
    stamps: dict = {}
    extras: dict = {}

    def validate(self, a):
        return a

    async def history(self, address, limit=50, cursor=None):
        items = []
        for h, f, t, a in FakeChain.rows:
            item = transfer("bitcoin", h, from_address=f, to_address=t, amount=a,
                            asset=FakeChain.extras.get(h, {}).get("asset", "BTC"),
                            kind=FakeChain.extras.get(h, {}).get("kind", "native"),
                            timestamp=FakeChain.stamps.get(h, now_iso()), source="TEST FIXTURE", address=address)
            items.append(item)
        return self.history_result(address, items, complete=None)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    monkeypatch.setattr(monitoring, "get_adapter", lambda n: FakeChain())
    monkeypatch.setattr("app.intel.workspace.validate", lambda n, a: a)
    FakeChain.rows = [("old1", "tb1-old-peer", W, "1")]
    FakeChain.stamps = {}
    FakeChain.extras = {}
    with connect() as db:
        for u in (INV, INV2):
            db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                       "VALUES (?,?,?,'x','x','investigator',1,'2026','2026')", (u["id"], u["email"], u["id"]))
    yield


def as_user(u):
    app.dependency_overrides[get_current_user] = lambda: u


def watch(client):
    r = client.post("/api/v1/workspace/watchlist", json={"network": "bitcoin", "address": W, "kind": "watch"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def alerts(client, **params):
    return client.get("/api/v1/monitoring/alerts", params=params).json()["items"]


def test_baseline_then_new_counterparty_and_large_transfer():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"large_threshold": "5"}).status_code == 200
    first = client.post("/api/v1/monitoring/run").json()
    assert first["results"][0]["status"] == "baseline" and alerts(client) == []  # no alerts on existing history
    FakeChain.rows.append(("new1", W, "tb1-new-peer", "7.5"))
    second = client.post("/api/v1/monitoring/run").json()
    assert second["alerts"] == 2
    types = {a["alert_type"] for a in alerts(client)}
    assert types == {"new_counterparty", "large_transaction"}
    # Running again does not duplicate alerts.
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0


def test_dust_and_poisoning_suppress_only_low_signal_alerts_and_are_audited():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={
        "alert_activity": True, "alert_new_counterparty": True,
        "alert_high_risk": False, "alert_sanctions": False, "alert_flagged_inflow": False,
        "large_threshold": "5",
    }).status_code == 200
    assert client.post("/api/v1/monitoring/run").json()["results"][0]["status"] == "baseline"

    real = "0x1234aaaa11112222333344445555666677778900"
    lookalike = "0x1234bbbb11112222333344445555666677778900"
    FakeChain.rows.extend([
        ("real-a", real, W, "1"),
        ("real-b", real, W, "1"),
        ("real-c", real, W, "1"),
        ("lookalike", lookalike, W, "10"),
        ("token-dust", "tb1-dust-peer", W, "0.0000005"),
        ("zero-value", "tb1-zero-peer", W, "0"),
    ])
    FakeChain.extras["token-dust"] = {"asset": "USDT", "kind": "token"}

    result = client.post("/api/v1/monitoring/run").json()
    per_watch = result["results"][0]
    assert result["suppressed_noise_alerts"] == per_watch["suppressed_noise_alerts"] == 6
    assert result["alerts"] == 5  # three activity alerts for the legitimate peer, one new-peer alert, one threshold alert
    rows = alerts(client)
    assert {row["tx_hash"] for row in rows if row["alert_type"] == "large_transaction"} == {"lookalike"}
    assert not {"lookalike", "token-dust", "zero-value"} & {
        row["tx_hash"] for row in rows if row["alert_type"] in {"activity", "new_counterparty"}
    }

    with connect() as db:
        events = db.execute(
            "SELECT * FROM audit_log WHERE action='monitoring.noise_alerts_suppressed' AND target_type='monitor_alert_suppression'"
        ).fetchall()
        assert len(events) == 1
        details = json.loads(events[0]["details_json"])
        assert details["suppressed_alert_count"] == 6 and details["transfer_count"] == 3
        by_hash = {item["tx_hash"]: item["flags"] for item in details["transfers"]}
        assert "lookalike_address" in by_hash["lookalike"]
        assert "dust_token" in by_hash["token-dust"]
        assert "zero_value" in by_hash["zero-value"]
        assert audit.verify_chain(db)["valid"]

    assert client.post("/api/v1/monitoring/run").json()["suppressed_noise_alerts"] == 0
    with connect() as db:
        assert db.execute(
            "SELECT COUNT(*) FROM audit_log WHERE action='monitoring.noise_alerts_suppressed'"
        ).fetchone()[0] == 1


def test_partial_poll_retries_past_alerted_rows_and_keeps_success_boundary(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={
        "alert_activity": True, "alert_new_counterparty": False,
        "alert_high_risk": False, "alert_sanctions": False,
    }).status_code == 200
    assert client.post("/api/v1/monitoring/run").json()["results"][0]["status"] == "baseline"

    def rules():
        return client.get(f"/api/v1/monitoring/rules/{wid}").json()

    checkpoint = rules()["last_success_at"]
    calls = []
    flaky = True

    async def history(self, address, limit=50, cursor=None):
        calls.append(cursor)
        if cursor and flaky:
            raise SourceUnavailable("temporary provider failure")
        rows = ["new2", "old1"] if cursor else ["new1"]
        items = [transfer("bitcoin", h, from_address="tb1-old-peer", to_address=W, amount="1", asset="BTC",
                          timestamp=monitoring.now_iso(), address=address, source="TEST FIXTURE") for h in rows]
        return self.history_result(address, items, next_cursor=None if cursor else "older")

    monkeypatch.setattr(FakeChain, "history", history)
    partial = client.post("/api/v1/monitoring/run").json()
    assert partial["results"][0]["coverage_gap"] and partial["coverage_gaps"] == 1
    assert rules()["last_success_at"] == checkpoint and "temporary provider failure" in rules()["last_error"]
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0
    assert calls == [None, "older", None, "older"]
    assert sum(a["alert_type"] == "coverage_gap" for a in alerts(client)) == 1

    flaky = False
    resumed = client.post("/api/v1/monitoring/run").json()
    assert not resumed["results"][0]["coverage_gap"] and resumed["coverage_gaps"] == 0 and resumed["alerts"] == 1
    assert rules()["last_success_at"] != checkpoint and rules()["last_error"] is None
    assert {a["tx_hash"] for a in alerts(client) if a["alert_type"] == "activity"} == {"new1", "new2"}


def test_empty_continuation_is_read_and_repeated_cursor_is_a_gap():
    class EmptyPages:
        cursors = []

        async def history(self, address, limit, cursor=None):
            self.cursors.append(cursor)
            return {"items": [], "next_cursor": "older"}

    adapter = EmptyPages()
    result = asyncio.run(monitoring.read_since_last_check(adapter, W, set(), None, False))
    assert adapter.cursors == [None, "older"]
    assert result["gap"] and "repeated history cursor" in result["gap_reason"]

def test_empty_block_scan_pages_older_than_the_last_check_reach_coverage():
    """Production 2027-01-02: a quiet contract read by RPC block scan gave empty pages with a cursor; five of them
    were reported as 'more than 250 transfers arrived' within 90 seconds. The scanned range's time ends the walk."""
    last_check = datetime(2027, 1, 2, 6, 13, tzinfo=timezone.utc)

    class QuietScan:
        cursors = []

        async def history(self, address, limit, cursor=None):
            self.cursors.append(cursor)
            n = len(self.cursors)
            older = (last_check - timedelta(days=4 * n)).isoformat()
            return {"items": [], "next_cursor": f"rpc-{n}", "partial_source": "rpc_logs",
                    "scanned_range": {"from_block": 100 - n, "to_block": 101 - n, "from_time": older}}

    adapter = QuietScan()
    result = asyncio.run(monitoring.read_since_last_check(adapter, W, set(), last_check, False))
    assert adapter.cursors == [None] and not result["gap"] and result["pages"] == 1


def test_empty_explorer_pages_stop_at_the_time_of_the_oldest_block_they_reached():
    """Production 2027-01-02: the Compound Governor's explorer pages held only votes and proposals, which move
    nothing, so five empty pages were still reported as a gap. The oldest block every list reached ends the walk."""
    last_check = datetime(2027, 1, 2, 6, 13, tzinfo=timezone.utc)

    class CallsOnly:
        cursors, heights = [], []

        async def history(self, address, limit, cursor=None):
            self.cursors.append(cursor)
            n = len(self.cursors)
            return {"items": [], "next_cursor": f"page-{n}", "read_from": {"native": 2000 - n, "token": 0, "internal": 2100 - n}}

        async def block(self, height):
            self.heights.append(height)
            return {"height": height, "timestamp": (last_check - timedelta(days=30)).isoformat()}

    adapter = CallsOnly()
    result = asyncio.run(monitoring.read_since_last_check(adapter, W, set(), last_check, False))
    assert adapter.cursors == [None] and adapter.heights == [2099] and not result["gap"]


def test_empty_pages_whose_reach_is_unknown_stay_a_gap():
    class Unknown:
        cursors = []

        async def history(self, address, limit, cursor=None):
            self.cursors.append(cursor)
            return {"items": [], "next_cursor": f"p{len(self.cursors)}", "read_from": {"native": 50, "token": None}}

        async def block(self, height):
            raise AssertionError("an unknown reach must not be turned into a time")

    result = asyncio.run(monitoring.read_since_last_check(Unknown(), W, set(), datetime(2027, 1, 2, tzinfo=timezone.utc), False))
    assert result["gap"] and result["pages"] == monitoring.catchup_pages()


def test_empty_pages_that_never_reach_the_last_check_are_a_gap_with_a_true_reason():
    class NoTime:
        cursors = []

        async def history(self, address, limit, cursor=None):
            self.cursors.append(cursor)
            return {"items": [], "next_cursor": f"page-{len(self.cursors)}"}

    adapter = NoTime()
    result = asyncio.run(monitoring.read_since_last_check(adapter, W, set(), datetime(2027, 1, 2, tzinfo=timezone.utc), False))
    pages = monitoring.catchup_pages()
    assert result["gap"] and result["pages"] == pages
    assert result["gap_reason"] == f"{pages} history pages (0 transfers) did not reach the last check; older transfers in that window were not read"
    assert "more than" not in result["gap_reason"]


def test_parallel_alert_case_requests_create_one_case(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    watch(client)
    client.post("/api/v1/monitoring/run")
    FakeChain.rows.append(("new1", W, "tb1-new-peer", "5"))
    client.post("/api/v1/monitoring/run")
    alert_id = alerts(client)[0]["id"]
    initial_read, other_read = Event(), Event()
    original = monitoring._get_alert

    def spot_crossing_reads(db, identifier, user):
        row = original(db, identifier, user)
        if initial_read.is_set():
            other_read.set()
        else:
            initial_read.set()
            other_read.wait(1)
        return row

    monkeypatch.setattr(monitoring, "_get_alert", spot_crossing_reads)

    def create():
        try:
            return monitoring.case_from_alert(alert_id, INV)
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(create)
        assert initial_read.wait(5)
        second = executor.submit(create)
        results = [first.result(timeout=10), second.result(timeout=10)]
    assert sum(isinstance(result, dict) for result in results) == 1
    assert 409 in results
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == 1


def test_direction_and_asset_filters():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"direction": "in", "assets": "USDT"})
    client.post("/api/v1/monitoring/run")
    FakeChain.rows.append(("in-btc", "tb1-sender", W, "1"))
    client.post("/api/v1/monitoring/run")
    assert alerts(client) == []  # BTC filtered out by the asset filter


def test_high_risk_and_sanctions_alerts():
    from app.intel.labels import add_label
    as_user(INV)
    client = TestClient(app)
    watch(client)
    client.post("/api/v1/monitoring/run")
    with connect() as db:
        add_label(db, network="bitcoin", address="tb1-scammer", label="Scam wallet (test)", category="scam",
                  classification="PUBLICLY REPORTED", source="TEST FIXTURE", source_url="https://example.test",
                  created_by="test", tenant_id="default")
    FakeChain.rows.append(("scam1", W, "tb1-scammer", "0.5"))
    client.post("/api/v1/monitoring/run")
    a = {x["alert_type"]: x for x in alerts(client)}
    assert a["high_risk_counterparty"]["severity"] == "high"
    assert a["high_risk_counterparty"]["details"]["labels"][0]["source"] == "TEST FIXTURE"


def test_alert_workflow_privacy_and_case_creation():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_activity": True})
    client.post("/api/v1/monitoring/run")
    FakeChain.rows.append(("act1", "tb1-old-peer", W, "2"))
    client.post("/api/v1/monitoring/run")
    alert = alerts(client)[0]
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"status": "acknowledged"}).json()["status"] == "acknowledged"
    # Investigators can assign only to themselves.
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"assigned_to": "inv2@example.test"}).status_code == 403
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"assigned_to": "inv@example.test"}).status_code == 200
    made = client.post(f"/api/v1/monitoring/alerts/{alert['id']}/case")
    assert made.status_code == 201, made.text
    case = client.get(f"/api/v1/cases/{made.json()['case_id']}").json()
    assert case["subject_address"] == W and "Monitoring alert" in case["notes"][0]["body"]
    assert client.post(f"/api/v1/monitoring/alerts/{alert['id']}/case").status_code == 409
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"status": "resolved"}).json()["resolved_at"]
    # Another investigator cannot see or change this alert or its rules.
    as_user(INV2)
    assert alerts(client) == []
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"status": "open"}).status_code == 404
    assert client.get(f"/api/v1/monitoring/rules/{wid}").status_code == 404
    # The Super Admin sees every alert and can assign it to anyone.
    as_user(SUPER)
    assert len(alerts(client)) == 1
    assert client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"assigned_to": "inv2@example.test"}).status_code == 200
    as_user(INV2)
    linked = alerts(client)
    assert len(linked) == 1  # now visible to the assignee
    assert linked[0]["case_id"] == case["id"]
    assert client.get(f"/api/v1/cases/{case['id']}").status_code == 404


def test_rules_validation_status_and_preferences():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"large_threshold": "-1"}).status_code == 422
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"direction": "sideways"}).status_code == 422
    st = client.get("/api/v1/monitoring/status").json()
    assert st["real_time"] is False and "not real-time" in st["coverage"]
    prefs = client.put("/api/v1/monitoring/preferences", json={"email_enabled": True, "min_severity": "critical"}).json()
    assert prefs["email_enabled"] is True and prefs["email_configured_on_server"] is False
    assert "not configured" in prefs["note"]


def test_bulk_alert_updates_are_atomic_scoped_and_audited():
    as_user(INV)
    client = TestClient(app)
    url = "/api/v1/monitoring/alerts/bulk"
    with connect() as db:
        monitoring.ensure_schema(db)
        for key, tenant, owner in [("a", "default", INV), ("b", "default", INV),
                                   ("foreign", "other", INV), ("private", "default", INV2)]:
            db.execute("""INSERT INTO monitor_alerts
                (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,
                 details_json,tx_hash,status,created_at,updated_at)
                VALUES (?,?,?,'watch','bitcoin',?,'activity','low','fixture','{}',?,'open','t','t')""",
                       (key, tenant, owner["id"], W, key))
    selection = [{"id": key, "updated_at": "t"} for key in ("a", "b")]
    changes = {"status": "resolved", "assigned_to": INV["email"]}

    def submit(items, patch=changes):
        return client.post(url, json={"alerts": items, "changes": patch})

    for invalid in ([], selection * 2, selection * 26):
        assert submit(invalid).status_code == 422
    assert submit(selection, {}).status_code == 422
    assert submit(selection, {"assigned_to": INV2["email"]}).status_code == 403
    for key in ("foreign", "private", "missing"):
        assert submit([selection[0], {"id": key, "updated_at": "t"}]).status_code == 404
    assert submit([selection[0], {"id": "b", "updated_at": "old"}]).status_code == 409
    assert {a["id"]: a["status"] for a in alerts(client)} == {"a": "open", "b": "open"}
    result = submit(selection)
    assert result.status_code == 200 and result.json()["batch_size"] == 2
    assert submit(selection).status_code == 409
    with connect() as db:
        logs = db.execute("SELECT details_json FROM audit_log WHERE action='monitoring.alert_updated'").fetchall()
        assert len(logs) == 2
        assert {json.loads(r[0])["batch_id"] for r in logs} == {result.json()["batch_id"]}
    resolved = alerts(client, status="resolved")
    assert len(resolved) == 2
    for row in resolved:
        assert row["resolved_at"] and row["assigned_user_id"] == INV["id"]


def test_alerts_keyset_pagination_is_stable_and_validates_cursor():
    as_user(INV)
    client = TestClient(app)
    with connect() as db:
        monitoring.ensure_schema(db)
        for i in range(5):
            db.execute(
                """INSERT INTO monitor_alerts
                   (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,details_json,
                    tx_hash,status,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (f"page-{i}", "default", INV["id"], "watch-page", "bitcoin", W, "activity", "low",
                 f"Alert {i}", "{}", f"tx-page-{i}", "open", f"2026-01-01T00:00:0{i}+00:00", "2026-01-01T00:00:00+00:00"),
            )
    first = client.get("/api/v1/monitoring/alerts", params={"limit": 2}).json()
    assert [item["id"] for item in first["items"]] == ["page-4", "page-3"]
    assert first["has_more"] is True and first["next_cursor"]
    second = client.get("/api/v1/monitoring/alerts", params={"limit": 2, "cursor": first["next_cursor"]}).json()
    third = client.get("/api/v1/monitoring/alerts", params={"limit": 2, "cursor": second["next_cursor"]}).json()
    ids = [item["id"] for page in (first, second, third) for item in page["items"]]
    assert ids == ["page-4", "page-3", "page-2", "page-1", "page-0"]
    assert len(ids) == len(set(ids))
    assert third["has_more"] is False and third["next_cursor"] is None
    assert first["counts"] == {"open": 5}
    assert client.get("/api/v1/monitoring/alerts", params={"cursor": "not-a-valid-cursor"}).status_code == 400


def test_source_errors_are_recorded_not_alerted(monkeypatch):
    from app.chains.base import ChainError

    class Broken(FakeChain):
        async def history(self, *a, **k):
            raise ChainError("TEST FIXTURE outage")

    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    monkeypatch.setattr(monitoring, "get_adapter", lambda n: Broken())
    r = client.post("/api/v1/monitoring/run").json()
    assert r["errors"] == 1 and r["results"][0]["error"] == "TEST FIXTURE outage"
    failed_rules = client.get(f"/api/v1/monitoring/rules/{wid}").json()
    assert failed_rules["last_error"] == "TEST FIXTURE outage"
    assert failed_rules["last_attempt_at"] and failed_rules["last_success_at"] is None
    assert failed_rules["last_checked_at"] is None


def test_background_run_covers_all_users():
    as_user(INV)
    client = TestClient(app)
    watch(client)
    as_user(INV2)
    watch(client)
    result = asyncio.run(monitoring.run_monitoring())
    assert result["checked"] == 2 and monitoring.STATE["last_run_at"]


def test_status_discloses_bsc_event_subscription_and_polling_fallback(monkeypatch):
    as_user(INV)
    monkeypatch.setenv("AMLPRO_MONITOR_BSC_SUBSCRIPTIONS", "true")
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")
    status = TestClient(app).get("/api/v1/monitoring/status").json()
    assert status["real_time"] is False
    assert status["mode"] == "websocket_accelerated_polling"
    assert status["event_subscription"]["enabled"] is True
    assert status["event_subscription"]["network"] == "bnb-smart-chain"
    assert status["event_subscription"]["event"] == "newHeads"
    assert status["event_subscription"]["provider"] == "bsc-rpc.publicnode.com"
    assert status["event_subscription"]["fallback"] == "periodic address-history polling"
    assert "does not stream transaction evidence directly" in status["coverage"]


def test_new_head_subscription_triggers_only_bounded_bsc_history_checks(monkeypatch):
    calls = []

    async def fake_run_monitoring(owner_user_id=None, network_id=None):
        calls.append(network_id)
        return {"checked": 1, "alerts": 0, "errors": 0}

    monkeypatch.setattr(monitoring, "run_monitoring", fake_run_monitoring)
    sub = "0xsubscription"
    def event(block_hash, number):
        return {"jsonrpc": "2.0", "method": "eth_subscription",
                "params": {"subscription": sub, "result": {"hash": block_hash, "number": number}}}

    block, checked_at, handled = asyncio.run(monitoring.process_new_head(event("0xaaa", "0x1"), sub, None, 0, now=1000))
    assert handled is True and block == "0xaaa" and checked_at == 1000
    block, checked_at, handled = asyncio.run(monitoring.process_new_head(event("0xbbb", "0x2"), sub, block, checked_at, now=1100))
    assert handled is True and block == "0xbbb" and checked_at == 1000
    assert calls == ["bnb-smart-chain"]
    block, checked_at, handled = asyncio.run(monitoring.process_new_head(event("0xccc", "0x3"), sub, block, checked_at, now=1301))
    assert handled is True and checked_at == 1301
    assert calls == ["bnb-smart-chain", "bnb-smart-chain"]


def test_subscription_falls_back_to_polling_when_disabled(monkeypatch):
    as_user(INV)
    monkeypatch.setenv("AMLPRO_MONITOR_BSC_SUBSCRIPTIONS", "off")
    status = TestClient(app).get("/api/v1/monitoring/status").json()
    assert status["mode"] == "polling"
    assert status["real_time"] is False
    assert status["event_subscription"]["enabled"] is False
    assert status["event_subscription"]["status"] == "disabled"


# ------------------------------------------------------------------ opt-in pending (mempool) alerts, Phase B A16
PENDING_TXID = "ab" * 32


def pending_snapshot(direction="in"):
    peer = "tb1-mempool-peer"
    frm, to = (peer, W) if direction == "in" else (W, peer)
    return {"observed_at": "2026-12-10T00:00:00+00:00", "source": "TEST FIXTURE", "transaction_count": 1,
            "transactions": [{"txid": PENDING_TXID, "fee": "0.000007", "inputs": ["cd" * 32 + ":1"],
                              "transfers": [transfer("bitcoin", PENDING_TXID, from_address=frm, to_address=to,
                                                     amount="0.5", asset="BTC", address=W, status="pending",
                                                     source="TEST FIXTURE")]}]}


def test_pending_alerts_are_opt_in_deduplicated_and_carry_inputs(monkeypatch):
    calls = []

    async def pending(self, address, limit=50):
        calls.append(address)
        return pending_snapshot()

    monkeypatch.setattr(FakeChain, "pending", pending, raising=False)
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.post("/api/v1/monitoring/run")                       # baseline
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0 and calls == []   # off by default
    rules = client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_pending": True}).json()
    assert rules["alert_pending"] == 1
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 1
    alert = next(a for a in alerts(client) if a["alert_type"] == "pending_transaction")
    assert alert["severity"] == "medium" and alert["tx_hash"] == "pending:" + PENDING_TXID
    assert alert["details"]["inputs"] == ["cd" * 32 + ":1"] and "not confirmed" in alert["details"]["note"]
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0   # same transaction is not alerted twice


def test_pending_alerts_respect_direction_and_never_fail_the_watch(monkeypatch):
    async def outgoing(self, address, limit=50):
        return pending_snapshot("out")

    monkeypatch.setattr(FakeChain, "pending", outgoing, raising=False)
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.post("/api/v1/monitoring/run")
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_pending": True, "direction": "in"})
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0

    async def broken(self, address, limit=50):
        raise SourceUnavailable("mempool endpoint down")

    monkeypatch.setattr(FakeChain, "pending", broken, raising=False)
    result = client.post("/api/v1/monitoring/run").json()["results"][0]
    assert result["status"] == "checked" and result["pending"]["status"] == "error"


def test_pending_rule_is_ignored_on_networks_without_a_mempool_snapshot():
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.post("/api/v1/monitoring/run")
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_pending": True})
    result = client.post("/api/v1/monitoring/run").json()["results"][0]
    assert result["pending"]["status"] == "not_supported" and result["alerts"] == 0


def test_alert_hub_comments_assignee_and_filters():
    as_user(INV)
    client = TestClient(app)
    watch(client)
    client.post("/api/v1/monitoring/run")
    FakeChain.rows.append(("hub1", "tb1-new-peer", W, "2"))
    client.post("/api/v1/monitoring/run")
    alert = alerts(client)[0]
    assert alert["assignee_email"] is None and alert["comment_count"] == 0
    assert [a["email"] for a in client.get("/api/v1/monitoring/assignees").json()["items"]] == ["inv@example.test"]
    assert alerts(client, assigned="me") == []
    assert len(alerts(client, assigned="unassigned")) == 1
    client.patch(f"/api/v1/monitoring/alerts/{alert['id']}", json={"assigned_to": "inv@example.test"})
    mine = alerts(client, assigned="me")
    assert len(mine) == 1 and mine[0]["assignee_email"] == "inv@example.test"
    assert alerts(client, severity="critical") == []
    assert client.post(f"/api/v1/monitoring/alerts/{alert['id']}/comments", json={"body": "   "}).status_code == 422
    r = client.post(f"/api/v1/monitoring/alerts/{alert['id']}/comments", json={"body": "Checked: <b>exchange</b> deposit"})
    assert r.status_code == 201
    assert r.json()["items"][0] == {**r.json()["items"][0], "author": "inv@example.test", "body": "Checked: <b>exchange</b> deposit"}
    assert alerts(client)[0]["comment_count"] == 1
    # Someone without access cannot read or add comments.
    as_user(INV2)
    assert client.get(f"/api/v1/monitoring/alerts/{alert['id']}/comments").status_code == 404
    assert client.post(f"/api/v1/monitoring/alerts/{alert['id']}/comments", json={"body": "x"}).status_code == 404
    # The Super Admin sees every active user as an assignee and can read the thread.
    as_user(SUPER)
    emails = [a["email"] for a in client.get("/api/v1/monitoring/assignees").json()["items"]]
    assert {"inv@example.test", "inv2@example.test"} <= set(emails)
    assert len(client.get(f"/api/v1/monitoring/alerts/{alert['id']}/comments").json()["items"]) == 1


def test_new_block_accelerators_for_six_evm_networks(monkeypatch):
    """S6.5: keyless newHeads triggers beyond BNB, chosen by env, each only a scheduling hint for its own network."""
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")
    monkeypatch.delenv("AMLPRO_MONITOR_SUBSCRIPTION_NETWORKS", raising=False)
    monkeypatch.delenv("AMLPRO_MONITOR_BSC_SUBSCRIPTIONS", raising=False)
    assert monitoring.subscription_networks() == list(monitoring.EVENT_NETWORKS)
    assert monitoring.subscription_provider("ethereum") == "ethereum-rpc.publicnode.com"
    monkeypatch.setenv("AMLPRO_MONITOR_SUBSCRIPTION_NETWORKS", "ethereum, polygon, solana")
    assert monitoring.subscription_networks() == ["ethereum", "polygon"]  # unknown or non-EVM names ignored
    assert monitoring.subscription_enabled() is False and monitoring.subscription_enabled("ethereum") is True
    monkeypatch.setenv("AMLPRO_MONITOR_SUBSCRIPTION_NETWORKS", "bnb-smart-chain,ethereum")
    monkeypatch.setenv("AMLPRO_MONITOR_BSC_SUBSCRIPTIONS", "false")
    assert monitoring.subscription_networks() == ["ethereum"]
    monkeypatch.setenv("AMLPRO_SOURCE_ETHEREUM_WS_URL", "wss://my-node.example.test/ws")
    assert monitoring.subscription_provider("ethereum") == "my-node.example.test"
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "0")
    assert monitoring.subscription_networks() == []  # nothing runs when the background job is off

    calls = []

    async def fake_run_monitoring(owner_user_id=None, network_id=None):
        calls.append(network_id)
        return {"checked": 1, "alerts": 0, "errors": 0}
    monkeypatch.setattr(monitoring, "run_monitoring", fake_run_monitoring)
    msg = {"jsonrpc": "2.0", "method": "eth_subscription", "params": {"subscription": "s", "result": {"hash": "0xabc", "number": "0x9"}}}
    asyncio.run(monitoring.process_new_head(msg, "s", None, 0, now=1000, network="ethereum"))
    assert calls == ["ethereum"] and monitoring.SUBSCRIPTION_STATES["ethereum"]["last_block"] == "0x9"
    assert monitoring.SUBSCRIPTION_STATES["bnb-smart-chain"]["last_block"] != "0x9"


def test_no_alert_for_activity_from_before_the_watch_was_added():
    """A later poll can reach further back than the baseline page (another provider): older rows never alert."""
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"large_threshold": "1"})
    assert client.post("/api/v1/monitoring/run").json()["results"][0]["status"] == "baseline"
    FakeChain.rows.append(("older", "tb1-earlier-peer", W, "9"))
    FakeChain.stamps["older"] = "2020-01-01T00:00:00+00:00"
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 0
    FakeChain.rows.append(("newer", "tb1-later-peer", W, "9"))
    assert client.post("/api/v1/monitoring/run").json()["alerts"] == 2



def test_per_watch_health_exposes_schedule_and_enforces_watch_ownership(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")
    assert client.post("/api/v1/monitoring/run").json()["results"][0]["status"] == "baseline"

    health = client.get(f"/api/v1/monitoring/health/{wid}")
    assert health.status_code == 200
    body = health.json()
    assert body["last_check_at"] and body["last_attempt_at"] and body["last_success_at"]
    assert body["next_check_at"] and body["next_check_is_estimate"] is True
    assert body["missed_runs"] == 0 and body["retry_state"] == "scheduled"
    assert body["last_alert_delay_seconds"] is None and body["failure"] is None

    as_user(INV2)
    denied = client.get(f"/api/v1/monitoring/health/{wid}")
    assert denied.status_code == 404
    assert "last_success_at" not in denied.json()


def test_per_watch_health_reports_measured_alert_delay(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")
    assert client.put(f"/api/v1/monitoring/rules/{wid}", json={
        "alert_activity": True, "alert_new_counterparty": False,
        "alert_high_risk": False, "alert_sanctions": False,
    }).status_code == 200
    assert client.post("/api/v1/monitoring/run").json()["results"][0]["status"] == "baseline"
    stamp = (datetime.now(timezone.utc) - timedelta(seconds=42)).isoformat()
    FakeChain.stamps["delay-tx"] = stamp
    FakeChain.rows.append(("delay-tx", "tb1-peer", W, "1"))

    result = client.post("/api/v1/monitoring/run").json()
    assert result["alerts"] == 1
    body = client.get(f"/api/v1/monitoring/health/{wid}").json()
    assert 40 <= body["last_alert_delay_seconds"] <= 50
    alert = next(a for a in alerts(client) if a["tx_hash"] == "delay-tx")
    assert alert["details"]["alert_delay_basis"] == "observed transfer timestamp to AMLPro alert insertion"


def test_per_watch_health_sanitizes_failure_details(monkeypatch):
    from app.chains.base import ChainError

    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")

    class Broken(FakeChain):
        async def history(self, *args, **kwargs):
            raise ChainError("provider timed out token=fixture-secret endpoint=https://example.invalid/?key=fixture-secret")

    monkeypatch.setattr(monitoring, "get_adapter", lambda network: Broken())
    assert client.post("/api/v1/monitoring/run").json()["results"][0]["status"] == "error"

    body = client.get(f"/api/v1/monitoring/health/{wid}").json()
    assert body["retry_state"] == "retry_on_next_poll"
    assert body["outage_impact"]["status"] == "check_failed"
    assert body["outage_impact"]["seconds_since_success"] is None
    assert body["failure"]["code"] == "provider_timeout"
    assert "fixture-secret" not in str(body)
    assert "example.invalid" not in str(body)
    assert body["last_success_at"] is None



def test_watch_health_uses_per_watch_due_time_after_a_stale_global_cycle(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")
    assert client.post("/api/v1/monitoring/run").json()["results"][0]["status"] == "baseline"
    with connect() as db:
        row = db.execute("SELECT last_attempt_at FROM monitor_rules WHERE watch_id=?", (wid,)).fetchone()
        last_attempt = row["last_attempt_at"]
        stale = (datetime.fromisoformat(last_attempt) - timedelta(minutes=5)).isoformat()
    monkeypatch.setitem(monitoring.STATE, "next_run_at", stale)
    monkeypatch.setitem(monitoring.STATE, "run_in_progress", False)
    body = client.get(f"/api/v1/monitoring/health/{wid}").json()
    expected = (datetime.fromisoformat(last_attempt) + timedelta(minutes=15)).isoformat()
    assert body["next_check_at"] == expected
    assert body["next_check_at"] > stale


def test_watch_health_reports_overdue_poll_intervals_and_manual_retry(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    assert client.post("/api/v1/monitoring/run").json()["results"][0]["status"] == "baseline"
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")
    overdue = (datetime.now(timezone.utc) - timedelta(minutes=46)).isoformat()
    with connect() as db:
        db.execute("UPDATE monitor_rules SET last_attempt_at=?, last_error='TEST FIXTURE outage' WHERE watch_id=?",
                   (overdue, wid))
    monkeypatch.setitem(monitoring.STATE, "next_run_at", None)
    monkeypatch.setitem(monitoring.STATE, "run_in_progress", False)
    body = client.get(f"/api/v1/monitoring/health/{wid}").json()
    assert body["missed_runs"] == 3
    assert body["retry_state"] == "retry_overdue"
    assert datetime.fromisoformat(body["next_check_at"]) >= datetime.now(timezone.utc) - timedelta(seconds=1)
    assert body["check_state"] == "overdue"

    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "0")
    manual = client.get(f"/api/v1/monitoring/health/{wid}").json()
    assert manual["next_check_at"] is None and manual["missed_runs"] == 0
    assert manual["retry_state"] == "manual_retry_only"
    assert manual["check_state"] == "manual_only"



def test_watch_health_does_not_count_a_queued_current_cycle_as_missed(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    assert client.post("/api/v1/monitoring/run").json()["results"][0]["status"] == "baseline"
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")
    overdue_attempt = (datetime.now(timezone.utc) - timedelta(minutes=16)).isoformat()
    started = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    with connect() as db:
        db.execute("UPDATE monitor_rules SET last_attempt_at=? WHERE watch_id=?", (overdue_attempt, wid))
    monkeypatch.setitem(monitoring.STATE, "run_in_progress", True)
    monkeypatch.setitem(monitoring.STATE, "run_started_at", started)
    monkeypatch.setitem(monitoring.STATE, "next_run_at", None)

    body = client.get(f"/api/v1/monitoring/health/{wid}").json()
    assert body["check_state"] == "pending_current_cycle"
    assert body["next_check_at"] is None
    assert body["missed_runs"] == 0
    assert body["retry_state"] == "check_in_progress"



def test_network_scoped_monitoring_run_does_not_change_global_cycle_state(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    watch(client)
    monkeypatch.setitem(monitoring.STATE, "next_run_at", "2026-12-13T00:15:00+00:00")
    monkeypatch.setitem(monitoring.STATE, "run_in_progress", False)
    monkeypatch.setitem(monitoring.STATE, "run_started_at", None)

    result = asyncio.run(monitoring.run_monitoring(network_id="ethereum"))
    assert result["checked"] == 0
    assert monitoring.STATE["next_run_at"] == "2026-12-13T00:15:00+00:00"
    assert monitoring.STATE["run_in_progress"] is False
    assert monitoring.STATE["run_started_at"] is None


def test_health_impact_rejects_cross_tenant_and_handles_missing_baseline(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    url = f"/api/v1/monitoring/health/{wid}"
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "0")
    assert client.get(url).json()["outage_impact"] == {
        "status": "unknown", "seconds_since_success": None, "unresolved_gap_alerts": 0}
    as_user({**INV, "tenant_id": "other"})
    assert client.get(url).status_code == 404


def test_overdue_health_counts_elapsed_seconds_without_inventing_downtime(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.post("/api/v1/monitoring/run")
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")
    monkeypatch.setitem(monitoring.STATE, "run_in_progress", False)
    past = (datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat()
    with connect() as db:
        db.execute("UPDATE monitor_rules SET last_attempt_at=?, last_success_at=? WHERE watch_id=?", (past, past, wid))
    body = client.get(f"/api/v1/monitoring/health/{wid}").json()
    assert body["missed_runs"] == 2
    assert body["outage_impact"]["status"] == "overdue"
    assert body["outage_impact"]["seconds_since_success"] >= 1860


def test_impact_summary_is_bounded_private_and_matches_watch_health(monkeypatch):
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    monkeypatch.setenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")
    with connect() as db:
        monitoring.ensure_schema(db)
        rules = monitoring._rules(db, wid)
        rules.update(last_error="provider fixture-private", last_attempt_at=now_iso())
        monitoring._save_rules(db, rules)
        db.executemany("""INSERT INTO watchlist (id,tenant_id,owner_user_id,network,address,kind,created_at)
                          VALUES (?, ?, ?, 'bitcoin', ?, 'watch', '2020-01-01')""",
                       [(f"watch-{i}", "default", INV["id"], f"address-{i}") for i in range(100)])
    url = "/api/v1/monitoring/status"
    summary = client.get(url).json()["outage_summary"]
    assert summary["truncated"] and summary["assessed"] == 100
    assert summary["counts"] == {"check_failed": 1, "unknown": 99}
    assert summary["attention"][0]["watch_id"] == wid
    assert summary["attention"][0]["status"] == client.get(f"/api/v1/monitoring/health/{wid}").json()["outage_impact"]["status"]
    assert "fixture-private" not in str(summary)
    with connect() as db:
        db.execute("UPDATE monitor_rules SET enabled=0 WHERE watch_id=?", (wid,))
    paused = client.get(url).json()["outage_summary"]
    assert paused["counts"]["disabled"] == 1 and not paused["attention"]
    for other in (INV2, {**INV, "tenant_id": "another"}):
        as_user(other)
        assert client.get(url).json()["outage_summary"] == {
            "assessed": 0, "counts": {}, "attention": [], "truncated": False}


def test_outage_pages_keep_tied_timestamps_stable_and_scope_cursors():
    as_user(INV)
    client = TestClient(app)
    url = "/api/v1/monitoring/status"
    with connect() as db:
        monitoring.ensure_schema(db)
        db.executemany("""INSERT INTO watchlist (id,tenant_id,owner_user_id,network,address,kind,created_at)
                          VALUES (?, ?, ?, 'bitcoin', ?, 'watch', '2020-01-01')""",
                       [(f"watch-{i:03}", "default", INV["id"], f"address-{i}") for i in range(101)])
        rules = monitoring._rules(db, "watch-100")
        rules.update(last_error="timeout", last_attempt_at=now_iso())
        monitoring._save_rules(db, rules)
    first = client.get(url).json()["outage_summary"]
    assert first["next_watch"] == "watch-099" and not first["attention"]
    watch(client)  # A newer watch must not shift the next page.
    params = {"after_watch": first["next_watch"]}
    last = client.get(url, params=params).json()["outage_summary"]
    assert last["assessed"] == 1 and not last["truncated"] and "next_watch" not in last
    assert last["attention"][0]["watch_id"] == "watch-100"
    assert client.get(url, params={"after_watch": ""}).status_code == 422
    missing = client.get(url, params={"after_watch": "missing"})
    assert missing.status_code == 404
    for other in (INV2, {**INV, "tenant_id": "other"}):
        as_user(other)
        denied = client.get(url, params=params)
        assert denied.status_code == 404 and denied.json() == missing.json()
