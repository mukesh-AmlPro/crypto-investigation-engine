"""A trace or a download of a past period starts reading at its end. Transfers are TEST FIXTURES.

Production check 2026-12-25: a trace of the Bybit thieves' wallet for February 2025 found nothing, because only the newest pages (spam of later months) were read."""
import asyncio
from datetime import datetime, timezone

import pytest

from app.chains import evm
from app.chains.account import Tron
from app.chains.base import InvalidCursor, SourceUnavailable, decode_json_cursor
from app.chains.registry import get_adapter
from app.intel import history_window, trace

A, B = "0x" + "1" * 40, "0x" + "2" * 40


def test_the_end_of_a_period():
    end = history_window.end_of
    assert end("2025-02-28") == datetime(2025, 2, 28, 23, 59, 59, tzinfo=timezone.utc) == end("2025-02-28T23:59:59")
    assert end("2025-02-28T01:00:00+02:00").hour == 23 and end("soon") is None and end(None) is None


@pytest.mark.parametrize("cursor,position", [(None, (1, None)), ("3", (3, None)), ("3@21900000", (3, 21900000)), (4, (4, None))])
def test_explorer_page_and_end_block(cursor, position):
    assert evm._etherscan_position(cursor) == position


@pytest.mark.parametrize("cursor", ["3@", "@5", "3@x", "0@5", "-1", "3@5@6", True])
def test_bad_positions_are_refused(cursor):
    with pytest.raises(InvalidCursor):
        evm._etherscan_position(cursor)


def test_every_kind_of_evm_source_gets_its_own_start(monkeypatch):
    adapter, asked = get_adapter("ethereum"), []

    async def read(_self, a, limit, cursor, url=None):
        asked.append(cursor)
        raise SourceUnavailable("TEST")

    async def nodes(_self, a, limit, state, errors):
        asked.append(state)
        return {"items": [], "source_url": "x"}
    monkeypatch.setattr(type(adapter), "_blockscout_history", read)
    monkeypatch.setattr(type(adapter), "_etherscan_history", read)
    monkeypatch.setattr(type(adapter), "_rpc_history", nodes)
    monkeypatch.setattr(type(adapter), "history_candidates", lambda self: [("blockscout", "https://a.test"), ("etherscan", "https://b.test")])
    asyncio.run(adapter.history(A, 50, adapter.cursor_before(100)))
    assert evm._blockscout_cursor_decode(asked[0])["tx"] == {"block_number": 101, "index": 0, "items_count": 50}
    assert set(evm._blockscout_cursor_decode(asked[0])) == {"tx", "tok", "int"} and asked[1:] == ["1@100", {"rpc": 100}]
    for wrong in ({"before": -1}, {"before": "1"}, {"before": 1, "rpc": 2}, {"before": True}):
        with pytest.raises(InvalidCursor):
            evm._cursor_decode(evm._cursor_encode(wrong))


def test_etherscan_keeps_the_end_block_on_every_page(monkeypatch):
    adapter, asked = get_adapter("ethereum"), []
    row = {"hash": "0x" + "a" * 64, "from": A, "to": B, "value": "1", "timeStamp": "1740000000", "blockNumber": "90"}

    async def request(_self, _method, _url, params=None, **_k):
        asked.append(params)
        return {"status": "1", "result": [row] * params["offset"] if params["action"] == "txlist" else []}
    monkeypatch.setattr(type(adapter), "request", request)
    page = asyncio.run(adapter._etherscan_history(A, 10, "1@100", "https://routescan.test"))
    assert page["next_cursor"] == "2@100" and {p["endblock"] for p in asked if "action" in p and p["action"].startswith(("tx", "token"))} == {100}


def test_tron_repeats_the_end_on_every_page(monkeypatch):
    adapter, asked = Tron(), []

    async def request(_method, _url, params=None, **_k):
        asked.append(params)
        return {"data": [], "meta": {"fingerprint": "f"}}
    monkeypatch.setattr(adapter, "request", request)
    who, moment = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t", datetime(2025, 3, 1, tzinfo=timezone.utc)
    first = asyncio.run(adapter.history(who, 50, adapter.cursor_until(moment)))
    asyncio.run(adapter.history(who, 50, first["next_cursor"]))
    assert len(asked) == 4 and all(p["max_timestamp"] == 1740787200000 for p in asked) and decode_json_cursor(first["next_cursor"])["until"] == 1740787200000
    asked.clear()
    asyncio.run(adapter.history(who, 50, None))
    assert all("max_timestamp" not in p for p in asked)


class Busy:
    """A wallet whose newest pages hold only later transfers; it can start older only when it has cursor_until."""
    history_note, family = "", "Account"

    def __init__(self, can_start):
        if can_start:
            self.cursor_until = lambda moment: "old"

    def validate(self, a):
        return a

    def source_name(self):
        return "TEST"

    async def history(self, address, limit=50, cursor=None):
        old = cursor == "old"
        items = [{"tx_hash": "h" + address, "from_address": address, "to_address": "next", "amount": "5", "asset": "X", "direction": "out", "status": "success", "kind": "native",
                  "timestamp": "2025-02-28T12:00:00+00:00" if old else "2026-06-01T00:00:00+00:00", "block": 1}] if address == "seed" else []
        return {"items": items, "next_cursor": None if old or cursor == "9" else str(int(cursor or 0) + 1), "complete_history": old, "retrieved_at": "2026-12-25T00:00:00+00:00", "source": "TEST"}


