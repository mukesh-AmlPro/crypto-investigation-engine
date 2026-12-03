from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest

from app.blockchain.adapters.ethereum import (
    EthereumAdapter,
    EthereumRPCError,
    EthereumTransactionNotFound,
)


TX_HASH = "0x" + "a" * 64
ADDRESS = "0x" + "b" * 40


@pytest.fixture
def adapter():
    with patch.dict(
        "os.environ",
        {"ETHEREUM_RPC_URL": "http://127.0.0.1:8545"},
        clear=True,
    ):
        return EthereumAdapter()


def test_remote_http_endpoint_is_rejected():
    with patch.dict(
        "os.environ",
        {"ETHEREUM_RPC_URL": "http://rpc.example"},
        clear=True,
    ):
        with pytest.raises(ValueError, match="HTTPS"):
            EthereumAdapter()


def test_rpc_url_credentials_are_rejected():
    with patch.dict(
        "os.environ",
        {"ETHEREUM_RPC_URL": "https://user:pass@rpc.example"},
        clear=True,
    ):
        with pytest.raises(ValueError):
            EthereumAdapter()


def test_transaction_hash_validation(adapter):
    with pytest.raises(ValueError):
        adapter._validate_tx_hash("bad")
    assert adapter._validate_tx_hash(TX_HASH) == TX_HASH


@pytest.mark.asyncio
async def test_address_validation(adapter):
    assert await adapter.validate_address(ADDRESS) is True
    assert await adapter.validate_address("not-an-address") is False


@pytest.mark.asyncio
async def test_rpc_write_method_is_blocked(adapter):
    with pytest.raises(ValueError, match="not permitted"):
        await adapter._rpc("eth_sendRawTransaction", ["0xdeadbeef"])


@pytest.mark.asyncio
async def test_native_transaction_is_normalized(adapter):
    tx = {
        "hash": TX_HASH,
        "from": ADDRESS,
        "to": "0x" + "c" * 40,
        "value": hex(2 * 10**18),
        "gasPrice": hex(20 * 10**9),
    }
    receipt = {
        "blockNumber": hex(100),
        "blockHash": "0x" + "d" * 64,
        "status": "0x1",
        "gasUsed": hex(21000),
        "effectiveGasPrice": hex(20 * 10**9),
    }
    block = {"timestamp": hex(1760000000)}
    adapter._rpc = AsyncMock(side_effect=[tx, receipt, hex(105), block])

    result = await adapter.get_transaction(TX_HASH)

    assert result["network"] == "ethereum"
    assert result["tx_hash"] == TX_HASH
    assert result["status"] == "confirmed"
    assert result["confirmations"] == 6
    assert result["inputs"][0]["amount"] == Decimal("2")
    assert result["outputs"][0]["amount"] == Decimal("2")
    assert result["fee"] == Decimal("0.00042")


@pytest.mark.asyncio
async def test_pending_transaction_has_no_confirmations_or_fee(adapter):
    tx = {
        "hash": TX_HASH,
        "from": ADDRESS,
        "to": None,
        "value": "0x0",
    }
    adapter._rpc = AsyncMock(side_effect=[tx, None])

    result = await adapter.get_transaction(TX_HASH)

    assert result["status"] == "pending"
    assert result["confirmations"] is None
    assert result["fee"] is None
    assert result["outputs"] == []


@pytest.mark.asyncio
async def test_native_balance_is_converted_from_wei(adapter):
    adapter._rpc = AsyncMock(side_effect=[hex(123), hex(3 * 10**18)])

    result = await adapter.get_balance(ADDRESS)

    assert result["balance"] == Decimal("3")
    assert result["asset"] == "ETH"
    assert result["block_height"] == 123
    adapter._rpc.assert_any_await("eth_getBalance", [ADDRESS, hex(123)])


@pytest.mark.asyncio
async def test_missing_transaction_is_rejected(adapter):
    adapter._rpc = AsyncMock(return_value=None)
    with pytest.raises(EthereumTransactionNotFound, match="not found"):
        await adapter.get_transaction(TX_HASH)


@pytest.mark.asyncio
async def test_rpc_error_is_preserved(adapter):
    adapter._rpc = AsyncMock(side_effect=EthereumRPCError(-32000, "node error"))
    with pytest.raises(EthereumRPCError):
        await adapter.get_balance(ADDRESS)
