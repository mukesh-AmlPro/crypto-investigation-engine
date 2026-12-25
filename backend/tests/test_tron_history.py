import hashlib
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from app.blockchain.adapters.tron import TronAdapter, _base58_encode
from app.blockchain.tron_history import TronHistoryClient


def address(byte: str = "11") -> str:
    payload = bytes.fromhex("41" + byte * 20)
    checksum = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    return _base58_encode(payload + checksum)


@pytest.fixture
def client():
    adapter = object.__new__(TronAdapter)
    adapter.history_base_url = "https://api.trongrid.io"
    adapter.api_key = "test-key"
    adapter.timeout_seconds = 10
    return TronHistoryClient(adapter)


def test_native_history_normalizes_incoming_and_outgoing_trx(client):
    wallet = address("11")
    other = address("22")
    item = {
        "txID": "a" * 64,
        "block_number": 123,
        "block_timestamp": 1760000000000,
        "ret": [{"contractRet": "SUCCESS"}],
        "raw_data": {"contract": [
            {"type": "TransferContract", "parameter": {"value": {
                "owner_address": "41" + "22" * 20,
                "to_address": "41" + "11" * 20,
                "amount": 2500000,
            }}},
            {"type": "TransferContract", "parameter": {"value": {
                "owner_address": "41" + "11" * 20,
                "to_address": "41" + "22" * 20,
                "amount": 1000000,
            }}},
        ]},
    }
    activities = client._native(wallet, item)
    assert len(activities) == 2
    assert activities[0]["direction"] == "incoming"
    assert activities[0]["amount"] == Decimal("2.5")
    assert activities[1]["direction"] == "outgoing"
    assert activities[1]["to_address"] == other


def test_trc20_history_preserves_raw_units_and_uses_decimals(client):
    wallet = address("11")
    other = address("22")
    contract = address("33")
    item = {
        "transaction_id": "b" * 64,
        "block_number": 456,
        "block_timestamp": 1760000000000,
        "event_index": 2,
        "from": other,
        "to": wallet,
        "value": "1234567",
        "token_info": {
            "address": contract,
            "symbol": "USDT",
            "name": "Tether USD",
            "decimals": 6,
        },
    }
    activity = client._trc20(wallet, item)
    assert activity["direction"] == "incoming"
    assert activity["raw_amount"] == "1234567"
    assert activity["amount"] == Decimal("1.234567")
    assert activity["asset"] == "USDT"
    assert activity["contract_address"] == contract


def test_trc20_history_keeps_amount_null_without_decimals(client):
    wallet = address("11")
    item = {
        "transaction_id": "c" * 64,
        "from": address("22"),
        "to": wallet,
        "value": "900719925474099312345",
        "token_info": {"address": address("33"), "symbol": "TOKEN"},
    }
    activity = client._trc20(wallet, item)
    assert activity["amount"] is None
    assert activity["raw_amount"] == "900719925474099312345"


@pytest.mark.asyncio
async def test_address_history_uses_independent_cursors_and_merges_pages(client):
    wallet = address("11")
    native = {
        "txID": "a" * 64,
        "block_number": 1,
        "raw_data": {"contract": [{"type": "TransferContract", "parameter": {"value": {
            "owner_address": "41" + "22" * 20,
            "to_address": "41" + "11" * 20,
            "amount": 1000000,
        }}}]},
    }
    token = {
        "transaction_id": "b" * 64,
        "block_number": 2,
        "from": address("22"),
        "to": wallet,
        "value": "100",
        "token_info": {"address": address("33"), "symbol": "TKN", "decimals": 2},
    }
    client._page = AsyncMock(side_effect=[
        {"data": [native], "fingerprint": "native-next"},
        {"data": [token], "fingerprint": "token-next"},
    ])
    result = await client.get_address_history(
        wallet, limit=20, native_fingerprint="n-prev", trc20_fingerprint="t-prev"
    )
    assert result["count"] == 2
    assert result["pagination"]["native_next_fingerprint"] == "native-next"
    assert result["pagination"]["trc20_next_fingerprint"] == "token-next"
    assert result["complete_history"] is False
    assert client._page.await_args_list[0].args[1] == "transactions"
    assert client._page.await_args_list[0].args[3] == "n-prev"
    assert client._page.await_args_list[1].args[1] == "transactions/trc20"
    assert client._page.await_args_list[1].args[3] == "t-prev"


@pytest.mark.asyncio
async def test_address_history_rejects_oversized_page(client):
    with pytest.raises(ValueError, match="between 1 and 200"):
        await client.get_address_history(address(), limit=201)


@pytest.mark.asyncio
async def test_address_history_requires_separate_provider_configuration(client):
    client.adapter.history_base_url = ""
    with pytest.raises(ValueError, match="not configured"):
        await client.get_address_history(address())


@pytest.mark.asyncio
async def test_a_spending_permission_is_not_a_transfer(client):
    wallet = address("11")
    row = {"from": wallet, "to": address("22"), "value": "5", "block_timestamp": 1760000000000, "token_info": {"address": address("33"), "symbol": "USDT", "decimals": 6}}
    client._page = AsyncMock(side_effect=[{"data": [], "fingerprint": None},
                                          {"data": [{**row, "transaction_id": "a" * 64, "type": "Approval"}, {**row, "transaction_id": "b" * 64, "type": "Transfer"}], "fingerprint": None}])
    result = await client.get_address_history(wallet)
    assert [a["tx_hash"] for a in result["activities"]] == ["b" * 64]
