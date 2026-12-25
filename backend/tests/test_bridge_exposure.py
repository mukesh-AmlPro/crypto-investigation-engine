"""S7.16: exposure behind a bridge as rows of their own. TEST FIXTURE histories and receipts; the bridge IDs are decoded by the real code."""
import asyncio
import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.chains.base import SourceUnavailable
from app.intel import bridge_exposure as bx, bridge_ids as ids
from app.main import app
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

ME, FAR, CAROL, MIXER, KRAKEN = ("0x" + c * 40 for c in "abcde")
SPOKE, USDC, USDC_FAR = ids.ACROSS_SPOKE["optimism"], "0x" + "1" * 40, "0x" + "2" * 40


def move(way, other, amount, minute, tx, contract=USDC, asset="USDC", me=ME, **extra):
    return {"direction": way, "from_address": me if way == "out" else other, "to_address": other if way == "out" else me, "amount": str(amount), "asset": asset, "contract": contract, "tx_hash": tx,
            "timestamp": f"2026-01-01T00:{minute:02d}:00+00:00", **extra}


class Net:
    symbol = "ETH"

    def __init__(self, network):
        self.id = network

    def validate(self, a):
        return a.lower()

    async def _token_meta(self, token):
        return "USDC", 6


@pytest.fixture
def world(monkeypatch):
    w = {"histories": {}, "labels": {}, "links": {}, "whole": {}, "confidence": "High", "read": []}
    monkeypatch.setattr(bx, "get_adapter", lambda n: Net(n) if n != "base" else (_ for _ in ()).throw(bx.UnknownNetwork(n)))

    async def history(adapter, address, pages):
        w["read"].append((adapter.id, address))
        items = w["histories"].get((adapter.id, address))
        return (items or [], {"pages_fetched": 0 if items is None else 1, "complete_history": w["whole"].get((adapter.id, address), True), "history_error": None if items is not None else "TEST FIXTURE down", "sources": ["TEST FIXTURE"]})

    async def receipt(adapter, network, tx):
        found = w["links"].get(tx)
        return found if isinstance(found, dict) else {"receipt": "ok", "events": [e for e, _ in found or []]}

    async def find(where, moment):
        return next((far for rows in w["links"].values() if isinstance(rows, list) for e, far in rows if (where.get("tx") or int(where["topics"][2], 16)) in (e["id"], e.get("number"))), None)

    async def correlate(a, tx_a, b, tx_b, tenant):
        side = lambda n, t: {"network": n, "tx": t, "timestamp": w["far_time"], "transfers": w.get("far_transfers", [])}
        return {"correlation_confidence": w["confidence"], "basis": "message ID", "source": side(a, tx_a), "destination": side(b, tx_b)}
    w["far_time"] = "2026-01-01T00:10:00+00:00"
    monkeypatch.setattr(bx, "collect_history", history)
    monkeypatch.setattr(bx.crosschain, "_receipt_ids", receipt)
    monkeypatch.setattr(bx.crosschain, "correlate", correlate)
    monkeypatch.setattr(bx, "_find", find)
    monkeypatch.setattr(bx, "labels_for", lambda db, n, xs, t: {a: v for a, v in w["labels"].items() if a in xs})
    return w


def across(number, amount=90, to="arbitrum-one", who=FAR, kind="sent"):
    word = lambda a: bytes.fromhex(a[2:]).rjust(32, b"\0")
    raw = int(amount * 10 ** 6).to_bytes(32, "big")
    return {"protocol": ids.ACROSS, "kind": kind, "id": f"origin chain {ids._chain_id('optimism')} deposit {number}", "number": number, "to_chain": ids._chain_id(to), "match": (word(USDC), word(USDC_FAR), raw, raw, word(ME), word(who))}


def run(way="out"):
    return asyncio.run(bx.expose("optimism", ME, way))


