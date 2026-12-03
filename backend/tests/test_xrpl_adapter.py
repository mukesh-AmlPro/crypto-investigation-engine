import pytest
from unittest.mock import AsyncMock

from app.blockchain.adapters.xrpl import (
    DROPS_PER_XRP,
    XRPLAdapter,
    XRPLRPCError,
)


ACCOUNT = "rG1QQv2nh2gr7RCZ1P8YYcBUKCCN633jCn"
TX_HASH = "A" * 64


def make_adapter(monkeypatch):
    monkeypatch.setenv("XRPL_RPC_URL", "http://127.0.0.1:5005")
    return XRPLAdapter()


def server_info(network_id=0):
    return {
        "info": {
            "network_id": network_id,
            "server_state": "full",
            "complete_ledgers": "32570-82521701",
            "validated_ledger": {"seq": 82521701},
        },
    }


def test_xrpl_classic_address_base58check_validation():
    assert XRPLAdapter.validate_xrp_address(ACCOUNT)
    with pytest.raises(ValueError):
        XRPLAdapter.validate_xrp_address("not-an-xrp-address")


def test_xrpl_transaction_hash_validation():
    assert XRPLAdapter._validate_tx_hash(TX_HASH) == TX_HASH
    with pytest.raises(ValueError):
        XRPLAdapter._validate_tx_hash("xyz")


def test_xrpl_rpc_url_rejects_remote_http_and_credentials(monkeypatch):
    monkeypatch.setenv("XRPL_RPC_URL", "http://rpc.example.com")
    with pytest.raises(ValueError, match="HTTPS"):
        XRPLAdapter()
    monkeypatch.setenv("XRPL_RPC_URL", "https://user:pass@rpc.example.com")
    with pytest.raises(ValueError, match="credentials"):
        XRPLAdapter()


@pytest.mark.asyncio
async def test_xrpl_verifies_mainnet_network_id(monkeypatch):
    item = make_adapter(monkeypatch)
    item._rpc = AsyncMock(return_value=server_info())
    result = await item.verify_network()
    assert result["network_id"] == 0
    assert result["verified"] is True


@pytest.mark.asyncio
async def test_xrpl_rejects_non_mainnet_provider(monkeypatch):
    item = make_adapter(monkeypatch)
    item._rpc = AsyncMock(return_value=server_info(1))
    with pytest.raises(ValueError, match="network mismatch"):
        await item.verify_network()


@pytest.mark.asyncio
async def test_xrpl_balance_converts_drops_to_xrp(monkeypatch):
    item = make_adapter(monkeypatch)
    item.verify_network = AsyncMock(return_value={"verified": True})
    item._rpc = AsyncMock(return_value={
        "account_data": {"Account": ACCOUNT, "Balance": "12345678"},
        "ledger_index": 100,
        "validated": True,
    })
    result = await item.get_balance(ACCOUNT)
    assert str(result["balance"]) == "12.345678"
    assert result["raw_balance_drops"] == "12345678"
    assert result["validated"] is True


@pytest.mark.asyncio
async def test_xrpl_account_history_normalizes_payment_and_marker(monkeypatch):
    item = make_adapter(monkeypatch)
    item.verify_network = AsyncMock(return_value={"verified": True})
    item._rpc = AsyncMock(return_value={
        "transactions": [{
            "hash": TX_HASH,
            "ledger_index": 99,
            "validated": True,
            "close_time_iso": "2024-01-01T00:00:00Z",
            "tx_json": {
                "TransactionType": "Payment",
                "Account": ACCOUNT,
                "Destination": "rLNaPoKeeBjZe2qs6x52yVPZpZ8td4dc6w",
                "Amount": "2500000",
                "Fee": "12",
            },
            "meta": {"TransactionResult": "tesSUCCESS", "delivered_amount": "2000000"},
        }],
        "marker": {"ledger": 99, "seq": 4},
        "validated": True,
    })
    result = await item.get_account_transactions(ACCOUNT, 25)
    assert result["count"] == 1
    assert str(result["transactions"][0]["amount"]["amount"]) == "2"
    assert str(result["transactions"][0]["fee_xrp"]) == "0.000012"
    assert XRPLAdapter._decode_marker(result["next_marker"]) == {"ledger": 99, "seq": 4}


@pytest.mark.asyncio
async def test_xrpl_account_history_rejects_large_page(monkeypatch):
    item = make_adapter(monkeypatch)
    with pytest.raises(ValueError, match="between 1 and 200"):
        await item.get_account_transactions(ACCOUNT, 201)


@pytest.mark.asyncio
async def test_xrpl_transaction_normalizes_native_payment(monkeypatch):
    item = make_adapter(monkeypatch)
    item.verify_network = AsyncMock(return_value={"verified": True})
    item._rpc = AsyncMock(return_value={
        "hash": TX_HASH,
        "ledger_index": 101,
        "validated": True,
        "tx_json": {
            "TransactionType": "Payment",
            "Account": ACCOUNT,
            "Destination": "rLNaPoKeeBjZe2qs6x52yVPZpZ8td4dc6w",
            "Amount": "3000000",
            "Fee": "10",
            "date": 0,
        },
        "meta": {"TransactionResult": "tesSUCCESS", "delivered_amount": "3000000"},
    })
    result = await item.get_transaction(TX_HASH)
    assert result["status"] == "confirmed"
    assert str(result["amount"]["amount"]) == "3"
    assert str(result["fee"]) == "0.00001"
    assert result["timestamp"].year == 2000


@pytest.mark.asyncio
async def test_xrpl_read_only_method_allowlist_blocks_submit(monkeypatch):
    item = make_adapter(monkeypatch)
    with pytest.raises(ValueError, match="not permitted"):
        await item._rpc("submit", {})
