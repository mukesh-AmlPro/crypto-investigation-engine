import hashlib
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest

from app.blockchain.adapters.tron import (
    TronAdapter,
    TronAPIError,
    TronTransactionNotFound,
    _tron_address_from_hex,
)


def make_tron_address():
    payload = bytes.fromhex("41" + "11" * 20)
    checksum = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    from app.blockchain.adapters.tron import _base58_encode
    return _base58_encode(payload + checksum)


TXID = "a" * 64
ADDRESS = make_tron_address()
ADDRESS_HEX = "41" + "11" * 20


@pytest.fixture
def adapter():
    with patch.dict(
        "os.environ",
        {"TRON_API_BASE_URL": "http://127.0.0.1:8090"},
        clear=True,
    ):
        return TronAdapter()


def test_remote_http_endpoint_is_rejected():
    with patch.dict(
        "os.environ",
        {"TRON_API_BASE_URL": "http://tron.example"},
        clear=True,
    ):
        with pytest.raises(ValueError, match="HTTPS"):
            TronAdapter()


@pytest.mark.asyncio
async def test_base58check_address_validation(adapter):
    assert adapter.validate_tron_address(ADDRESS) is True
    assert await adapter.validate_address("invalid") is False


def test_hex_address_is_converted_to_base58():
    assert _tron_address_from_hex(ADDRESS_HEX) == ADDRESS


def test_transaction_id_validation(adapter):
    assert adapter._validate_tx_hash(TXID) == TXID
    with pytest.raises(ValueError):
        adapter._validate_tx_hash("bad")


@pytest.mark.asyncio
async def test_write_api_endpoint_is_blocked(adapter):
    with pytest.raises(ValueError, match="not permitted"):
        await adapter._api("wallet/sendcoin")


@pytest.mark.asyncio
async def test_native_trx_transfer_is_normalized(adapter):
    raw = {
        "txID": TXID,
        "raw_data": {
            "contract": [{
                "type": "TransferContract",
                "parameter": {
                    "value": {
                        "owner_address": ADDRESS_HEX,
                        "to_address": "41" + "22" * 20,
                        "amount": 2_500_000,
                    }
                },
            }]
        },
        "ret": [{"contractRet": "SUCCESS"}],
    }
    info = {
        "blockNumber": 100,
        "blockID": "b" * 64,
        "blockTimeStamp": 1760000000000,
        "fee": 1000,
        "receipt": {"result": "SUCCESS"},
    }
    latest = {"block_header": {"raw_data": {"number": 105}}}
    adapter._api = AsyncMock(side_effect=[raw, info, latest])

    result = await adapter.get_transaction(TXID)

    assert result["network"] == "tron"
    assert result["status"] == "confirmed"
    assert result["confirmations"] == 6
    assert result["inputs"][0]["amount"] == Decimal("2.5")
    assert result["outputs"][0]["amount"] == Decimal("2.5")
    assert result["fee"] == Decimal("0.001")


@pytest.mark.asyncio
async def test_balance_converts_sun_to_trx(adapter):
    adapter._api = AsyncMock(side_effect=[
        {"balance": 3_000_000},
        {"block_header": {"raw_data": {"number": 123}}},
    ])
    result = await adapter.get_balance(ADDRESS)
    assert result["balance"] == Decimal("3")
    assert result["block_height"] == 123


@pytest.mark.asyncio
async def test_missing_transaction_is_reported(adapter):
    adapter._api = AsyncMock(return_value={})
    with pytest.raises(TronTransactionNotFound):
        await adapter.get_transaction(TXID)


@pytest.mark.asyncio
async def test_trc20_transfer_call_is_decoded_with_raw_token_units(adapter):
    contract_hex = "41" + "33" * 20
    recipient_hex = "41" + "22" * 20
    amount = 123456789
    calldata = (
        "a9059cbb"
        + ("0" * 24 + "22" * 20)
        + format(amount, "064x")
    )
    raw = {
        "txID": TXID,
        "raw_data": {
            "contract": [{
                "type": "TriggerSmartContract",
                "parameter": {
                    "value": {
                        "owner_address": ADDRESS_HEX,
                        "contract_address": contract_hex,
                        "data": calldata,
                    }
                },
            }]
        },
        "ret": [{"contractRet": "SUCCESS"}],
    }
    adapter._api = AsyncMock(side_effect=[raw, {}])

    result = await adapter.get_transaction(TXID)

    transfer = result["token_transfers"][0]
    assert transfer["contract_address"] == _tron_address_from_hex(contract_hex)
    assert transfer["from_address"] == ADDRESS
    assert transfer["to_address"] == _tron_address_from_hex(recipient_hex)
    assert transfer["raw_amount"] == str(amount)
    assert transfer["amount"] is None
    assert transfer["decimals"] is None


@pytest.mark.asyncio
async def test_trc20_transfer_from_call_uses_calldata_sender_and_recipient(adapter):
    contract_hex = "41" + "33" * 20
    sender_hex = "41" + "44" * 20
    recipient_hex = "41" + "55" * 20
    amount = 987654321
    calldata = (
        "23b872dd"
        + ("0" * 24 + "44" * 20)
        + ("0" * 24 + "55" * 20)
        + format(amount, "064x")
    )
    raw = {
        "txID": TXID,
        "raw_data": {
            "contract": [{
                "type": "TriggerSmartContract",
                "parameter": {
                    "value": {
                        "owner_address": ADDRESS_HEX,
                        "contract_address": contract_hex,
                        "data": calldata,
                    }
                },
            }]
        },
    }
    adapter._api = AsyncMock(side_effect=[raw, {}])

    result = await adapter.get_transaction(TXID)

    transfer = result["token_transfers"][0]
    assert transfer["from_address"] == _tron_address_from_hex(sender_hex)
    assert transfer["to_address"] == _tron_address_from_hex(recipient_hex)
    assert transfer["raw_amount"] == str(amount)
