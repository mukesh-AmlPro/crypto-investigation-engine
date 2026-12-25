"""S5.9: several transactions of one incident in one ordered list, with shared addresses. TEST FIXTURE data only."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.chains.base import NotFound, SourceUnavailable
from app.intel import incident_timeline as it
from app.main import app
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from test_protocol_checks import ALICE, BOB, X, Y, tx

GOLD, SHOP, H1, H2, H3 = "0x" + "a7" * 20, "0x" + "5c" * 20, tx(1), tx(2), tx(3)
URL = "/api/v1/intel/incident-timeline"


def one(tx_hash, block, index, sender, moves=(), made=(), called=(), funder=None, time="2026-01-01T00:00:00+00:00", **extra):
    rows = [{"from": a, "to": b, "asset": GOLD, "symbol": "GOLD", "amount": n} for a, b, n in moves]
    return {"tx_hash": tx_hash, "block": block, "transaction_index": index, "block_time": time, "status": "carried out", "sender": {"address": sender, "first_funder": {"address": funder} if funder else None}, "documented": None, "flash_loans": [],
            "contracts_made": [{"address": a, "by": by} for a, by in made], "called_contracts": [{"address": a} for a in called], "moves": rows, "moves_total": len(rows), "net_complete": True, "labels": {}, "sanctioned": [], "sanctions_checked": True, "gaps": [],
            "net_receivers": [{"address": b, "received": [{"amount": n, "symbol": "GOLD"}]} for _, b, n in moves], **extra}


SETUP = one(H1, 10, 7, ALICE, made=[(X, ALICE)], called=[SHOP], funder=BOB)
ATTACK = one(H2, 12, 3, Y, moves=[(SHOP, X, "50")], called=[X, SHOP], time="2026-01-01T00:02:00+00:00")
CASH_OUT = one(H3, 12, 9, ALICE, moves=[(X, BOB, "30")], called=[X], time="2026-01-01T00:02:00+00:00")


def answers(monkeypatch, table):
    async def reconstruct(network, tx_hash, tenant_id, adapter):
        value = table[tx_hash]
        if isinstance(value, Exception):
            raise value
        if value is None:
            await asyncio.sleep(3600)
        return value
    monkeypatch.setattr(it.reconstruction, "reconstruct", reconstruct)


def read(hashes):
    from app.intel import smart_account
    return asyncio.run(it.timeline("ethereum", hashes, adapter=smart_account._adapter("ethereum")))


def test_the_order_of_the_chain_the_shared_addresses_and_the_sums(monkeypatch):
    answers(monkeypatch, {H1: SETUP, H2: ATTACK, H3: CASH_OUT})
    d = read([H3, H1, H2, H1])
    assert [(t["number"], t["tx_hash"], t["seconds_after_first"]) for t in d["transactions"]] == [(1, H1, 0), (2, H2, 120), (3, H3, 120)] and d["asked"] == 3 and d["not_read"] == []
    shared = {s["address"]: {x["number"]: x["roles"] for x in s["in"]} for s in d["shared"]}
    assert shared[ALICE] == {1: ["sent it", "made a contract in it"], 3: ["sent it"]}
    assert shared[X] == {1: ["made in it"], 2: ["had more afterwards", "paid or was paid in it", "was called in it"], 3: ["paid or was paid in it", "was called in it"]}
    assert shared[BOB] == {1: ["funded its sender"], 3: ["had more afterwards", "paid or was paid in it"]} and Y not in shared
    assert {g["address"]: g["received"][0]["amount"] for g in d["gained"]} == {X: "20", BOB: "30"} and d["sums_complete"]
    assert not any(word in json.dumps(d).lower() for word in ("attacker", "stolen", "hacker", "same person"))


def test_a_contract_that_is_only_called_comes_last(monkeypatch):
    answers(monkeypatch, {H1: SETUP, H2: one(H2, 11, 1, ALICE, called=[SHOP])})
    d = read([H1, H2])
    assert [(s["address"], s["only_called"]) for s in d["shared"]] == [(ALICE, False), (SHOP, True)]


def test_unrelated_transactions_share_nothing(monkeypatch):
    answers(monkeypatch, {H1: one(H1, 1, 1, ALICE), H2: one(H2, 2, 1, BOB)})
    d = read([H1, H2])
    assert d["shared"] == [] and d["gained"] == [] and "does not show that they belong to one incident" in d["notes"][0]


def test_what_was_not_read_is_named_and_the_sums_say_so(monkeypatch):
    monkeypatch.setattr(it, "SECONDS", 0.05)
    answers(monkeypatch, {H1: SETUP, H2: NotFound("TEST FIXTURE unknown"), H3: None})
    d = read([H1, H2, H3])
    assert [(m["tx_hash"], "time limit" in m["reason"]) for m in d["not_read"]] == [(H2, False), (H3, True)] and len(d["transactions"]) == 1 and d["sums_complete"] is False
    answers(monkeypatch, {H1: NotFound("TEST FIXTURE unknown"), H2: SourceUnavailable("TEST FIXTURE down")})
    with pytest.raises(SourceUnavailable):
        read([H1, H2])


def test_a_transaction_that_a_node_did_not_know_is_asked_once_more(monkeypatch):
    asked = []

    async def reconstruct(network, tx_hash, tenant_id, adapter):
        asked.append(tx_hash)
        if asked.count(tx_hash) == 1 and tx_hash == H1:
            raise NotFound("TEST FIXTURE unknown")
        return {H1: SETUP, H2: ATTACK}[tx_hash]
    monkeypatch.setattr(it.reconstruction, "reconstruct", reconstruct)
    assert read([H1, H2])["not_read"] == [] and sorted(asked) == sorted([H1, H1, H2])


def test_amounts_that_are_unknown_make_the_sums_incomplete_and_missing_places_come_last(monkeypatch):
    odd = one(H1, 5, None, ALICE, net_complete=False, time=None)
    odd["moves"] = [{"from": SHOP, "to": X, "asset": GOLD, "symbol": None, "amount": None}]
    answers(monkeypatch, {H1: odd, H2: one(H2, 5, 0, BOB)})
    d = read([H1, H2])
    assert [t["tx_hash"] for t in d["transactions"]] == [H2, H1] and d["transactions"][1]["seconds_after_first"] is None and d["sums_complete"] is False and d["gained"] == []


def test_the_route(monitoring_setup, monkeypatch):
    client = TestClient(app)
    app.dependency_overrides.clear()
    assert client.post(URL, json={"network": "ethereum", "tx_hashes": [H1, H2]}).status_code in (401, 403)
    as_user(INV)
    answers(monkeypatch, {H1: SETUP, H2: ATTACK})
    assert len(client.post(URL, json={"network": "ethereum", "tx_hashes": [H1, H2]}).json()["transactions"]) == 2
    for body in ({"network": "ethereum", "tx_hashes": [H1]}, {"network": "ethereum", "tx_hashes": [H1, H1]}, {"network": "ethereum", "tx_hashes": [H1, "0x12"]}, {"network": "ethereum", "tx_hashes": [tx(i) for i in range(11)]}, {"network": "../x", "tx_hashes": [H1, H2]}):
        assert client.post(URL, json=body).status_code == 422, body
