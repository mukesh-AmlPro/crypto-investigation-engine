"""Transfers made inside contract calls, honest source names, and nodes that pruned a transaction. Invented data only."""
import asyncio

from app.chains.base import ChainAdapter, RateLimited, SourceUnavailable
from app.chains.registry import get_adapter
from app.intel import trace_verification as tv

ME, POOL = "0x" + "11" * 20, "0x" + "22" * 20
H = "0x" + "ab" * 32


def internal(call="call", value="5000000000000000000", **kw):
    return {"transaction_hash": H, "type": call, "from": {"hash": POOL}, "to": {"hash": ME}, "value": value, "success": True, "error": None,
            "timestamp": "2026-12-24T12:51:11.000000Z", "block_number": 9, "index": 4, **kw}


def blockscout(monkeypatch, rows, cursor=None, error=None):
    asked = []

    async def request(self, method, url, params=None, **kw):
        asked.append(url.rsplit("/", 1)[1])
        if url.endswith("/internal-transactions"):
            if error:
                raise error
            return {"items": rows, "next_page_params": None}
        return {"items": [], "next_page_params": None}
    monkeypatch.setattr(ChainAdapter, "request", request)
    return asyncio.run(get_adapter("ethereum")._blockscout_history(ME, 50, cursor, "https://eth.blockscout.com/api/v2")), asked


def test_money_paid_out_by_a_contract_is_in_the_history(monkeypatch):
    page, _ = blockscout(monkeypatch, [internal()])
    (row,) = page["items"]
    assert (row["direction"], row["from_address"], row["amount"], row["kind"], row["asset"]) == ("in", POOL, "5", "internal", "ETH")
    assert page["complete_history"] is True


def test_calls_that_move_nothing_are_never_transfers(monkeypatch):
    rows = [internal("delegatecall"), internal("staticcall"), internal("callcode"), internal(value="0"), internal(success=False), internal(error="Reverted")]
    page, _ = blockscout(monkeypatch, rows)
    assert page["items"] == []


def test_the_history_names_the_explorer_not_the_node(monkeypatch):
    page, _ = blockscout(monkeypatch, [internal()])
    assert page["source"] == page["items"][0]["source"] == "Blockscout"
    assert "receipt" in tv.reader_for("ethereum", {page["source"]})[0]  # so the check asks someone else


def test_without_internal_transfers_the_page_is_marked_incomplete(monkeypatch):
    page, _ = blockscout(monkeypatch, [], error=SourceUnavailable("down"))
    assert page["complete_history"] is False and page["history_coverage"] == "bounded" and "inside contract calls" in page["coverage_note"]


def test_a_cursor_from_before_this_stream_does_not_start_it_in_the_middle(monkeypatch):
    from app.chains.evm import _cursor_encode
    _, asked = blockscout(monkeypatch, [internal()], cursor=_cursor_encode({"tx": {"block_number": 5}, "tok": False}))
    assert asked == ["transactions"]


def test_etherscan_format(monkeypatch):
    async def request(self, method, url, params=None, **kw):
        if params["action"] != "txlistinternal":
            return {"status": "0", "message": "No transactions found", "result": []}
        base = {"hash": H, "from": POOL, "to": ME, "value": "1000000000000000000", "timeStamp": "1797999567", "blockNumber": "9", "traceId": "0_1"}
        return {"status": "1", "result": [{**base, "type": "call", "isError": "0"}, {**base, "type": "delegatecall", "isError": "0"}, {**base, "type": "call", "isError": "1"}]}
    monkeypatch.setattr(ChainAdapter, "request", request)
    page = asyncio.run(get_adapter("ethereum")._etherscan_history(ME, 50, None, "https://api.routescan.io/v2/network/mainnet/evm/1/etherscan/api"))
    assert [(t["kind"], t["amount"]) for t in page["items"]] == [("internal", "1")] and page["source"] == "Routescan"


def test_another_node_is_asked_when_one_has_pruned_the_receipt(monkeypatch):
    chain = get_adapter("ethereum")
    assert len(chain.rpc_endpoints) > 1
    first, second = chain.rpc_endpoints[0]["url"], chain.rpc_endpoints[1]["url"]

    async def request(self, method, url, **kw):
        if url == first:
            return {"result": None}
        if url == second:
            return {"result": {"status": "0x1"}}
        raise RateLimited("busy")
    monkeypatch.setattr(ChainAdapter, "request", request)
    assert asyncio.run(chain.rpc("eth_getTransactionReceipt", [H])) == {"status": "0x1"}
    assert chain.served_rpc == chain.rpc_endpoints[1]["name"] and chain.rpc_fallbacks[-1]["error"] == "NoRecord"

    async def nobody(self, method, url, **kw):
        return {"result": None}
    monkeypatch.setattr(ChainAdapter, "request", nobody)
    assert asyncio.run(get_adapter("ethereum").rpc("eth_getTransactionReceipt", [H])) is None
