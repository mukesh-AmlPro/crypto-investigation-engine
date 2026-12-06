"""Regression coverage for nested Blockscout pagination cursors."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from app.chains.evm import EVMChain, _cursor_encode
from app.chains.base import InvalidCursor

ADDRESS = "0x" + "11" * 20


def test_blockscout_second_page_preserves_independent_streams(monkeypatch):
    adapter = EVMChain("ethereum")
    monkeypatch.setattr(adapter, "history_candidates", lambda: [("blockscout", "https://example.invalid/api/v2")])
    request = AsyncMock(side_effect=[
        {"items": [], "next_page_params": None},
        {"items": [], "next_page_params": {"block_number": 123, "index": 0}},
        {"items": [], "next_page_params": {"block_number": 122, "index": 0}},
        {"items": [], "next_page_params": None},
    ])
    monkeypatch.setattr(adapter, "request", request)
    first = asyncio.run(adapter.history(ADDRESS))
    assert first["next_cursor"]
    second = asyncio.run(adapter.history(ADDRESS, cursor=first["next_cursor"]))
    assert second["next_cursor"]
    third = asyncio.run(adapter.history(ADDRESS, cursor=second["next_cursor"]))
    assert third["next_cursor"] is None
    assert third["complete_history"] is True
    assert request.await_count == 4
    assert request.call_args.kwargs["params"] == {"block_number": 122, "index": 0, "type": "ERC-20"}


@pytest.mark.parametrize("state", [{"rpc": 1}, {"tx": {"apikey": "bad"}}, {"tok": ["bad"]}])
def test_blockscout_rejects_invalid_nested_cursor(state):
    adapter = EVMChain("ethereum")
    with pytest.raises(InvalidCursor):
        asyncio.run(adapter._blockscout_history(ADDRESS, 50, _cursor_encode(state), "https://example.invalid/api/v2"))


def test_rpc_zero_cursor_routes_to_rpc_without_explorer(monkeypatch):
    adapter = EVMChain("ethereum")
    monkeypatch.setattr(adapter, "history_candidates", lambda: [("blockscout", "https://example.invalid/api/v2")])
    fallback = AsyncMock(return_value={"next_cursor": None})
    monkeypatch.setattr(adapter, "_rpc_history", fallback)
    asyncio.run(adapter._history(ADDRESS, cursor=_cursor_encode({"rpc": 0})))
    fallback.assert_awaited_once_with(ADDRESS, 50, {"rpc": 0}, ["(continuing)"])


def test_rpc_zero_cursor_does_not_restart_at_head(monkeypatch):
    adapter = EVMChain("ethereum")
    monkeypatch.setenv("AMLPRO_EVM_RPC_HISTORY", "on")
    rpc = AsyncMock(return_value=[])
    monkeypatch.setattr(adapter, "rpc", rpc)
    asyncio.run(adapter._rpc_history(ADDRESS, 50, {"rpc": 0}, []))
    assert rpc.await_count == 6
    for call in rpc.await_args_list:
        assert call.args[0] == "eth_getLogs"
        assert call.args[1][0]["fromBlock"] == "0x0"
        assert call.args[1][0]["toBlock"] == "0x0"
