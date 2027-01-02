"""S6.14 behavioural and multi-event detection. TEST FIXTURE transfers; no provider calls."""
from datetime import datetime, timedelta, timezone

import pytest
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
    # Collection can precede watch creation by more than the 30-minute indexing grace.
    FakeChain.stamps["wake1"] = datetime.now(timezone.utc).isoformat()
    client.post("/api/v1/monitoring/run")
    dormant = [a for a in alerts(client) if a["alert_type"] == "dormant_reactivated"]
    assert dormant[0]["details"]["minimum_idle_days"] == behaviour.dormant_days()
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
    assert s[0]["details"]["transfer_count"] == 3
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
    # Use one instant after watch creation, including when the suite crosses UTC midnight.
    burst = datetime.now(timezone.utc)
    with connect() as db:
        behaviour.ensure_schema(db)
        for d in range(1, 9):                     # eight earlier active days with 2 transfers each
            db.execute("INSERT INTO monitor_daily_activity VALUES (?,?,?)",
                       (wid, (burst - timedelta(days=d)).date().isoformat(), 2))
    FakeChain.rows += [(f"v{i}", f"tb1-v{i}", W, "1") for i in range(21)]
    for i in range(21):
        FakeChain.stamps[f"v{i}"] = burst.isoformat()
    client.post("/api/v1/monitoring/run")
    v = [a for a in alerts(client) if a["alert_type"] == "velocity_spike"]
    assert v[0]["details"]["baseline_days"] == 8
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


def test_undated_events_cannot_fabricate_a_dormancy_gap_or_daily_spike():
    _, wid = _watch()
    with connect() as db:
        from app.intel import monitoring
        monitoring.ensure_schema(db)
        events = [({"tx_hash": str(i), "timestamp": stamp}, {})
                  for i, stamp in enumerate([None, "invalid", "2026-03-02T00:00:00"])]
        assert behaviour.analyse(db, {"id": wid, "network": "bitcoin", "owner_user_id": INV["id"], "tenant_id": "default"}, events, (NOW - timedelta(days=200)).isoformat(), None) == 0
        assert db.execute("SELECT COUNT(*) FROM monitor_daily_activity WHERE watch_id=?", (wid,)).fetchone()[0] == 0


def test_velocity_groups_offset_timestamps_by_utc_day():
    _, wid = _watch()
    with connect() as db:
        from app.intel import monitoring
        monitoring.ensure_schema(db)
        events = [({"timestamp": stamp}, {}) for stamp in
                  ("2026-03-02T01:00:00+05:30", "2026-03-01T21:00:00Z")]
        behaviour.analyse(db, {"id": wid, "network": "bitcoin", "owner_user_id": INV["id"], "tenant_id": "default"}, events, None, None)
        rows = db.execute("SELECT day, transfers FROM monitor_daily_activity WHERE watch_id=?", (wid,)).fetchall()
        assert [tuple(row) for row in rows] == [("2026-03-01", 2)]


def test_structuring_keeps_units_and_contracts_separate(monkeypatch):
    from decimal import Decimal
    from app.intel import monitoring

    _, wid = _watch()
    captured = {}

    def record(db, watch, alert_type, title, details, key):
        captured[key] = details
        return True

    monkeypatch.setattr(monitoring, "_raise_alert", record)

    def event(contract, amount="8", kind="token", direction="in", asset="TEST", tx="same-tx"):
        return ({"direction": direction, "kind": kind, "asset": asset, "contract": contract,
                 "tx_hash": tx, "amount": amount}, {})

    with connect() as db:
        monitoring.ensure_schema(db)
        mixed = [event("A"), event("a"), event(None, kind="native"), event("A", "10"),
                 event("A", "7.99"), event("A", direction="out"), event("A", "NaN"),
                 event("A", asset="OTHER")] + [event(None), event("A", kind="nft")] * 3
        assert behaviour.analyse(db, {"id": wid, "network": "bitcoin", "owner_user_id": INV["id"], "tenant_id": "default"}, mixed, None, Decimal("10")) == 0
        groups = [event("A", tx=str(i)) for i in range(3)] + [event("a", "9.99", tx=str(i)) for i in range(21)]
        assert behaviour.analyse(db, {"id": wid, "network": "bitcoin", "owner_user_id": INV["id"], "tenant_id": "default"}, groups, None, Decimal("10")) == 2
    assert len(captured) == 2
    assert {(d["contract"], d["transfer_count"], len(d["transfers"])) for d in captured.values()} == {
        ("A", 3, 3), ("a", 21, 20)}


