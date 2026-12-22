"""90-second unconfirmed-transfer checks. Chain data is TEST FIXTURE data."""
import asyncio
import uuid

import pytest

from app.chains.base import SourceUnavailable
from app.db import connect
from app.intel import monitoring as m


class Chain:
    mined, queued, calls, fail = 5, 5, [], False

    def source_name(self):
        return "FIXTURE"

    async def rpc(self, method, params, cache=True):
        assert method == "eth_getTransactionCount" and cache is False
        if Chain.fail:
            raise SourceUnavailable("down")
        return hex(Chain.mined if params[1] == "latest" else Chain.queued)

    async def pending(self, address, limit=50):
        Chain.calls.append(address)
        if address == "broken":
            raise SourceUnavailable("down")
        return {"observed_at": "now", "source": "FIXTURE", "transaction_count": 1, "transactions": [
            {"txid": "ab" * 32, "fee": "1", "inputs": [], "transfers": [{"direction": "in", "from_address": "x", "amount": "1", "asset": "BTC"}]}]}


def watch(network, address, pending=1, enabled=1, baseline=1):
    wid = str(uuid.uuid4())
    with connect() as db:
        m.ensure_schema(db)
        cols = {r[1] for r in db.execute("PRAGMA table_info(watchlist)")}
        row = {"id": wid, "tenant_id": "default", "owner_user_id": "inv-p", "network": network, "address": address, "kind": "watch",
               "note": "", "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"}
        row = {k: v for k, v in row.items() if k in cols}
        db.execute(f"INSERT INTO watchlist ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
        m._save_rules(db, {**m._rules(db, wid), "alert_pending": pending, "enabled": enabled, "baseline_done": baseline})
    return wid


def alerts(wid):
    with connect() as db:
        return [r[0] for r in db.execute("SELECT tx_hash FROM monitor_alerts WHERE watch_id=? AND alert_type='pending_transaction'", (wid,))]


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    with connect() as db:
        m.ensure_schema(db)
        for table in ("watchlist", "monitor_rules", "monitor_alerts"):
            db.execute(f"DELETE FROM {table}")
    m._PENDING_CHECKED.clear(); m._NONCE_GAPS.clear()
    Chain.mined, Chain.queued, Chain.calls, Chain.fail = 5, 5, [], False
    monkeypatch.setattr(m, "get_adapter", lambda _n: Chain())
    monkeypatch.setattr("app.intel.monitor_scheduler._paused_networks", lambda nets: set())


def test_only_opted_in_watches_run_and_repeats_do_not_alert_twice():
    on = watch("bitcoin", "addr-on")
    for kw in ({"pending": 0}, {"enabled": 0}, {"baseline": 0}):
        watch("bitcoin", f"off-{kw}", **kw)
    watch("tron", "unsupported")
    assert asyncio.run(m.run_pending_checks())["alerts"] == 1
    assert asyncio.run(m.run_pending_checks())["alerts"] == 0
    assert Chain.calls == ["addr-on", "addr-on"] and alerts(on) == ["pending:" + "ab" * 32]


def test_one_failure_does_not_stop_others_and_the_budget_rotates(monkeypatch):
    monkeypatch.setattr(m, "PENDING_MAX_WATCHES", 1)
    for a in ("broken", "fine"):
        watch("bitcoin", a)

    async def two():
        return await m.run_pending_checks(), await m.run_pending_checks()
    first, second = asyncio.run(two())
    assert sorted(Chain.calls) == ["broken", "fine"] and first["waiting"] == 1
    assert first["errors"] + second["errors"] == 1 and first["alerts"] + second["alerts"] == 1


def test_paused_provider_is_skipped(monkeypatch):
    watch("bitcoin", "a")
    monkeypatch.setattr("app.intel.monitor_scheduler._paused_networks", lambda nets: {"bitcoin"})
    assert asyncio.run(m.run_pending_checks()) | {} == {"eligible": 1, "checked": 0, "alerts": 0, "errors": 0, "waiting": 0, "paused": 1}


def test_ethereum_needs_two_agreeing_checks_and_alerts_once():
    wid = watch("ethereum", "0xabc")
    Chain.queued = 7
    assert [asyncio.run(m.run_pending_checks())["alerts"] for _ in range(3)] == [0, 1, 0]
    assert alerts(wid) == ["pending-nonce:5"]
    Chain.mined = Chain.queued = 7
    assert asyncio.run(m.run_pending_checks())["alerts"] == 0


def test_ethereum_changed_pending_count_needs_fresh_agreement():
    wid = watch("ethereum", "0xabc")
    for queued, expected in ((6, 0), (7, 0), (7, 1)):
        Chain.queued = queued
        assert asyncio.run(m.run_pending_checks())["alerts"] == expected
    assert alerts(wid) == ["pending-nonce:5"]


@pytest.mark.parametrize("timeout", [False, True])
def test_incomplete_pending_read_breaks_agreement(monkeypatch, timeout):
    wid = watch("ethereum", "0xabc")
    Chain.queued = 6
    assert asyncio.run(m.run_pending_checks())["alerts"] == 0

    async def incomplete(self, method, params, cache=True):
        if params[1] == "latest":
            return "0x5"
        if timeout:
            raise TimeoutError
        return None

    with monkeypatch.context() as patch:
        patch.setattr(Chain, "rpc", incomplete)
        assert asyncio.run(m.run_pending_checks())["errors"] == 1
    assert asyncio.run(m.run_pending_checks())["alerts"] == 0
    assert alerts(wid) == []
    assert asyncio.run(m.run_pending_checks())["alerts"] == 1


def test_ethereum_node_lag_or_failure_never_alerts():
    wid = watch("ethereum", "0xabc")
    for mined, queued, fail in ((5, 6, False), (6, 6, False), (6, 7, False), (6, 7, True), (6, 7, False)):
        Chain.mined, Chain.queued, Chain.fail = mined, queued, fail
        asyncio.run(m.run_pending_checks())
    assert alerts(wid) == []


@pytest.mark.parametrize("raw,expected", [("", 90), ("bad", 90), ("0", 0), ("-1", 0), ("5", 60), ("120", 120)])
def test_interval_bounds(raw, expected, monkeypatch):
    monkeypatch.setenv("AMLPRO_PENDING_INTERVAL_SECONDS", raw)
    assert m.pending_interval_seconds() == expected