def test_the_other_side_is_a_row_of_its_own_and_never_more_than_what_crossed(world):
    world["histories"]["optimism", ME] = [move("out", SPOKE, 100, 1, "t1"), move("out", SPOKE, 60, 2, "t2"), move("out", CAROL, 40, 3, "t3")]
    world["links"] = {"t1": [(across(1), "f1")], "t2": {"receipt": "ok", "events": [{"protocol": ids.CCTP2, "kind": "sent", "id": None}]}}
    world["histories"]["arbitrum-one", FAR] = [move("out", MIXER, 500, 20, "x", USDC_FAR, me=FAR), move("out", CAROL, 7, 21, "y", USDC_FAR, me=FAR), move("out", MIXER, 99, 5, "before", USDC_FAR, me=FAR), move("out", MIXER, 8, 22, "other coin", "0x" + "9" * 40, "DAI", FAR)]
    world["labels"] = {MIXER: [{"label": "Some mixer", "category": "mixer"}]}
    d = run()
    assert d["assets"] == [{"asset": "USDC", "contract": USDC, "bridged": "160", "bridged_share_of_direct_percent": "80.00", "transfers": 2, "matched": "100", "matched_percent": "62.50", "matched_transfers": 1, "unknown_beyond": "60", "unknown_percent": "37.50"}]
    row = d["behind"][0]
    assert (row["network"], row["address"], row["crossed"]) == ("arbitrum-one", FAR, "90")
    assert row["categories"] == [{"category": "mixer", "at_most": "90", "share_percent": "100.00", "names": ["Some mixer"]}, {"category": "unknown", "at_most": "7", "share_percent": "7.78", "names": []}] and row["not_seen"] == "0"
    assert [u["tx_hash"] for u in d["unmatched"]] == ["t2"] and "cannot be looked up" in d["unmatched"][0]["reason"] and d["beyond"] == "unknown beyond the bridge" and "Do not add" in d["notes"][1]


def test_two_transfers_to_one_address_are_taken_together(world):
    world["histories"]["optimism", ME] = [move("out", SPOKE, 100, 1, "t1"), move("out", SPOKE, 100, 2, "t2")]
    world["links"] = {"t1": [(across(1, 50), "f1")], "t2": [(across(2, 30), "f2")]}
    world["histories"]["arbitrum-one", FAR] = [move("out", MIXER, 60, 20, "x", USDC_FAR, me=FAR)]
    world["labels"] = {MIXER: [{"label": "Some mixer", "category": "mixer"}]}
    d = run()
    assert len(d["behind"]) == 1 and d["behind"][0]["crossed"] == "80" and d["behind"][0]["categories"][0]["at_most"] == "60" and d["behind"][0]["not_seen"] == "20", "60 went to the mixer once, not once for each bridge transfer"


def test_a_known_receiver_ends_the_way(world):
    world["histories"]["optimism", ME] = [move("out", SPOKE, 100, 1, "t1")]
    world["links"], world["labels"] = {"t1": [(across(1), "f1")]}, {FAR: [{"label": "Big Exchange", "category": "exchange"}]}
    row = run()["behind"][0]
    assert row["categories"] == [{"category": "service", "at_most": "90", "share_percent": "100.00", "names": ["Big Exchange"]}] and ("arbitrum-one", FAR) not in world["read"]


@pytest.mark.parametrize("change, reason", [
    ({"confidence": "Medium"}, "not matched by message ID (Medium)"), ({"links": {"t1": {"receipt": "unavailable", "events": []}}}, "receipt could not be read"), ({"links": {"t1": []}}, "no message ID from a documented"),
    ({"links": {"t1": [(across(1), None)]}}, "was found on arbitrum-one in the blocks that were read"), ({"links": {"t1": [(across(1, to="base"), "f1")]}}, "went to base, a network that AMLPro does not read"),
    ({"links": {"t1": [(across(1), "f1"), (across(2), "f2")]}}, "more than one message")])
def test_what_is_not_matched_by_id_stays_unknown(world, change, reason):
    world["histories"]["optimism", ME], world["links"] = [move("out", SPOKE, 100, 1, "t1")], {"t1": [(across(1), "f1")]}
    world.update(change)
    d = run()
    assert d["behind"] == [] and reason in d["unmatched"][0]["reason"] and d["assets"][0]["unknown_percent"] == "100.00"


def test_an_unread_or_partly_read_far_history_is_not_a_clean_result(world):
    world["histories"]["optimism", ME], world["links"] = [move("out", SPOKE, 100, 1, "t1")], {"t1": [(across(1), "f1")]}
    row = run()["behind"][0]
    assert row["history"].startswith("not read") and row["categories"] == [] and row["not_seen"] == "90"
    world["histories"]["arbitrum-one", FAR], world["whole"]["arbitrum-one", FAR] = [move("out", CAROL, 1, 30, "x", USDC_FAR, me=FAR)], False
    row = run()["behind"][0]
    assert "only the newest part" in row["history"] and row["not_seen"] == "89"


