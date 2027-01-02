from unittest.mock import AsyncMock, patch

import pytest

from app.chains.base import SourceUnavailable
from app.intel.evm_execution import normalize_call_trace, trace_evm_execution

TX_HASH = "0x" + "a" * 64
FROM = "0x" + "1" * 40
TO = "0x" + "2" * 40


def test_gas_profile_ranks_provider_frames_without_summing_nested_values():
    result = normalize_call_trace({
        "type": "CALL", "from": FROM, "to": TO, "gas": "0x10000", "gasUsed": "0x200",
        "calls": [
            {"type": "CALL", "from": TO, "to": FROM, "gas": "0x1000", "gasUsed": "0x500"},
            {"type": "STATICCALL", "from": TO, "to": FROM, "gas": "0x800", "gasUsed": "0x300"},
            {"type": "CALL", "from": TO, "to": FROM, "gas": "0x400"},
        ],
    }, "ethereum", TX_HASH, "fixture")
    assert [row["gas_used"] for row in result["gas_profile"]] == [0x500, 0x300, 0x200]
    assert result["gas_profile"][0]["index"] == 1
    assert result["gas_profile"][0]["parent_index"] == 0
    assert result["gas_profile"][0]["gas_limit"] == 0x1000
    assert "do not sum" in result["gas_profile_note"]


@pytest.mark.asyncio
async def test_execution_trace_calculates_fee_only_from_receipt_fields():
    trace = {"type": "CALL", "from": FROM, "to": TO, "gas": "0x10000", "gasUsed": "0x5208"}
    receipt = {"gasUsed": "0x5208", "effectiveGasPrice": "0x3b9aca00"}
    with patch("app.intel.evm_execution.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [trace, receipt]
        result = await trace_evm_execution("ethereum", TX_HASH)
    assert result["receipt_gas_used"] == 0x5208
    assert result["effective_gas_price_wei"] == str(1_000_000_000)
    assert result["transaction_fee_native"] == "0.000021"
    assert result["fee_calculation"] == "receipt.gasUsed × receipt.effectiveGasPrice"
    rpc.assert_any_await("eth_getTransactionReceipt", [TX_HASH], cache=False)
    assert rpc.await_count == 2


@pytest.mark.asyncio
async def test_the_main_chain_fee_of_an_op_stack_receipt_is_added_and_shown_apart():
    trace = {"type": "CALL", "from": FROM, "to": TO, "gas": "0x10000", "gasUsed": "0x5208"}
    with patch("app.intel.evm_execution.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [trace, {"gasUsed": "0x5208", "effectiveGasPrice": "0x3b9aca00", "l1Fee": hex(9 * 10 ** 12)}]
        result = await trace_evm_execution("optimism", TX_HASH)
    assert result["transaction_fee_native"] == "0.00003" and result["l1_data_fee_native"] == "0.000009"
    assert result["fee_calculation"].endswith("receipt.l1Fee (data fee of the main chain)")


@pytest.mark.asyncio
async def test_missing_effective_gas_price_does_not_guess_transaction_fee():
    trace = {"type": "CALL", "from": FROM, "to": TO, "gas": "0x10000", "gasUsed": "0x5208"}
    with patch("app.intel.evm_execution.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [trace, {"gasUsed": "0x5208"}]
        result = await trace_evm_execution("ethereum", TX_HASH)
    assert result["receipt_gas_used"] == 0x5208
    assert result["transaction_fee_native"] is None
    assert result["fee_calculation"] == "Effective gas price not supplied by receipt"


@pytest.mark.asyncio
async def test_receipt_provider_failure_preserves_valid_trace_with_unknown_fee():
    trace = {"type": "CALL", "from": FROM, "to": TO, "gas": "0x10000", "gasUsed": "0x5208"}
    with patch("app.intel.evm_execution.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [trace, SourceUnavailable("fixture receipt unavailable")]
        result = await trace_evm_execution("ethereum", TX_HASH)
    assert result["available"] is True
    assert result["receipt_error"] == "source_unavailable"
    assert result["transaction_fee_native"] is None


def test_missing_frame_gas_remains_unknown_and_is_omitted_from_profile():
    result = normalize_call_trace({
        "type": "CALL", "from": FROM, "to": TO,
        "calls": [{"type": "CALL", "from": TO, "to": FROM}],
    }, "ethereum", TX_HASH, "fixture")
    assert result["calls"][0]["gas_used"] is None
    assert result["gas_profile"] == []


@pytest.mark.asyncio
async def test_missing_receipt_gas_used_does_not_become_a_zero_fee():
    trace = {"type": "CALL", "from": FROM, "to": TO, "gas": "0x10000", "gasUsed": "0x5208"}
    with patch("app.intel.evm_execution.EVMChain.rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [trace, {"effectiveGasPrice": "0x3b9aca00"}]
        result = await trace_evm_execution("ethereum", TX_HASH)
    assert result["receipt_gas_used"] is None
    assert result["transaction_fee_native"] is None
    assert result["fee_calculation"] == "Receipt gasUsed not supplied"
