from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest

from app.blockchain.adapters.bitcoin import BitcoinAdapter, BitcoinRPCError


TXID = "a" * 64


@pytest.fixture
def adapter():
    env = {
        "BITCOIN_RPC_URL": "http://127.0.0.1:8332",
        "BITCOIN_RPC_USER": "test-user",
        "BITCOIN_RPC_PASSWORD": "test-password",
    }
    with patch.dict("os.environ", env, clear=True):
        return BitcoinAdapter()


def test_remote_http_rpc_endpoint_is_rejected():
    env = {
        "BITCOIN_RPC_URL": "http://example.com:8332",
        "BITCOIN_RPC_USER": "user",
        "BITCOIN_RPC_PASSWORD": "password",
    }
    with patch.dict("os.environ", env, clear=True):
        with pytest.raises(ValueError, match="HTTPS"):
            BitcoinAdapter()


def test_rpc_url_with_embedded_credentials_is_rejected():
    env = {
        "BITCOIN_RPC_URL": "http://user:password@127.0.0.1:8332",
        "BITCOIN_RPC_USER": "user",
        "BITCOIN_RPC_PASSWORD": "password",
    }
    with patch.dict("os.environ", env, clear=True):
        with pytest.raises(ValueError):
            BitcoinAdapter()


def test_invalid_timeout_is_rejected():
    env = {
        "BITCOIN_RPC_URL": "http://127.0.0.1:8332",
        "BITCOIN_RPC_USER": "user",
        "BITCOIN_RPC_PASSWORD": "password",
        "BITCOIN_RPC_TIMEOUT_SECONDS": "999",
    }
    with patch.dict("os.environ", env, clear=True):
        with pytest.raises(ValueError):
            BitcoinAdapter()


@pytest.mark.asyncio
async def test_rpc_method_allowlist_blocks_write_methods(adapter):
    with pytest.raises(ValueError, match="not permitted"):
        await adapter._rpc("sendrawtransaction", ["deadbeef"])


@pytest.mark.asyncio
async def test_transaction_is_normalized_and_fee_is_calculated(adapter):
    raw_tx = {
        "txid": TXID,
        "confirmations": 12,
        "blockhash": "b" * 64,
        "vin": [
            {
                "txid": "c" * 64,
                "vout": 0,
                "prevout": {
                    "value": 1.5,
                    "scriptPubKey": {"address": "bc1q-input"},
                },
            }
        ],
        "vout": [
            {
                "n": 0,
                "value": 1.2,
                "scriptPubKey": {"address": "bc1q-output", "type": "witness_v0_keyhash"},
            }
        ],
        "size": 220,
        "vsize": 140,
        "weight": 560,
    }
    adapter._rpc = AsyncMock(side_effect=[
        raw_tx,
        {"height": 900000, "time": 1760000000},
    ])

    result = await adapter.get_transaction(TXID)

    assert result["network"] == "bitcoin"
    assert result["tx_hash"] == TXID
    assert result["status"] == "confirmed"
    assert result["confirmations"] == 12
    assert result["block_height"] == 900000
    assert result["fee"] == Decimal("0.3")
    assert result["inputs"][0]["address"] == "bc1q-input"
    assert result["outputs"][0]["amount"] == Decimal("1.2")
    assert result["virtual_size"] == 140


@pytest.mark.asyncio
async def test_fee_is_not_guessed_when_prevout_data_is_missing(adapter):
    raw_tx = {
        "txid": TXID,
        "confirmations": 0,
        "vin": [{"txid": "c" * 64, "vout": 0}],
        "vout": [
            {"n": 0, "value": 0.5, "scriptPubKey": {"address": "bc1q-output"}}
        ],
    }
    adapter._rpc = AsyncMock(return_value=raw_tx)

    result = await adapter.get_transaction(TXID)

    assert result["fee"] is None
    assert result["status"] == "unconfirmed"
    assert result["inputs"][0]["amount"] is None


@pytest.mark.asyncio
async def test_wrong_transaction_returned_by_rpc_is_rejected(adapter):
    adapter._rpc = AsyncMock(return_value={"txid": "d" * 64, "vin": [], "vout": []})

    with pytest.raises(ValueError, match="different transaction"):
        await adapter.get_transaction(TXID)


@pytest.mark.asyncio
async def test_balance_validates_address_before_utxo_scan(adapter):
    adapter._rpc = AsyncMock(return_value={"isvalid": False})

    with pytest.raises(ValueError, match="Invalid Bitcoin address"):
        await adapter.get_balance("not-a-bitcoin-address")

    adapter._rpc.assert_awaited_once_with("validateaddress", ["not-a-bitcoin-address"])


@pytest.mark.asyncio
async def test_balance_returns_current_utxo_semantics(adapter):
    adapter._rpc = AsyncMock(side_effect=[
        {"isvalid": True},
        {"descriptor": "addr(bc1qexample)#checksum"},
        {"success": True, "total_amount": 0.125, "height": 900001},
    ])

    result = await adapter.get_balance("bc1qexample")

    assert result["balance"] == Decimal("0.125")
    assert result["balance_type"] == "current_utxo_balance"
    assert result["scan_height"] == 900001
    assert adapter._rpc.await_count == 3


@pytest.mark.asyncio
async def test_rpc_error_is_preserved(adapter):
    adapter._rpc = AsyncMock(side_effect=BitcoinRPCError(-5, "not found"))

    with pytest.raises(BitcoinRPCError) as exc:
        await adapter.get_transaction(TXID)

    assert exc.value.code == -5
