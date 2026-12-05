from unittest.mock import AsyncMock, patch

import pytest

from app.chains.base import NotSupported, SourceUnavailable
from app.intel.evm_execution import normalize_call_trace, trace_evm_execution


TX_HASH = "0x" + "a" * 64
FROM = "0x" + "1" * 40
TO = "0x" + "2" * 40
CONTRACT = "0x" + "3" * 40


def test_call_trace_extracts_bounded_internal_native_value_movements():
    trace = {
        "type": "CALL",
        "from": FROM,
        "to": CONTRACT,
        "value": "0x0",
        "gas": "0x10000",
        "gasUsed": "0x5000",
        "input": "0xa9059cbb" + "0" * 64,
        "calls": [{
            "type": "CALL",
            "from": CONTRACT,
            "to": TO,
            "value": hex(2 * 10**18),
            "gas": "0x5208",
            "gasUsed": "0x5208",
            "input": "0x",
        }],
    }

    result = normalize_call_trace(trace, "ethereum", TX_HASH, "test RPC")

    assert result["available"] is True
    assert result["call_count"] == 2
    assert result["calls"][1]["parent_index"] == 0
    assert result["calls"][0]["method_id"] == "0xa9059cbb"
    assert result["internal_transfer_count"] == 1
    assert result["internal_transfers"][0]["amount"] == "2"
    assert result["internal_transfers"][0]["from_address"] == CONTRACT
    assert "input" not in result["calls"][0]
    assert result["gas_profile"][0]["gas_used"] == result["calls"][1]["gas_used"]
    assert result["gas_profile"][0]["index"] == 1
    assert "do not sum frame values" in result["gas_profile_note"]


def test_trace_does_not_report_zero_value_or_root_call_as_internal_transfer():
    result = normalize_call_trace(
        {"type": "CALL", "from": FROM, "to": TO, "value": "0x0",
         "calls": [{"type": "STATICCALL", "from": TO, "to": CONTRACT, "value": "0x0"}]},
        "ethereum", TX_HASH, "test RPC",
    )
    assert result["internal_transfers"] == []


def test_trace_caps_number_of_calls_and_marks_truncation():
    result = normalize_call_trace(
        {"type": "CALL", "calls": [
            {"type": "CALL", "calls": [{"type": "CALL"}]},
            {"type": "CALL"},
        ]},
        "ethereum", TX_HASH, "test RPC", max_calls=2,
    )
    assert result["call_count"] == 2
    assert result["truncated"] is True


def test_trace_caps_depth_and_marks_truncation():
    result = normalize_call_trace(
        {"type": "CALL", "calls": [{"type": "CALL", "calls": [{"type": "CALL"}]}]},
        "ethereum", TX_HASH, "test RPC", max_depth=1,
    )
    assert result["call_count"] == 2
    assert result["truncated"] is True


def test_trace_rejects_malformed_provider_numeric_fields():
    with pytest.raises(SourceUnavailable, match="malformed gas"):
        normalize_call_trace({"type": "CALL", "gas": "not-hex"}, "ethereum", TX_HASH, "test RPC")


@pytest.mark.asyncio
async def test_execution_trace_calls_debug_trace_transaction():
    with patch("app.intel.evm_execution.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [
            {"type": "CALL", "from": FROM, "to": TO, "value": "0x1", "gas": "0x10000", "gasUsed": "0x5208"},
            {"gasUsed": "0x5208", "effectiveGasPrice": "0x3b9aca00"},
        ]
        result = await trace_evm_execution("ethereum", TX_HASH)

    assert result["available"] is True
    assert result["receipt_gas_used"] == 0x5208
    assert result["transaction_fee_native"] == "0.000021"
    assert result["fee_calculation"] == "receipt.gasUsed × receipt.effectiveGasPrice"
    rpc.assert_any_await(
        "debug_traceTransaction",
        [TX_HASH, {"tracer": "callTracer", "tracerConfig": {"onlyTopCall": False}}],
        cache=False,
    )
    rpc.assert_any_await("eth_getTransactionReceipt", [TX_HASH], cache=False)
    assert rpc.await_count == 2


@pytest.mark.asyncio
async def test_execution_trace_rejects_non_evm_network():
    with pytest.raises(NotSupported, match="only for EVM"):
        await trace_evm_execution("bitcoin", TX_HASH)


@pytest.mark.asyncio
async def test_execution_trace_maps_unsupported_provider_method():
    with patch("app.intel.evm_execution.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = SourceUnavailable("Ethereum RPC error: method not found")
        with pytest.raises(NotSupported, match="does not expose"):
            await trace_evm_execution("ethereum", TX_HASH)


@pytest.mark.asyncio
async def test_execution_trace_validates_transaction_hash_before_rpc():
    with patch("app.intel.evm_execution.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        with pytest.raises(ValueError, match="32-byte"):
            await trace_evm_execution("ethereum", "bad")
        rpc.assert_not_awaited()