def test_money_that_came_in_through_across_is_followed_back(world):
    world["histories"]["arbitrum-one", ME] = None
    world["histories"]["optimism", ME] = [move("in", SPOKE, 90, 12, "t1")]
    event = {**across(1, kind="done"), "id": f"origin chain {ids._chain_id('arbitrum-one')} deposit 1"}
    event["match"] = (*event["match"][:4], bytes.fromhex(FAR[2:]).rjust(32, b"\0"), event["match"][5])
    world["links"] = {"t1": [(event, "o1")]}
    world["histories"]["arbitrum-one", FAR] = [move("in", MIXER, 300, 5, "x", USDC, me=FAR), move("in", MIXER, 300, 30, "later", USDC, me=FAR)]
    world["labels"] = {MIXER: [{"label": "Some mixer", "category": "mixer"}]}
    d = run("in")
    assert d["behind"][0]["address"] == FAR and d["behind"][0]["categories"][0]["at_most"] == "90" and d["way"] == "in"


def test_only_a_few_transfers_are_looked_up_and_no_bridge_is_said(world, monkeypatch):
    monkeypatch.setattr(bx, "MAX_TX", 1)
    world["histories"]["optimism", ME], world["links"] = [move("out", SPOKE, 100, 1, "t1"), move("out", SPOKE, 100, 2, "t2")], {"t2": [(across(2), "f2")]}
    world["histories"]["arbitrum-one", FAR] = []
    d = run()
    assert "above the limit" in d["unmatched"][0]["reason"] and d["assets"][0]["matched_percent"] == "50.00"
    world["histories"]["optimism", ME] = [move("out", CAROL, 1, 1, "t1")]
    d = run()
    assert d["bridge_transfers"] == 0 and d["assets"] == [] and d["behind"] == []
    world["histories"]["optimism", ME] = None
    with pytest.raises(SourceUnavailable):
        run()


# ---------------------------------------------------------------- where the other side is looked for
def test_where_to_look_for_each_kind_of_message():
    a = bx._search(across(7), "optimism")
    assert a["network"] == "arbitrum-one" and a["address"] == ids.ACROSS_SPOKE["arbitrum-one"] and [int(t, 16) for t in a["topics"][1:]] == [10, 7] and not a["back"]
    back = bx._search({**across(7, kind="done"), "id": "origin chain 42161 deposit 7"}, "optimism")
    assert (back["network"], back["back"], [int(t, 16) for t in back["topics"][1:]]) == ("arbitrum-one", True, [10, 7]) and back["topics"][0] == ids.T_DEPOSITED
    assert bx._search({"protocol": ids.OP_DEPOSIT, "kind": "sent", "id": "0x1", "l2": "optimism"}, "ethereum") == {"network": "optimism", "tx": "0x1"}
    w = bx._search({"protocol": ids.WORMHOLE, "kind": "sent", "id": f"chain 2 emitter 0x{'ab' * 32} sequence 9", "to_domain": 23}, "ethereum")
    assert w["network"] == "arbitrum-one" and w["topics"] == [ids.T_WH_REDEEMED, f"0x{2:064x}", "0x" + "ab" * 32, f"0x{9:064x}"]
    for other in ({"protocol": ids.LZ, "kind": "sent", "id": "guid 1"}, {"protocol": ids.CCTP2, "kind": "sent", "id": None}, {"protocol": ids.OP, "kind": "sent", "id": "0x1", "l2": "optimism"}, across(1, to="bnb-smart-chain")):
        assert bx._search(other, "optimism") is None


def test_the_receiver_must_be_clear():
    deposit = {"protocol": ids.OP_DEPOSIT, "kind": "sent"}
    side = lambda *rows: {"network": "optimism", "transfers": [{"from_address": a, "to_address": b, "amount": n, "contract": None, "asset": "ETH", "kind": "native"} for a, b, n in rows]}
    assert bx._party(deposit, side(("0x" + "0" * 40, FAR, "2"))) == (FAR, None, Decimal(2))
    assert bx._party(deposit, side((ME, FAR, "2"), (ME, CAROL, "1"))) is None and bx._party(deposit, side()) is None
    odd = across(1)
    odd["match"] = (*odd["match"][:5], b"\x01" * 32)  # a receiver that is no EVM address
    assert bx._party(odd, side()) is None


def test_the_route(monitoring_setup, world):
    app.dependency_overrides.clear()
    client, url, body = TestClient(app), "/api/v1/intel/bridge-exposure", {"network": "optimism", "address": ME}
    assert client.post(url, json=body).status_code in (401, 403)
    as_user(INV)
    world["histories"]["optimism", ME] = []
    assert client.post(url, json=body).json()["bridge_transfers"] == 0 and json.dumps(client.post(url, json=body).json())
    assert client.post(url, json={**body, "way": "both"}).status_code == 422 and client.post(url, json={**body, "network": "nowhere?"}).status_code == 422
