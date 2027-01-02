"""Blocks that the network replaced (final roadmap, stage 1, W05). TEST FIXTURE chains; nothing is asked from a real node."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.chains.base import CACHE, NotFound, SourceUnavailable
from app.chains.evm import EVMChain
from app.chains.utxo import Bitcoin
from app.db import connect
from app.intel import chain_check, governance, historical_balance, history_sync, monitoring, wallet_snapshot
from app.main import app

TX, OLD, NEW = "0x" + "1" * 64, "0x" + "a" * 64, "0x" + "b" * 64
WALLET = "0x" + "5" * 40


def evm(block=None, receipt=None, tx=None):
    chain = EVMChain("ethereum")

    async def rpc(method, params, cache=True):
        found = {"eth_getBlockByNumber": block, "eth_getTransactionReceipt": receipt, "eth_getTransactionByHash": tx}[method]
        if isinstance(found, Exception):
            raise found
        return found
    chain.rpc = rpc
    return chain


def ask(chain, height=10, block_hash=None, tx=TX):
    return asyncio.run(chain_check.placed(chain, tx, height, block_hash))


def test_an_evm_transaction_is_followed_to_where_it_is_now():
    holds, other = {"hash": OLD, "transactions": [TX]}, {"hash": NEW, "transactions": []}
    assert ask(evm(holds))["state"] == "SAME" and ask(evm(holds), block_hash=OLD)["state"] == "SAME"
    again = ask(evm({**holds, "hash": NEW}), block_hash=OLD)
    assert again["state"] == "MOVED" and again["block"] == 10 and "replaced" in again["detail"]
    assert (moved := ask(evm(other, {"blockNumber": "0xc"})))["state"] == "MOVED" and moved["block"] == 12
    assert ask(evm(other, None, {"hash": TX}))["state"] == "WAITING"
    assert ask(evm(other))["state"] == "GONE"


def test_what_cannot_be_answered_is_unknown_and_never_gone():
    for chain in (evm(None), evm(SourceUnavailable("down")), evm({"transactions": []}, {"blockNumber": "0xa"}), evm({"hash": OLD})):
        assert ask(chain)["state"] == "UNKNOWN"
    assert ask(evm(), height=None)["state"] == "UNKNOWN", "a node that dropped old records proves nothing"
    assert ask(evm(receipt={"blockNumber": "0x7"}), height=None) == {"state": "FOUND", "block": 7, "detail": "It is in this block."}


def test_bitcoin_and_other_networks():
    chain, answers = Bitcoin(), {}

    async def request(method, url, **more):
        return answers["now"]
    chain.request = request
    for now, height, expected in (({"confirmed": True, "block_height": 10, "block_hash": OLD}, 10, "SAME"), ({"confirmed": True, "block_height": 11, "block_hash": OLD}, 10, "MOVED"),
                                  ({"confirmed": False}, 10, "WAITING"), (None, 10, "GONE"), (None, None, "UNKNOWN"), ({"confirmed": True, "block_height": 11}, None, "FOUND")):
        answers["now"] = now
        assert ask(chain, height, tx="1" * 64)["state"] == expected

    class Other:
        family = "Account"

        async def transaction(self, tx):
            if not answers["tx"]:
                raise NotFound("none")
            return answers["tx"]
    answers["tx"] = {"tx_hash": "1" * 64, "block": 10}
    assert ask(Other(), 10, tx="1" * 64)["state"] == "SAME" and ask(Other(), 9, tx="1" * 64)["state"] == "MOVED"
    answers["tx"] = None
    assert ask(Other(), 10, tx="1" * 64)["state"] == "UNKNOWN"


def test_a_replaced_block_empties_the_kept_answers():
    """S2.12: what was read in the last minute may rest on the replaced block."""
    CACHE.items.clear()
    CACHE.put("k", {"old": True})
    ask(evm({"hash": OLD, "transactions": [TX]}))
    assert CACHE.get("k") == {"old": True}
    ask(evm({"hash": NEW, "transactions": []}))
    assert CACHE.get("k") is None


def test_the_route_checks_a_list_and_counts(monkeypatch):
    monkeypatch.setattr(chain_check, "get_adapter", lambda n: evm({"hash": NEW, "transactions": []}))
    body = {"items": [{"network": "ethereum", "tx_hash": TX, "block": 10}, {"network": "ethereum", "tx_hash": "not-a-transaction"}]}
    found = TestClient(app).post("/api/v1/intel/chain-check", json=body).json()
    assert (found["changed"], found["unknown"]) == (1, 1) and [r["state"] for r in found["results"]] == ["GONE", "UNKNOWN"]
    assert TestClient(app).post("/api/v1/intel/chain-check", json={"items": body["items"] * 40}).status_code == 422


# ---------------------------------------------------------------- alerts (M01-05)
def alert(watch, tx, block, age, **details):
    at = (datetime.now(timezone.utc) - age).isoformat()
    with connect() as db:
        monitoring.ensure_schema(db)
        db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,details_json,tx_hash,created_at,updated_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", (f"{watch}-{tx[-4:]}-{block}", "t", "u", watch, "ethereum", WALLET, "activity", "low", "TEST FIXTURE", json.dumps({"block": block, **details}), tx, at, at))


def check_of(watch):
    with connect() as db:
        return [json.loads(r[0]).get("chain_check") for r in db.execute("SELECT details_json FROM monitor_alerts WHERE watch_id=? ORDER BY id", (watch,))]


def test_an_alert_says_when_its_transaction_left_the_chain(monkeypatch):
    watch = {"id": "cc-watch-1", "tenant_id": "t", "network": "ethereum"}
    young, due = timedelta(minutes=5), timedelta(hours=2)
    alert(watch["id"], TX, 10, due)
    alert(watch["id"], "0x" + "2" * 64, 10, young)
    alert(watch["id"], "0x" + "3" * 64, 10, timedelta(days=5))
    monkeypatch.setattr(chain_check, "get_adapter", lambda n: evm(SourceUnavailable("down")))
    assert asyncio.run(chain_check.recheck_alerts(watch))["checked"] == 0 and check_of(watch["id"]) == [None] * 3, "no answer is asked again later"
    monkeypatch.setattr(chain_check, "get_adapter", lambda n: evm({"hash": NEW, "transactions": []}))
    assert asyncio.run(chain_check.recheck_alerts(watch)) == {"checked": 1, "changed": 1}
    found = check_of(watch["id"])
    assert found[0]["state"] == "GONE" and found[1:] == [None, None]
    assert asyncio.run(chain_check.recheck_alerts(watch))["checked"] == 0, "an answered alert is not asked again"
    with connect() as db:
        row = db.execute("SELECT details_json FROM audit_log WHERE action='monitoring.alert_transaction_changed' ORDER BY rowid DESC LIMIT 1").fetchone()
    assert "GONE" in row[0]


# ---------------------------------------------------------------- stored history (S02-08)
def test_young_rows_are_read_again_and_one_that_vanished_is_named(monkeypatch):
    now = datetime.now(timezone.utc)
    rows = [("old", now - timedelta(days=2)), ("gone", now - timedelta(minutes=10)), ("stays", now - timedelta(minutes=20))]

    class Chain:
        def __init__(self, rows):
            self.rows = sorted(rows, key=lambda r: r[1], reverse=True)

        def validate(self, a):
            return a

        async def history(self, a, limit=50, cursor=None):
            return {"items": [{"tx_hash": h, "amount": "1", "direction": "in", "timestamp": t.isoformat()} for h, t in self.rows], "next_cursor": None}
    monkeypatch.setattr(history_sync, "get_adapter", lambda n: Chain(rows))
    asyncio.run(history_sync.sync("bitcoin", "cc-sync", now=now))
    monkeypatch.setattr(history_sync, "get_adapter", lambda n: Chain([r for r in rows if r[0] != "gone"] + [("new", now)]))
    second = asyncio.run(history_sync.sync("bitcoin", "cc-sync", now=now + timedelta(minutes=5)))
    assert [t["tx_hash"] for t in second["items"]] == ["new", "stays", "old"] and second["new_transfers"] == 1 and second["read_again"] == 2
    assert [t["tx_hash"] for t in second["no_longer_listed"]] == ["gone"] and second["history_complete"] is True


# ---------------------------------------------------------------- saved readings (D05-05, D01-09)
class Blocks:
    def __init__(self, block_hash):
        self.block_hash = block_hash

    async def block(self, height):
        if self.block_hash is None:
            raise SourceUnavailable("down")
        return {"height": height, "block_hash": self.block_hash}


@pytest.mark.parametrize("now,saved,state", [(OLD, OLD, "VALID"), (NEW, OLD, "INVALID"), (None, OLD, "UNKNOWN"), (OLD, None, "UNKNOWN")])
def test_a_saved_balance_says_whether_its_block_still_stands(now, saved, state):
    result = {"first": {"block": 5, "block_hash": saved}, "second": {"block": 6, "block_hash": OLD}}
    found = asyncio.run(wallet_snapshot.confirm(Blocks(now), result))
    assert found["first"]["check"]["state"] == state and found["invalid"] is (state == "INVALID" or now == NEW)


def test_the_same_block_gives_the_same_reading_twice(monkeypatch):
    hashes = iter([OLD, OLD, NEW])

    async def read_once():
        block_hash = next(hashes)

        class Node:
            id, symbol, rpc_fallbacks, rpc_url = "ethereum", "ETH", (), "https://fixture.test"

            def source_name(self):
                return "fixture"
        adapter = Node()

        async def rpc(method, params, cache=True):
            return {"eth_getBalance": "0xde0b6b3a7640000", "eth_call": "0x" + format(5_000_000, "064x"), "eth_blockNumber": "0xff", "eth_getBlockByNumber": {"timestamp": "0x66000000", "hash": block_hash}}[method]
        adapter.rpc = rpc

        class Reader:
            names = ["fixture"]

            def __init__(self, _):
                self.rpc = rpc
        monkeypatch.setattr(historical_balance, "_Reader", Reader)

        async def latest(_):
            return 255
        monkeypatch.setattr(historical_balance, "_latest", latest)
        return await historical_balance.read("ethereum", WALLET, block=100, adapter=adapter)
    first, second, replaced = (asyncio.run(read_once()) for _ in range(3))
    assert first["block_hash"] == OLD and first["reading_sha256"] == second["reading_sha256"] != replaced["reading_sha256"]
    assert first["reading_sha256"] == governance.reading_sha256({k: v for k, v in first.items() if k != "reading_sha256"})


# ---------------------------------------------------------------- one cache, two organisations (S04-04)
def test_kept_answers_hold_chain_data_only_so_two_organisations_see_their_own_labels(monkeypatch):
    from app.chains import base
    from app.intel import labels, routes
    chain, calls = EVMChain("ethereum"), []

    async def history(address, limit=50, cursor=None):
        async def read():
            calls.append(address)
            return [base.transfer("ethereum", TX, from_address=WALLET, to_address="0x" + "6" * 40, raw=1, decimals=18, asset="ETH", timestamp="2026-01-01T00:00:00+00:00", address=address)]
        rows = CACHE.get(("fixture", address))
        if rows is None:
            rows = await read()
            CACHE.put(("fixture", address), rows)
        return chain.history_result(address, rows, complete=True)
    chain.history = history
    monkeypatch.setattr(routes, "get_adapter", lambda n: chain)
    CACHE.items.clear()
    with connect() as db:
        labels.ensure_schema(db)
        columns = {r["name"] for r in db.execute("PRAGMA table_info(address_labels)")}
        row = {"id": "cc-label", "network": "ethereum", "address": "0x" + "6" * 40, "label": "Private note of tenant one", "category": "other", "classification": "USER-ADDED NOTE", "source": "TEST FIXTURE",
               "retrieved_at": "2026-01-01", "tenant_id": "cc-one", "scope": "tenant", "review_status": "approved"}
        row = {k: v for k, v in row.items() if k in columns}
        db.execute(f"INSERT OR REPLACE INTO address_labels ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
    one, two = (json.dumps(asyncio.run(routes._flow_node("ethereum", WALLET, None, tenant)), default=str) for tenant in ("cc-one", "cc-two"))
    assert len(calls) == 1, "the second answer came from the cache"
    assert "Private note of tenant one" in one and "Private note of tenant one" not in two


# ---------------------------------------------------------------- the block page (E02-02)
@pytest.mark.parametrize("head,final,parent,expected", [(120, 90, OLD, "ON_THE_CHAIN"), (120, 110, OLD, "FINAL"), (120, 90, NEW, "CONTRADICTED"), (None, None, OLD, "UNKNOWN"), (120, None, OLD, "ON_THE_CHAIN")])
def test_a_block_says_how_deep_it_is_and_whether_it_fits(head, final, parent, expected):
    class Node:
        family = "EVM"

        async def status(self):
            if head is None:
                raise SourceUnavailable("down")
            return {"latest_block": head}

        async def block(self, height):
            return {"height": height, "block_hash": parent}

        async def rpc(self, method, params, cache=True):
            if final is None:
                raise SourceUnavailable("no finalized tag")
            return {"number": hex(final)}
    found = asyncio.run(chain_check.block_state(Node(), {"height": 100, "block_hash": TX, "previous_hash": OLD}))
    assert found["chain_state"]["state"] == expected and found["confirmations"] == (None if head is None else 21)
    assert ("no longer replaces" in found["chain_state"]["text"]) is (expected == "FINAL")