def test_nonfinite_thresholds_are_rejected():
    client, wid = _watch()
    for value in ("NaN", "Infinity", "-Infinity"):
        assert client.put(f"/api/v1/monitoring/rules/{wid}", json={"large_threshold": value}).status_code == 422


def test_monitor_preserves_same_symbol_transfers_from_different_contracts(monkeypatch):
    from app.intel import monitoring
    from app.chains.base import transfer, now_iso

    client, _ = _watch({"large_threshold": "10"})
    client.post("/api/v1/monitoring/run")
    items = [transfer("bitcoin", f"fixture-{i}", from_address="peer", to_address=W, address=W,
                      asset="TEST", kind="token", contract=contract, amount="9", timestamp=now_iso())
             for i in range(3) for contract in ("Token-A", "Token-B")]

    async def history(self, address, limit=50, cursor=None):
        return {"items": items}

    monkeypatch.setattr(FakeChain, "history", history)
    for _ in range(2):
        assert client.post("/api/v1/monitoring/run").status_code == 200
    matches = [a["details"] for a in alerts(client) if a["alert_type"] == "possible_structuring"]
    assert sorted((m["contract"], m["transfer_count"]) for m in matches) == [("Token-A", 3), ("Token-B", 3)]
    native = {**items[0], "kind": "native", "contract": None}
    assert not monitoring._already_seen(items[0], {monitoring._tx_key(native)})
    legacy = {"fixture-0|peer|tb1-watched|TEST"}
    assert monitoring._already_seen(items[0], legacy) and monitoring._already_seen(items[1], legacy)


def _feed(client, rows, base=NOW - timedelta(hours=5)):
    """rows: (tx, from, to, amount, minutes after base[, asset])"""
    for tx, a, b, amount, minutes, *asset in rows:
        FakeChain.rows.append((tx, a, b, amount))
        FakeChain.stamps[tx] = (base + timedelta(minutes=minutes)).isoformat()
        if asset:
            FakeChain.extras[tx] = {"asset": asset[0]}
    client.post("/api/v1/monitoring/run")


def _flow(client, kind):
    return [a for a in alerts(client) if a["alert_type"] == kind]


def _started():
    client, wid = _watch()
    with connect() as db:  # the fixture transfers happen after the watch was added
        db.execute("UPDATE watchlist SET created_at=? WHERE id=?", ((NOW - timedelta(days=1)).isoformat(), wid))
    client.post("/api/v1/monitoring/run")
    return client, wid


def test_incoming_funds_that_leave_quickly_are_flagged_once_across_checks():
    client, _ = _started()
    _feed(client, [("in1", "tb1-src", W, "10", 0)])
    assert _flow(client, "rapid_pass_through") == []
    _feed(client, [("o1", W, "tb1-a", "6", 20), ("o2", W, "tb1-b", "3.5", 40)])
    found = _flow(client, "rapid_pass_through")
    assert len(found) == 1 and found[0]["tx_hash"] == "in1"
    d = found[0]["details"]
    assert (d["matched_amount"], d["share_pct"], d["minutes"], d["transfers"]) == ("9.5", 95.0, 40.0, ["o1", "o2"])
    _feed(client, [("later", W, "tb1-c", "0.1", 50)])
    assert len(_flow(client, "rapid_pass_through")) == 1


