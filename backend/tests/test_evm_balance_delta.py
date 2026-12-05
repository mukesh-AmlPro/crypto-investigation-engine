from unittest.mock import AsyncMock, patch

import pytest

from app.chains.base import NotSupported, SourceUnavailable
from app.intel.evm_balance_delta import normalize_balance_diff, trace_evm_balance_delta


TX_HASH = "0x" + "a" * 64
SENDER = "0x" + "1" * 40
RECEIVER = "0x" + "2" * 40
CONTRACT = "0x" + "3" * 40


def test_normalizes_transaction_scoped_native_balance_changes_and_fee():
    diff = {
        "pre": {
            SENDER: {"balance": hex(10 * 10**18), "nonce": "0x1"},
            RECEIVER: {"balance": hex(1 * 10**18)},
            CONTRACT: {"balance": "0x0"},
        },
        "post": {
            SENDER: {"balance": hex(7 * 10**18), "nonce": "0x2"},
            RECEIVER: {"balance": hex(3 * 10**18)},
            CONTRACT: {"balance": "0x0"},
        },
    }

    result = normalize_balance_diff(
        diff, "ethereum", TX_HASH, "test RPC", SENDER, 21_000 * 20_000_000_000,
    )

    assert result["account_count"] == 2
    sender = next(x for x in result["accounts"] if x["role"] == "sender")
    receiver = next(x for x in result["accounts"] if x["address"] == RECEIVER)
    assert sender["pre_balance_native"] == "10"
    assert sender["post_balance_native"] == "7"
    assert sender["balance_delta_native"] == "-3"
    assert receiver["balance_delta_native"] == "2"
    assert result["execution_fee_native"] == "0.00042"
    assert result["sender_balance_delta_excluding_execution_fee_native"] == "-2.99958"


def test_missing_balance_fields_are_unknown_not_zero():
    result = normalize_balance_diff(
        {"pre": {SENDER: {"nonce": "0x1"}}, "post": {SENDER: {"nonce": "0x2"}}},
        "ethereum", TX_HASH, "test RPC", SENDER, None,
    )
    assert result["accounts"][0]["balance_delta_known"] is False
    assert result["accounts"][0]["balance_delta_native"] is None


def test_created_and_deleted_accounts_use_zero_only_for_absent_side():
    result = normalize_balance_diff(
        {"pre": {}, "post": {RECEIVER: {"balance": "0x5"}}},
        "ethereum", TX_HASH, "test RPC", None, None,
    )
    assert result["accounts"][0]["pre_balance_native"] == "0"
    assert result["accounts"][0]["post_balance_native"] == "0.000000000000000005"


def test_balance_diff_caps_account_rows_and_marks_truncation():
    accounts = {f"0x{i:040x}": {"balance": "0x1"} for i in range(1, 5)}
    result = normalize_balance_diff(
        {"pre": {}, "post": accounts}, "ethereum", TX_HASH, "test RPC",
        None, None, max_accounts=2,
    )
    assert result["truncated"] is True
    assert len(result["accounts"]) == 2


def test_invalid_diff_shape_is_rejected():
    with pytest.raises(SourceUnavailable, match="invalid prestateTracer"):
        normalize_balance_diff({}, "ethereum", TX_HASH, "test RPC", None, None)


@pytest.mark.asyncio
async def test_trace_requests_transaction_scoped_prestate_diff_and_separates_fee():
    with patch("app.intel.evm_balance_delta.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [
            {"from": SENDER, "gasPrice": "0x4a817c800"},
            {"blockNumber": "0x10", "gasUsed": "0x5208", "effectiveGasPrice": "0x4a817c800"},
            {"pre": {SENDER: {"balance": "0x10"}}, "post": {SENDER: {"balance": "0x5"}}},
        ]
        result = await trace_evm_balance_delta("ethereum", TX_HASH)

    assert result["available"] is True
    assert rpc.await_count == 3
    assert rpc.await_args_list[2].args == (
        "debug_traceTransaction",
        [TX_HASH, {"tracer": "prestateTracer", "tracerConfig": {"diffMode": True}}],
    )
    assert rpc.await_args_list[2].kwargs == {"cache": False}


@pytest.mark.asyncio
async def test_pending_transaction_does_not_claim_balance_delta():
    with patch("app.intel.evm_balance_delta.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [{"from": SENDER}, None]
        with pytest.raises(NotSupported, match="pending"):
            await trace_evm_balance_delta("ethereum", TX_HASH)
        assert rpc.await_count == 2


@pytest.mark.asyncio
async def test_non_evm_network_is_rejected():
    with pytest.raises(NotSupported, match="only for EVM"):
        await trace_evm_balance_delta("bitcoin", TX_HASH)


@pytest.mark.asyncio
async def test_invalid_hash_is_rejected_before_rpc():
    with patch("app.intel.evm_balance_delta.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        with pytest.raises(ValueError, match="32-byte"):
            await trace_evm_balance_delta("ethereum", "bad")
        rpc.assert_not_awaited()
