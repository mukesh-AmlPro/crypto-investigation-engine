import pytest
from unittest.mock import AsyncMock, patch

from app.chains.base import NotFound, SourceUnavailable
from app.chains.evm import EVMChain

TX_HASH = "0x" + "ab" * 32
SENDER = "0x" + "11" * 20
RECIPIENT = "0x" + "22" * 20


@pytest.mark.asyncio
async def test_read_only_simulation_success_uses_latest_block_and_hides_calldata():
    adapter = EVMChain("ethereum")
    tx = {
        "from": SENDER, "to": RECIPIENT, "value": "0xde0b6b3a7640000",
        "input": "0x12345678aabb", "gas": "0x100000", "blockNumber": "0x80",
    }
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [tx, "0x100", "0xdeadbeef", "0x5208"]
        result = await adapter.simulate_transaction(TX_HASH)

    assert result["status"] == "success"
    assert result["simulation_block"] == 256
    assert result["original_transaction_block"] == 128
    assert result["value_native"] == "1"
    assert result["input_bytes"] == 6
    assert result["call_output_bytes"] == 4
    assert result["gas_estimate"] == 21000
    assert "input" not in result and "output" not in result
    assert [call.args[0] for call in rpc.await_args_list] == [
        "eth_getTransactionByHash", "eth_blockNumber", "eth_call", "eth_estimateGas"
    ]
    assert rpc.await_args_list[2].args[1][1] == "0x100"
    assert rpc.await_args_list[3].args[1][1] == "0x100"


@pytest.mark.asyncio
async def test_read_only_simulation_reports_revert_without_returning_raw_error():
    adapter = EVMChain("ethereum")
    tx = {"from": SENDER, "to": RECIPIENT, "value": "0x0", "input": "0x", "blockNumber": "0x80"}
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [tx, "0x100", SourceUnavailable("execution reverted: sensitive revert payload")]
        result = await adapter.simulate_transaction(TX_HASH)

    assert result["status"] == "reverted"
    assert result["gas_estimate"] is None
    assert "sensitive revert payload" not in str(result)


@pytest.mark.asyncio
async def test_read_only_simulation_keeps_call_success_when_gas_estimation_unsupported():
    adapter = EVMChain("ethereum")
    tx = {"from": SENDER, "to": RECIPIENT, "value": "0x0", "input": "0x"}
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [tx, "0x100", "0x", SourceUnavailable("method not supported")]
        result = await adapter.simulate_transaction(TX_HASH)

    assert result["status"] == "success"
    assert result["gas_estimate_status"] == "unavailable"
    assert result["call_output_bytes"] == 0


@pytest.mark.asyncio
async def test_contract_creation_simulation_is_explicitly_unsupported():
    adapter = EVMChain("ethereum")
    tx = {"from": SENDER, "to": None, "input": "0x6000"}
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.return_value = tx
        result = await adapter.simulate_transaction(TX_HASH)

    assert result["status"] == "unsupported"
    assert "Contract-creation" in result["reason"]
    rpc.assert_awaited_once()


@pytest.mark.asyncio
async def test_simulation_rejects_invalid_hash_input_and_large_calldata():
    adapter = EVMChain("ethereum")
    with pytest.raises(ValueError):
        await adapter.simulate_transaction("not-a-hash")

    tx = {"from": SENDER, "to": RECIPIENT, "value": "0x0", "input": "0x" + "aa" * 131073}
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.return_value = tx
        with pytest.raises(ValueError, match="128 KiB"):
            await adapter.simulate_transaction(TX_HASH)


@pytest.mark.asyncio
async def test_simulation_returns_not_found_for_unknown_transaction():
    adapter = EVMChain("ethereum")
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.return_value = None
        with pytest.raises(NotFound):
            await adapter.simulate_transaction(TX_HASH)