def test_slow_partial_oversized_or_other_asset_outflow_is_not_pass_through():
    client, _ = _started()
    _feed(client, [("slow", "tb1-a", W, "10", 0), ("slow-out", W, "tb1-b", "10", 61),
                   ("part", "tb1-a", W, "50", 130), ("part-out", W, "tb1-b", "40", 140),
                   ("asset", "tb1-a", W, "7", 210, "USDT-A"), ("asset-out", W, "tb1-b", "7", 220, "USDT-B")])
    assert _flow(client, "rapid_pass_through") == []
    _feed(client, [("small", "tb1-a", W, "1", 280), ("huge-out", W, "tb1-b", "90", 285)])
    assert _flow(client, "rapid_pass_through") == []


def test_pass_through_counts_all_outflows_at_the_same_timestamp():
    client, _ = _started()
    _feed(client, [("in1", "tb1-src", W, "10", 0),
                   ("a1", W, "tb1-a", "9", 60), ("b1", W, "tb1-b", "3", 60),
                   ("in2", "tb1-src", W, "10", 120),
                   ("a2", W, "tb1-a", "9", 180), ("b2", W, "tb1-b", "2", 180)])
    found = _flow(client, "rapid_pass_through")
    assert [a["tx_hash"] for a in found] == ["in2"]
    details = found[0]["details"]
    assert details["share_pct"] == 110 and details["minutes"] == 60
    assert details["transfers"] == ["a2", "b2"]


def test_busy_wallets_do_not_raise_pass_through():
    client, _ = _started()
    _feed(client, [("in1", "tb1-src", W, "10", 0)] + [(f"o{i}", W, f"tb1-{i}", "9.5", 1 + i) for i in range(25)])
    assert "in1" not in [a["tx_hash"] for a in _flow(client, "rapid_pass_through")]


def test_funds_returning_from_the_same_address_are_circular_but_not_from_another():
    client, _ = _started()
    _feed(client, [("go", W, "tb1-peer", "20", 0), ("other", "tb1-else", W, "20", 90)])
    assert _flow(client, "circular_flow") == []
    _feed(client, [("back", "tb1-peer", W, "19", 180)])
    found = _flow(client, "circular_flow")
    assert len(found) == 1 and found[0]["tx_hash"] == "back" and found[0]["details"]["first_tx"] == "go"


def test_split_circular_return_across_checks_only_counts_same_peer_and_asset():
    client, _ = _started()
    _feed(client, [("go", W, "tb1-peer", "20", 0), ("part", "tb1-peer", W, "8", 10),
                   ("other", "tb1-else", W, "10", 20), ("token", "tb1-peer", W, "10", 30, "OTHER")])
    assert not _flow(client, "circular_flow")
    _feed(client, [("rest", "tb1-peer", W, "10", 90)])
    _feed(client, [("extra", "tb1-peer", W, "20", 100)])
    alert, = _flow(client, "circular_flow")
    assert alert["tx_hash"] == "rest"
    d = alert["details"]
    assert (d["first_tx"], d["transfers"], d["share_pct"], d["minutes"]) == ("go", ["part", "rest"], 90, 90)


def test_oversized_split_does_not_hide_a_later_direct_return():
    client, _ = _started()
    _feed(client, [("go", W, "tb1-peer", "20", 0), ("a", "tb1-peer", W, "12", 10),
                   ("b", "tb1-peer", W, "11", 20)])
    assert not _flow(client, "circular_flow")
    _feed(client, [("direct", "tb1-peer", W, "22", 30)])
    alert, = _flow(client, "circular_flow")
    assert alert["details"]["transfers"] == ["direct"]


