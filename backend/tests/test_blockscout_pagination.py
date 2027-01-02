"""Regression coverage for nested Blockscout pagination cursors."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from app.chains.evm import EVMChain, _cursor_encode
from app.chains.base import InvalidCursor

ADDRESS = "0x" + "11" * 20


def test_explorer_cursor_keeps_provider_when_configuration_changes(monkeypatch):
    adapter = EVMChain("ethereum")
    primary = ("blockscout", "https://primary.example.invalid/api/v2")
    secondary = ("blockscout", "https://secondary.example.invalid/api/v2")
    candidates = [primary, secondary]
    monkeypatch.setattr(adapter, "history_candidates", lambda: list(candidates))
    fetch = AsyncMock(side_effect=[{"next_cursor": "page-two"}, {"next_cursor": None}])
    monkeypatch.setattr(adapter, "_blockscout_history", fetch)
    first = asyncio.run(adapter._history(ADDRESS))
    candidates.reverse()
    second = asyncio.run(adapter._history(ADDRESS, cursor=first["next_cursor"]))
    fetch.assert_awaited_with(ADDRESS, 50, "page-two", primary[1])
    assert second["next_cursor"] is None

    candidates.remove(primary)
    with pytest.raises(InvalidCursor, match="unavailable provider"):
        asyncio.run(adapter._history(ADDRESS, cursor=first["next_cursor"]))
    assert fetch.await_count == 2


def test_blockscout_second_page_preserves_independent_streams(monkeypatch):
    adapter = EVMChain("ethereum")
    monkeypatch.setattr(adapter, "history_candidates", lambda: [("blockscout", "https://example.invalid/api/v2")])
    request = AsyncMock(side_effect=[
        {"items": [], "next_page_params": None},
        {"items": [], "next_page_params": {"block_number": 123, "index": 0}},
        {"items": [], "next_page_params": None},  # internal transfers: one page only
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
    assert request.await_count == 5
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
    logs = [call for call in rpc.await_args_list if call.args[0] == "eth_getLogs"]
    assert len(logs) == 6
    for call in logs:
        assert call.args[1][0]["fromBlock"] == "0x0"
        assert call.args[1][0]["toBlock"] == "0x0"
    # Besides the logs, only the time of the oldest scanned block (block 0) is read.
    assert [call.args[:2] for call in rpc.await_args_list if call.args[0] != "eth_getLogs"] == [("eth_getBlockByNumber", ["0x0", False])]


# --- Additional regression coverage (issue #136) ---------------------------------------------------------------

from app.chains.base import SourceUnavailable  # noqa: E402
from app.chains.evm import _blockscout_cursor_decode, _etherscan_page  # noqa: E402


@pytest.mark.parametrize("state", [{"tx": {"filter": "to"}}, {"tok": {"Type": "ERC-721"}}, {"tx": {"url": "x"}},
                                   {"tx": {"block_number": {"nested": 1}}}, {"tx": {"k": "x" * 201}}, {"other": False}])
def test_blockscout_cursor_rejects_reserved_or_malformed_params(state):
    with pytest.raises(InvalidCursor):
        _blockscout_cursor_decode(_cursor_encode(state))


def test_blockscout_cursor_accepts_flat_next_page_params():
    state = {"tx": {"block_number": 5, "index": 0, "hash": "0xab"}, "tok": False}
    assert _blockscout_cursor_decode(_cursor_encode(state)) == state


@pytest.mark.parametrize("cursor", ["abc", "0", "-1", "1001", "1.5", True, {"page": 2}])
def test_etherscan_page_rejects_bad_cursors(cursor):
    with pytest.raises(InvalidCursor):
        _etherscan_page(cursor)


def test_etherscan_page_accepts_valid_pages():
    assert _etherscan_page(None) == 1 and _etherscan_page("") == 1 and _etherscan_page("7") == 7


def test_exhausted_blockscout_stream_is_not_requested_again(monkeypatch):
    adapter = EVMChain("ethereum")
    request = AsyncMock(return_value={"items": [], "next_page_params": {"block_number": 9, "index": 1}})
    monkeypatch.setattr(adapter, "request", request)
    result = asyncio.run(adapter._blockscout_history(ADDRESS, 50, _cursor_encode({"tx": False, "tok": {"block_number": 10, "index": 0}}),
                                                     "https://example.invalid/api/v2"))
    assert request.await_count == 1 and request.call_args.args[1].endswith("/token-transfers")
    assert _blockscout_cursor_decode(result["next_cursor"]) == {"tx": False, "tok": {"block_number": 9, "index": 1}, "int": False}


def test_continuation_failure_raises_instead_of_restarting(monkeypatch):
    adapter = EVMChain("ethereum")
    monkeypatch.setattr(adapter, "history_candidates", lambda: [("blockscout", "https://example.invalid/api/v2")])
    monkeypatch.setattr(adapter, "_blockscout_history", AsyncMock(side_effect=SourceUnavailable("HTTP 503")))
    restart = AsyncMock(return_value={"next_cursor": None})
    monkeypatch.setattr(adapter, "_rpc_history", restart)
    cursor = _cursor_encode({"src": 0, "c": _cursor_encode({"tx": {"block_number": 1, "index": 0}, "tok": False})})
    with pytest.raises(SourceUnavailable, match="cursor is still valid"):
        asyncio.run(adapter._history(ADDRESS, cursor=cursor))
    restart.assert_not_awaited()


def test_first_page_failure_still_falls_back_to_rpc(monkeypatch):
    adapter = EVMChain("ethereum")
    monkeypatch.setattr(adapter, "history_candidates", lambda: [("blockscout", "https://example.invalid/api/v2")])
    monkeypatch.setattr(adapter, "_blockscout_history", AsyncMock(side_effect=SourceUnavailable("HTTP 503")))
    fallback = AsyncMock(return_value={"next_cursor": None})
    monkeypatch.setattr(adapter, "_rpc_history", fallback)
    asyncio.run(adapter._history(ADDRESS))
    fallback.assert_awaited_once()
    assert fallback.call_args.args[2] == {}


def test_etherscan_history_marks_10k_limit_as_bounded(monkeypatch):
    adapter = EVMChain("ethereum")
    monkeypatch.setattr(adapter, "etherscan_key", "test-key", raising=False)
    row = {"hash": "0x" + "ab" * 32, "from": ADDRESS, "to": "0x" + "22" * 20, "value": "1", "gasUsed": "1", "gasPrice": "1",
           "timeStamp": "1767225600", "blockNumber": "5", "tokenDecimal": "0", "contractAddress": "0x" + "33" * 20}
    request = AsyncMock(return_value={"status": "1", "result": [row] * 100})
    monkeypatch.setattr(adapter, "request", request)
    mid = asyncio.run(adapter._etherscan_history(ADDRESS, 100, "50", "https://api.etherscan.io/v2/api"))
    assert mid["next_cursor"] == "51" and mid.get("history_coverage") is None
    last = asyncio.run(adapter._etherscan_history(ADDRESS, 100, "100", "https://api.etherscan.io/v2/api"))
    assert last["next_cursor"] is None and last["complete_history"] is False
    assert last["history_coverage"] == "bounded" and "10,000" in last["coverage_note"]
