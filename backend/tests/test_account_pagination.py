"""Cursor pagination for Cosmos (per-query state) and NEAR (NearBlocks provider cursor)."""
import asyncio
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.chains import base
from app.chains.registry import get_adapter
from app.chains.vectors import VALID


@pytest.fixture()
def transport(monkeypatch):
    def install(handler):
        calls = []

        def wrapped(request):
            calls.append(request)
            return handler(request)
        monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(wrapped))
        base.CACHE.items.clear()
        return calls
    yield install
    base.CACHE.items.clear()


def run(coro):
    return asyncio.run(coro)


def _cosmos_tx(h, addr):
    return {"txhash": h, "height": "100", "timestamp": "2024-03-01T00:00:00Z", "code": 0,
            "tx": {"body": {"messages": [{"@type": "/cosmos.bank.v1beta1.MsgSend", "from_address": addr,
                                          "to_address": "cosmos1other", "amount": [{"denom": "uatom", "amount": "1000000"}]}]}}}


def test_cosmos_cursor_parsing():
    from app.chains.account import Cosmos, InvalidCursor
    assert Cosmos._cosmos_cursor(None) == (1, "sr")
    assert Cosmos._cosmos_cursor("2") == (2, "sr")
    assert Cosmos._cosmos_cursor("3:s") == (3, "s")
    for bad in ("0", "x", "2:q", "2:", "-1", "1" * 10):
        with pytest.raises(InvalidCursor):
            Cosmos._cosmos_cursor(bad)


def test_cosmos_pagination_only_requeries_open_searches(transport):
    addr = VALID["cosmos"][0]

    def handler(request):
        q = parse_qs(urlparse(str(request.url)).query)
        query, page = q["query"][0], int(q["page"][0])
        if "transfer.recipient" in query:
            if page > 1:  # Cosmos SDK answers an out-of-range page with a server error
                return httpx.Response(500, json={"code": 3})
            return httpx.Response(200, json={"tx_responses": []})
        return httpx.Response(200, json={"tx_responses": [_cosmos_tx(f"S{page}{i}", addr) for i in range(2)]})
    calls = transport(handler)
    atom = get_adapter("cosmos")
    first = run(atom.history(addr, limit=2))
    assert first["next_cursor"] == "2:s" and len(first["items"]) == 2
    second = run(atom.history(addr, limit=2, cursor=first["next_cursor"]))
    assert len(second["items"]) == 2
    page2 = [parse_qs(urlparse(str(c.url)).query) for c in calls[2:]]
    assert all("message.sender" in q["query"][0] for q in page2)


def test_cosmos_rejects_malformed_cursor_via_api_error_type():
    from app.chains.account import InvalidCursor
    atom = get_adapter("cosmos")
    with pytest.raises(InvalidCursor) as exc:
        run(atom.history(VALID["cosmos"][0], cursor="bogus"))
    assert exc.value.status_code == 400 and exc.value.code == "invalid_cursor"


def _near_row(h):
    return {"transaction_hash": h, "block_timestamp": "1700000000000000000", "predecessor_account_id": "alice.near",
            "receiver_account_id": "wrap.near", "actions": [{"action": "TRANSFER", "deposit": 1e24}],
            "outcomes": {"status": True}, "block": {"block_height": 1}}


def test_near_uses_provider_cursor_then_page_fallback(transport):
    def handler(request):
        q = parse_qs(urlparse(str(request.url)).query)
        if "cursor" in q:
            assert q["cursor"] == ["987"] and "page" not in q
            return httpx.Response(200, json={"txns": [_near_row("N3")]})
        return httpx.Response(200, json={"txns": [_near_row("N1"), _near_row("N2")], "cursor": "987"})
    transport(handler)
    near = get_adapter("near")
    first = run(near.history("wrap.near", limit=2))
    assert first["next_cursor"] == "c987" and first["source"] == "NearBlocks API"
    last = run(near.history("wrap.near", limit=2, cursor="c987"))
    assert last["next_cursor"] is None and last["complete_history"] and len(last["items"]) == 1


def test_near_page_fallback_and_invalid_cursor(transport):
    from app.chains.account import InvalidCursor

    def handler(request):
        q = parse_qs(urlparse(str(request.url)).query)
        assert q["page"] == ["3"]
        row = dict(_near_row("N9"), actions=[{"action": "FUNCTION_CALL", "deposit": 0}])
        return httpx.Response(200, json={"txns": [row, dict(row, transaction_hash="N10")]})
    transport(handler)
    near = get_adapter("near")
    res = run(near.history("wrap.near", limit=2, cursor="3"))
    assert res["next_cursor"] == "4" and res["items"] == [] and "contract calls only" in res["coverage_note"]
    for bad in ("0", "201", "c", "c$$", "x"):
        with pytest.raises(InvalidCursor):
            run(near.history("wrap.near", cursor=bad))


def test_near_accepts_opaque_provider_cursor(transport):
    def handler(request):
        q = parse_qs(urlparse(str(request.url)).query)
        if "cursor" in q:
            assert q["cursor"] == ["eyJ0IjoxfQ=="]
            return httpx.Response(200, json={"txns": []})
        return httpx.Response(200, json={"txns": [_near_row("N1"), _near_row("N2")], "cursor": "eyJ0IjoxfQ=="})
    transport(handler)
    near = get_adapter("near")
    first = run(near.history("wrap.near", limit=2))
    assert first["next_cursor"] == "ceyJ0IjoxfQ=="
    assert run(near.history("wrap.near", limit=2, cursor=first["next_cursor"]))["next_cursor"] is None


def test_evm_transaction_falls_back_to_blockscout_when_rpc_refuses(transport):
    h = "0x" + "ab" * 32
    sender, receiver, token = "0x" + "11" * 20, "0x" + "22" * 20, "0x" + "33" * 20

    def handler(request):
        url = str(request.url)
        if "optimism-rpc" in url:
            return httpx.Response(403, json={})
        if url.endswith(f"/api/v2/transactions/{h}"):
            return httpx.Response(200, json={
                "hash": h, "block_number": 123, "timestamp": "2026-01-01T00:00:00Z", "status": "ok",
                "fee": {"type": "actual", "value": "21000000000000"}, "value": "1000000000000000000",
                "from": {"hash": sender}, "to": {"hash": receiver}, "raw_input": "0xa9059cbb00",
                "token_transfers": [{"from": {"hash": sender}, "to": {"hash": receiver},
                                     "token": {"address_hash": token, "symbol": "USDC", "decimals": "6", "type": "ERC-20"},
                                     "total": {"value": "2500000", "decimals": "6"}}]})
        return httpx.Response(404, json={})
    transport(handler)
    tx = run(get_adapter("optimism").transaction(h))
    assert tx["source"] == "Blockscout" and "JSON-RPC refused" in tx["fallback_reason"]
    assert tx["status"] == "success" and tx["block"] == 123 and tx["method_id"] == "0xa9059cbb"
    assert [(t["asset"], t["amount"]) for t in tx["transfers"]] == [("ETH", "1"), ("USDC", "2.5")]


def test_evm_transaction_without_blockscout_reports_rpc_refusal(transport):
    transport(lambda request: httpx.Response(403, json={}))
    with pytest.raises(base.NotConfigured):
        run(get_adapter("bnb-smart-chain").transaction("0x" + "ab" * 32))