def test_exchange_round_trip_is_ordinary(monkeypatch):
    client, _ = _started()
    monkeypatch.setattr("app.intel.labels.labels_for", lambda _db, _n, addrs, *_a, **_k: {a: [{"category": "exchange"}] for a in addrs})
    _feed(client, [("go", W, "tb1-peer", "20", 0), ("back", "tb1-peer", W, "20", 120)])
    assert _flow(client, "circular_flow") == []


def test_flow_history_is_pruned_and_follows_the_watch():
    client, wid = _started()
    _feed(client, [("in1", "tb1-src", W, "10", 0)])
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM monitor_recent_flow WHERE watch_id=?", (wid,)).fetchone()[0] == 1
        db.execute("UPDATE monitor_recent_flow SET happened_at=?", ((NOW - timedelta(days=32)).isoformat(),))
        db.execute("INSERT INTO monitor_recent_flow VALUES ('gone','k','in','a','1','x','t',?)", (NOW.isoformat(),))
    _feed(client, [("in2", "tb1-src", W, "3", 5)])
    with connect() as db:
        assert [r[0] for r in db.execute("SELECT tx_hash FROM monitor_recent_flow")] == ["in2"]


def _label(address, category, classification="PUBLICLY REPORTED", label="Test Service"):
    from app.intel.labels import add_label
    with connect() as db:
        add_label(db, network="bitcoin", address=address, label=label, category=category, classification=classification,
                  source="TEST FIXTURE", source_url="https://example.test")


def test_funds_sent_to_a_labelled_exchange_or_bridge_raise_one_alert_each():
    client, _ = _watch()
    client.post("/api/v1/monitoring/run")
    _label("tb1-exchange", "exchange")
    _label("tb1-bridge", "bridge", "OFFICIALLY CONFIRMED", "Test Bridge")
    _label("tb1-note", "exchange", "USER-ADDED NOTE")
    FakeChain.rows += [("d1", W, "tb1-exchange", "2"), ("d2", W, "tb1-bridge", "3"), ("d3", "tb1-exchange", W, "1"), ("d4", W, "tb1-note", "1")]
    client.post("/api/v1/monitoring/run")
    client.post("/api/v1/monitoring/run")
    found = {(a["alert_type"], a["tx_hash"], a["severity"], a["details"]["service"]) for a in alerts(client) if a["alert_type"].endswith("_deposit")}
    assert found == {("exchange_deposit", "d1", "medium", "Test Service"), ("bridge_deposit", "d2", "medium", "Test Bridge")}


def test_destination_alerts_can_be_switched_off_and_skip_a_service_watching_itself():
    client, _ = _watch({"alert_destinations": False})
    client.post("/api/v1/monitoring/run")
    _label("tb1-exchange", "exchange")
    FakeChain.rows.append(("off1", W, "tb1-exchange", "2"))
    client.post("/api/v1/monitoring/run")
    assert "exchange_deposit" not in _types(client)
    client.put(f"/api/v1/monitoring/rules/{_}", json={"alert_destinations": True})
    _label(W, "exchange", label="Watched exchange hot wallet")
    FakeChain.rows.append(("own1", W, "tb1-exchange", "2"))
    client.post("/api/v1/monitoring/run")
    assert "exchange_deposit" not in _types(client)


# ---------------------------------------------------------------- S6.14.12 loops through two other addresses
LOOP = [("go", W, "tb1-a", "20", 0), ("mid", "tb1-a", "tb1-b", "19.5", 60), ("back", "tb1-b", W, "19", 120)]


def _loops(client):
    return [a for a in _flow(client, "circular_flow") if a["details"].get("through")]


def test_a_loop_through_two_addresses_is_found_across_checks_and_named_step_by_step():
    client, _ = _started()
    _feed(client, LOOP[:2])
    assert _flow(client, "circular_flow") == []
    _feed(client, LOOP[2:])
    alert, = _loops(client)
    d = alert["details"]
    assert alert["tx_hash"] == "back" and (d["through"], d["first_tx"], d["middle_tx"], d["middle_amount"], d["matched_amount"], d["share_pct"], d["minutes"]) == (["tb1-a", "tb1-b"], "go", "mid", "19.5", "19", 95.0, 120.0)
    assert "does not show that the same money came back" in d["note"] and "not evidence" in d["note"]
    client.post("/api/v1/monitoring/run")
    assert len(_loops(client)) == 1


