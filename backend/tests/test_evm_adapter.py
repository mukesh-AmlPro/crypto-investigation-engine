import pytest
from unittest.mock import AsyncMock

from app.blockchain.adapters.evm import EVMNetworkAdapter


def make_adapter(monkeypatch, network="bnb-smart-chain"):
    monkeypatch.setenv("BNB_SMART_CHAIN_RPC_URL", "http://127.0.0.1:8545")
    return EVMNetworkAdapter(network)


@pytest.mark.asyncio
async def test_evm_adapter_verifies_expected_chain_id(monkeypatch):
    item = make_adapter(monkeypatch)
    item._rpc = AsyncMock(return_value="0x38")
    assert await item.verify_chain() == {"network": "bnb-smart-chain", "chain_id": 56, "verified": True}


@pytest.mark.asyncio
async def test_evm_adapter_rejects_rpc_connected_to_wrong_chain(monkeypatch):
    item = make_adapter(monkeypatch)
    item._rpc = AsyncMock(return_value="0x1")
    with pytest.raises(ValueError, match="chain mismatch"):
        await item.verify_chain()


def test_evm_adapter_rejects_unconfigured_network(monkeypatch):
    monkeypatch.delenv("POLYGON_RPC_URL", raising=False)
    with pytest.raises(ValueError, match="not configured"):
        EVMNetworkAdapter("polygon")


def test_evm_adapter_rejects_unknown_network():
    with pytest.raises(ValueError, match="Unsupported EVM network"):
        EVMNetworkAdapter("not-a-chain")


@pytest.mark.asyncio
async def test_token_transfer_history_queries_incoming_and_outgoing_logs(monkeypatch):
    item = make_adapter(monkeypatch)
    address = "0x" + "a" * 40
    contract = "0x" + "b" * 40
    sender_topic = "0x" + "0" * 24 + "c" * 40
    recipient_topic = "0x" + "0" * 24 + "a" * 40
    log = {"address": contract, "topics": ["0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef", sender_topic, recipient_topic], "data": "0x" + format(123456, "064x"), "transactionHash": "0x" + "d" * 64, "blockNumber": "0x64", "logIndex": "0x0"}
    item.verify_chain = AsyncMock(return_value={"verified": True})
    item._rpc = AsyncMock(side_effect=[[log], [log]])
    item._token_metadata = AsyncMock(return_value=(6, "USDC"))
    result = await item.get_token_transfers(address, 100, 200)
    assert result["count"] == 1
    assert str(result["transfers"][0]["amount"]) == "0.123456"
    assert result["transfers"][0]["symbol"] == "USDC"
    assert item._rpc.await_count == 2


@pytest.mark.asyncio
async def test_token_transfer_history_rejects_unbounded_block_range(monkeypatch):
    item = make_adapter(monkeypatch)
    with pytest.raises(ValueError, match="cannot exceed"):
        await item.get_token_transfers("0x" + "a" * 40, 0, 10001)


@pytest.mark.asyncio
async def test_native_history_returns_incoming_and_outgoing_transfers(monkeypatch):
    item = make_adapter(monkeypatch)
    address = "0x" + "a" * 40
    other = "0x" + "b" * 40
    block = {
        "hash": "0x" + "e" * 64,
        "timestamp": "0x6553f100",
        "transactions": [
            {
                "hash": "0x" + "1" * 64,
                "from": other,
                "to": address,
                "value": "0xde0b6b3a7640000",
                "blockNumber": "0x64",
                "transactionIndex": "0x0",
            },
            {
                "hash": "0x" + "2" * 64,
                "from": address,
                "to": other,
                "value": "0x1bc16d674ec80000",
                "blockNumber": "0x64",
                "transactionIndex": "0x1",
            },
            {
                "hash": "0x" + "3" * 64,
                "from": other,
                "to": "0x" + "c" * 40,
                "value": "0x1",
                "blockNumber": "0x64",
                "transactionIndex": "0x2",
            },
        ],
    }
    item.verify_chain = AsyncMock(return_value={"verified": True})
    item._rpc = AsyncMock(return_value=block)

    result = await item.get_native_transfers(address, 100, 100)

    assert result["count"] == 2
    assert result["transfers"][0]["direction"] == "incoming"
    assert str(result["transfers"][0]["amount"]) == "1"
    assert result["transfers"][1]["direction"] == "outgoing"
    assert str(result["transfers"][1]["amount"]) == "2"
    assert result["scanned_blocks"] == 1
    item.verify_chain.assert_awaited_once()


@pytest.mark.asyncio
async def test_native_history_rejects_ranges_over_limit(monkeypatch):
    item = make_adapter(monkeypatch)
    with pytest.raises(ValueError, match="cannot exceed"):
        await item.get_native_transfers("0x" + "a" * 40, 0, 100)


@pytest.mark.asyncio
async def test_native_history_rejects_block_without_full_transactions(monkeypatch):
    item = make_adapter(monkeypatch)
    item.verify_chain = AsyncMock(return_value={"verified": True})
    item._rpc = AsyncMock(return_value={"transactions": "hashes"})
    with pytest.raises(ValueError, match="full block transactions"):
        await item.get_native_transfers("0x" + "a" * 40, 1, 1)
