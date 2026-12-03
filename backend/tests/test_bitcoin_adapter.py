
from unittest.mock import AsyncMock, patch

import pytest

from app.blockchain.adapters.bitcoin import (
    BitcoinAdapter,
    BitcoinRPCError,
)


VALID_TX_HASH = "a" * 64


@pytest.fixture
def adapter():
    with patch.dict(
        "os.environ",
        {
            "BITCOIN_RPC_URL": "http://localhost:8332",
            "BITCOIN_RPC_USER": "testuser",
            "BITCOIN_RPC_PASSWORD": "testpassword",
        },
    ):
        return BitcoinAdapter()


def test_adapter_network_name(adapter):
    assert adapter.network_name == "bitcoin"


@pytest.mark.asyncio
async def test_validate_address_valid(adapter):
    adapter._rpc = AsyncMock(
        return_value={"isvalid": True}
    )

    result = await adapter.validate_address(
        "test_bitcoin_address"
    )

    assert result is True


@pytest.mark.asyncio
async def test_validate_address_invalid(adapter):
    adapter._rpc = AsyncMock(
        return_value={"isvalid": False}
    )

    result = await adapter.validate_address(
        "invalid_address"
    )

    assert result is False


@pytest.mark.asyncio
async def test_validate_empty_address(adapter):
    result = await adapter.validate_address("")

    assert result is False


@pytest.mark.asyncio
async def test_get_transaction(adapter):
    expected = {
        "txid": VALID_TX_HASH,
        "confirmations": 10,
        "vin": [],
        "vout": [],
    }

    adapter._rpc = AsyncMock(return_value=expected)

    result = await adapter.get_transaction(VALID_TX_HASH)

    assert result["tx_hash"] == VALID_TX_HASH
    assert result["status"] == "confirmed"
    assert result["confirmations"] == 10
    assert result["inputs"] == []
    assert result["outputs"] == []
    adapter._rpc.assert_awaited_once_with(
        "getrawtransaction", [VALID_TX_HASH, 2]
    )


@pytest.mark.asyncio
async def test_get_transaction_invalid_hash(adapter):
    adapter._rpc = AsyncMock()

    with pytest.raises(ValueError):
        await adapter.get_transaction("invalid_hash")

    adapter._rpc.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_transaction_empty_hash(adapter):
    adapter._rpc = AsyncMock()

    with pytest.raises(ValueError):
        await adapter.get_transaction("")

    adapter._rpc.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_balance(adapter):
    expected = {
        "success": True,
        "total_amount": 1.25,
        "height": 900000,
    }

    adapter._rpc = AsyncMock(
        side_effect=[
            {"isvalid": True},
            {"descriptor": "addr(test_descriptor)"},
            expected,
        ]
    )

    result = await adapter.get_balance(
        "test_bitcoin_address"
    )

    assert str(result["balance"]) == "1.25"
    assert result["network"] == "bitcoin"
    assert result["scan_height"] == 900000


def test_missing_rpc_configuration():
    with patch.dict("os.environ", {}, clear=True):
        with pytest.raises(ValueError):
            BitcoinAdapter()


@pytest.mark.asyncio
async def test_rpc_error_handling(adapter):
    adapter._rpc = AsyncMock(
        side_effect=BitcoinRPCError(
            -5,
            "Invalid address"
        )
    )

    with pytest.raises(BitcoinRPCError):
        await adapter.validate_address(
            "invalid_address"
        )