@pytest.mark.parametrize("can_start,found", [(True, True), (False, False)])
def test_a_trace_of_a_past_period_starts_at_its_end(monkeypatch, can_start, found):
    monkeypatch.setattr(trace, "get_adapter", lambda _n: Busy(can_start))
    d = asyncio.run(trace.trace("tron", "seed", max_hops=2, target="next", date_from="2025-02-01", date_to="2025-02-28"))
    assert d["target_found"] is found  # the last day of the period counts as a whole day
    note = "read backwards from 2025-02-28 23:59 UTC" if can_start else "can be missing"
    assert any(note in x for x in d["limitations"])
    assert not any("backwards" in x for x in asyncio.run(trace.trace("tron", "seed", max_hops=1))["limitations"])


def test_no_block_no_guess(monkeypatch):
    from app.intel import historical_balance

    async def fails(*_a):
        raise SourceUnavailable("TEST")
    monkeypatch.setattr(historical_balance, "_latest", fails)
    got = asyncio.run(history_window.start(get_adapter("ethereum"), "2025-02-28"))
    assert got == {"cursor": None, "block": None, "note": history_window.NOT_FOUND}
    assert asyncio.run(history_window.start(get_adapter("ethereum"), "2999-01-01"))["note"] is None


@pytest.mark.parametrize("position,kept", [({"block_number": 101, "index": 0, "items_count": 50, "transaction_index": 0}, False), ({"block_number": 90, "index": 4}, {"block_number": 90, "index": 4})])
def test_a_silent_internal_list_is_not_waited_for_on_every_page(monkeypatch, position, kept):
    adapter = get_adapter("ethereum")

    async def request(_self, _method, url, params=None, **_k):
        if url.endswith("internal-transactions"):
            raise SourceUnavailable("TEST")
        return {"items": [], "next_page_params": {"block_number": 80, "index": 1}}
    monkeypatch.setattr(type(adapter), "request", request)
    above = {"block_number": 101, "index": 0, "items_count": 50}
    page = asyncio.run(adapter._blockscout_history(A, 50, evm._cursor_encode({"tx": above, "tok": above, "int": position}), "https://a.test"))
    assert evm._blockscout_cursor_decode(page["next_cursor"])["int"] == kept and page["history_coverage"] == "bounded" and page["complete_history"] is False


def test_the_other_explorer_gives_the_internal_list_when_the_first_is_silent(monkeypatch):
    """Production check 2026-12-25: the money left the Bybit wallet inside a contract call, and Blockscout did not answer for that wallet's internal list in time."""
    adapter, asked = get_adapter("ethereum"), []
    row = {"hash": "0x" + "c" * 64, "from": A, "to": B, "value": str(5 * 10 ** 18), "timeStamp": "1740147275", "blockNumber": "95", "type": "call", "traceId": "0_1", "isError": "0"}

    async def request(_self, _method, url, params=None, **_k):
        if "b.test" in url:
            asked.append((params["page"], params["endblock"]))
            return {"status": "1", "result": [row] * 50 if params["page"] == 1 else [row, {**row, "isError": "1"}]}
        if url.endswith("internal-transactions"):
            raise SourceUnavailable("TEST")
        return {"items": [], "next_page_params": {"block_number": 80, "index": 1}}
    monkeypatch.setattr(type(adapter), "request", request)
    monkeypatch.setattr(type(adapter), "history_candidates", lambda self: [("blockscout", "https://a.test"), ("etherscan", "https://b.test")])
    first = asyncio.run(adapter._blockscout_history(A, 50, evm._starting_at("blockscout", 100), "https://a.test"))
    assert len(first["items"]) == 50 and first["items"][0]["amount"] == "5" and first["items"][0]["source"] == "Etherscan API V2" and first.get("history_coverage") != "bounded"
    second = asyncio.run(adapter._blockscout_history(A, 50, first["next_cursor"], "https://a.test"))
    assert asked == [(1, 100), (2, 100)] and len(second["items"]) == 1 and evm._blockscout_cursor_decode(second["next_cursor"])["int"] is False

    async def refuses(_self, _method, url, params=None, **_k):
        if "b.test" in url:
            return {"status": "0", "message": "NOTOK", "result": "Max rate limit reached"}
        return await request(_self, _method, url, params)
    monkeypatch.setattr(type(adapter), "request", refuses)
    page = asyncio.run(adapter._blockscout_history(A, 50, None, "https://a.test"))
    assert page["items"] == [] and page["history_coverage"] == "bounded" and page["coverage_note"] == evm.INTERNAL_MISSING
