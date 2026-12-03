import pytest
from unittest.mock import AsyncMock

from app.blockchain.adapters.solana import (
    MAINNET_GENESIS_HASH,
    SolanaAdapter,
    SolanaRPCError,
)


def b58encode(data: bytes) -> str:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    number = int.from_bytes(data, "big")
    encoded = ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = alphabet[remainder] + encoded
    zeros = len(data) - len(data.lstrip(b"\\x00"))
    return "1" * zeros + (encoded or ("" if zeros else "1"))


def make_adapter(monkeypatch):
    monkeypatch.setenv("SOLANA_RPC_URL", "http://127.0.0.1:8899")
    return SolanaAdapter()


def test_solana_address_validation_checks_decoded_length():
    assert SolanaAdapter.validate_solana_address("11111111111111111111111111111111")
    with pytest.raises(ValueError):
        SolanaAdapter.validate_solana_address("not-an-address")


def test_solana_signature_validation_requires_64_decoded_bytes():
    signature = b58encode(b"\\x01" * 64)
    assert SolanaAdapter._validate_signature(signature) == signature
    with pytest.raises(ValueError):
        SolanaAdapter._validate_signature("1" * 87)


def test_solana_rpc_rejects_remote_http_and_credentials(monkeypatch):
    monkeypatch.setenv("SOLANA_RPC_URL", "http://rpc.example.com")
    with pytest.raises(ValueError, match="HTTPS"):
        SolanaAdapter()
    monkeypatch.setenv("SOLANA_RPC_URL", "https://user:pass@rpc.example.com")
    with pytest.raises(ValueError, match="credentials"):
        SolanaAdapter()


@pytest.mark.asyncio
async def test_solana_verifies_mainnet_genesis_hash(monkeypatch):
    item = make_adapter(monkeypatch)
    item._rpc = AsyncMock(side_effect=[MAINNET_GENESIS_HASH, 123456])
    result = await item.verify_network()
    assert result["cluster"] == "mainnet-beta"
    assert result["verified"] is True


@pytest.mark.asyncio
async def test_solana_rejects_wrong_cluster(monkeypatch):
    item = make_adapter(monkeypatch)
    item._rpc = AsyncMock(return_value="devnet-genesis")
    with pytest.raises(ValueError, match="cluster mismatch"):
        await item.verify_network()


@pytest.mark.asyncio
async def test_solana_address_history_returns_pagination_cursor(monkeypatch):
    item = make_adapter(monkeypatch)
    signature = b58encode(b"\\x02" * 64)
    item.verify_network = AsyncMock(return_value={"verified": True})
    item._rpc = AsyncMock(return_value=[{
        "signature": signature,
        "slot": 99,
        "blockTime": 1700000000,
        "err": None,
        "confirmationStatus": "finalized",
        "memo": None,
    }])
    result = await item.get_transaction_signatures("11111111111111111111111111111111", 10)
    assert result["count"] == 1
    assert result["next_before"] == signature
    assert result["signatures"][0]["status"] == "confirmed"


@pytest.mark.asyncio
async def test_solana_address_history_rejects_unbounded_page(monkeypatch):
    item = make_adapter(monkeypatch)
    with pytest.raises(ValueError, match="between 1 and 100"):
        await item.get_transaction_signatures("11111111111111111111111111111111", 101)


def test_solana_instruction_decoder_extracts_native_and_spl_transfers():
    instructions = [
        {
            "program": "system",
            "parsed": {
                "type": "transfer",
                "info": {
                    "source": "11111111111111111111111111111111",
                    "destination": "Vote111111111111111111111111111111111111111",
                    "lamports": 2000000000,
                },
            },
        },
        {
            "program": "spl-token",
            "parsed": {
                "type": "transferChecked",
                "info": {
                    "source": "source-token-account",
                    "destination": "destination-token-account",
                    "mint": "mint-address",
                    "authority": "owner-address",
                    "tokenAmount": {"amount": "12345", "decimals": 2},
                },
            },
        },
    ]
    native, tokens, truncated = SolanaAdapter._decode_transfers(instructions)
    assert not truncated
    assert str(native[0]["amount"]) == "2"
    assert tokens[0]["raw_amount"] == "12345"
    assert str(tokens[0]["amount"]) == "123.45"


@pytest.mark.asyncio
async def test_solana_transaction_normalizes_parsed_transfers_and_fee(monkeypatch):
    item = make_adapter(monkeypatch)
    signature = b58encode(b"\\x03" * 64)
    item.verify_network = AsyncMock(return_value={"verified": True})
    item._rpc = AsyncMock(return_value={
        "slot": 123,
        "blockTime": 1700000000,
        "meta": {
            "err": None,
            "fee": 5000,
            "innerInstructions": [],
            "preBalances": [],
            "postBalances": [],
        },
        "transaction": {
            "message": {
                "instructions": [{
                    "program": "system",
                    "parsed": {
                        "type": "transfer",
                        "info": {
                            "source": "11111111111111111111111111111111",
                            "destination": "Vote111111111111111111111111111111111111111",
                            "lamports": 2000000000,
                        },
                    },
                }],
            },
        },
    })
    result = await item.get_transaction(signature)
    assert result["status"] == "confirmed"
    assert result["slot"] == 123
    assert str(result["fee"]) == "0.000005"
    assert str(result["native_transfers"][0]["amount"]) == "2"