@pytest.mark.parametrize("middle", [("mid", "tb1-a", "tb1-b", "19", 130), ("mid", "tb1-a", "tb1-b", "19", -5), ("mid", "tb1-a", "tb1-b", "10", 60), ("mid", "tb1-a", "tb1-b", "19", 60, "OTHER"), ("mid", "tb1-z", "tb1-b", "19", 60)])
def test_a_loop_needs_the_middle_transfer_in_order_asset_and_amount(middle):
    client, _ = _started()
    _feed(client, [LOOP[0], middle, LOOP[2]])
    assert _loops(client) == []


def test_services_and_busy_addresses_do_not_make_a_loop():
    client, _ = _started()
    _label("tb1-a", "exchange")
    _feed(client, LOOP)
    assert _loops(client) == []
    _feed(client, [("go2", W, "tb1-c", "50", 150), ("mid2", "tb1-c", "tb1-d", "50", 160), ("back2", "tb1-d", W, "50", 200)] + [(f"n{i}", f"tb1-n{i}", "tb1-d", "50", 161 + i) for i in range(25)])
    assert _loops(client) == []


def test_loops_read_a_bounded_number_of_pages_and_say_what_was_not_checked(monkeypatch):
    from app.chains.base import SourceUnavailable
    from app.intel import monitoring
    client, wid = _started()
    asked, real = [], FakeChain.history

    async def history(self, address, limit=50, cursor=None):
        asked.append(address)
        if address == "tb1-b0":
            raise SourceUnavailable("TEST FIXTURE down")
        return await real(self, address, limit, cursor)
    monkeypatch.setattr(FakeChain, "history", history)
    rows = [r for i in range(5) for r in ((f"go{i}", W, f"tb1-a{i}", str(10 ** i), i), (f"mid{i}", f"tb1-a{i}", f"tb1-b{i}", str(10 ** i), 20 + i), (f"back{i}", f"tb1-b{i}", W, str(10 ** i), 40 + i))]
    for tx, a, b, amount, minutes in rows:
        FakeChain.rows.append((tx, a, b, amount))
        FakeChain.stamps[tx] = (NOW - timedelta(hours=5) + timedelta(minutes=minutes)).isoformat()
    import asyncio
    result = asyncio.run(monitoring.check_watch(wid))
    assert result["loops"] == {"pairs": 5, "raised": 2, "unknown": 3} and asked == [W, "tb1-b0", "tb1-b1", "tb1-b2"]
    asked.clear()
    _feed(client, [("plain", "tb1-q", W, "3", 100)])
    assert asked == [W], "nothing is read when the wallet's own transfers do not fit"


def test_a_page_that_does_not_reach_back_leaves_the_loop_unknown():
    pair = [({"at": NOW - timedelta(hours=3), "amount": 1, "asset_key": '["native", "BTC", null]', "counterparty": "tb1-a", "key": "o", "tx_hash": "o"},
             {"at": NOW, "amount": 1, "asset_key": '["native", "BTC", null]', "counterparty": "tb1-b", "key": "i", "tx_hash": "i"})]
    seen = lambda hours: {"tb1-b": [{"direction": "in", "from_address": "tb1-q", "timestamp": (NOW - timedelta(hours=hours)).isoformat(), "kind": "native", "asset": "BTC", "amount": "5", "tx_hash": "x"}]}
    assert [behaviour.loop_alerts(None, {"network": "bitcoin"}, pair, h)["unknown"] for h in (seen(1), seen(9), {"tb1-b": []}, {})] == [1, 0, 1, 1]
