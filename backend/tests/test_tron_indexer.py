import hashlib
from unittest.mock import AsyncMock

import pytest

from app.blockchain.adapters.tron import TronAdapter, _base58_encode
from app.blockchain.tron_indexer import TronIndexStore, TronIndexer


def address(byte: str) -> str:
    payload = bytes.fromhex("41" + byte * 20)
    checksum = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    return _base58_encode(payload + checksum)


def make_block(number, block_hash, parent_hash, transactions=None):
    return {
        "blockID": block_hash,
        "block_header": {"raw_data": {
            "number": number, "timestamp": 1760000000000 + number,
            "parentHash": parent_hash,
        }},
        "transactions": transactions or [],
    }


def native_tx(tx_hash, sender, recipient, amount):
    return {
        "txID": tx_hash,
        "raw_data": {"contract": [{
            "type": "TransferContract",
            "parameter": {"value": {
                "owner_address": "41" + bytes.fromhex(_payload(sender)).hex(),
                "to_address": "41" + bytes.fromhex(_payload(recipient)).hex(),
                "amount": amount,
            }},
        }]},
        "ret": [{"contractRet": "SUCCESS"}],
    }


def _payload(base58_address):
    from app.blockchain.adapters.tron import _base58_decode
    return _base58_decode(base58_address)[:-4].hex()[2:]


def topic(address_value):
    return "0" * 24 + _payload(address_value)


@pytest.mark.asyncio
async def test_indexer_persists_native_and_trc20_wallet_activity(tmp_path):
    wallet, sender, recipient, contract = (
        address("11"), address("22"), address("33"), address("44")
    )
    tx_hash = "a" * 64
    token_hash = "b" * 64
    block = make_block(100, "block100", "block99", [
        native_tx(tx_hash, sender, wallet, 2500000),
        {"txID": token_hash, "raw_data": {"contract": []}, "ret": []},
    ])
    adapter = object.__new__(TronAdapter)

    async def fake_api(endpoint, payload=None):
        if endpoint == "wallet/getblockbynum":
            return block
        if endpoint == "wallet/gettransactioninfobyid":
            if payload["value"] == token_hash:
                return {
                    "blockNumber": 100,
                    "log": [{
                        "address": "41" + _payload(contract),
                        "topics": [
                            "ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
                            topic(sender), topic(recipient),
                        ],
                        "data": "0x" + format(1234567, "064x"),
                    }],
                }
            return {"blockNumber": 100, "log": []}
        raise AssertionError(endpoint)

    adapter._api = AsyncMock(side_effect=fake_api)
    store = TronIndexStore(str(tmp_path / "tron.sqlite3"))
    result = await TronIndexer(adapter, store).index_range(100, 100)
    activity = store.wallet_activity(wallet, 10, 0)

    assert result["indexed_blocks"] == 1
    assert result["stored_transactions"] == 2
    assert result["stored_native_transfers"] == 1
    assert result["stored_trc20_transfers"] == 1
    assert activity["total"] == 1
    assert activity["activities"][0]["activity_type"] == "native"
    assert str(activity["activities"][0]["amount"]) == "2.5"

    token_activity = store.wallet_activity(recipient, 10, 0)
    assert token_activity["activities"][0]["raw_amount"] == "1234567"
    assert token_activity["activities"][0]["amount"] is None
    assert token_activity["activities"][0]["contract_address"] == contract

    dataset = store.token_flow_dataset(contract, limit=10)
    assert dataset["total_transactions"] == 1
    assert dataset["scanned_transactions"] == 1
    assert dataset["truncated"] is False
    transfer = dataset["transactions"][0]["token_transfers"][0]
    assert transfer["raw_amount"] == "1234567"
    assert transfer["decimals"] is None
    assert transfer["from_address"] == sender
    assert transfer["to_address"] == recipient


def test_store_retries_are_idempotent_and_reorg_removes_orphaned_rows(tmp_path):
    store = TronIndexStore(str(tmp_path / "reorg.sqlite3"))
    block1 = make_block(1, "old1", "genesis")
    block2 = make_block(2, "old2", "old1")
    store.apply_block(block1, [], [])
    store.apply_block(block2, [], [])
    # Reapplying the same block does not duplicate the stored block.
    store.apply_block(block2, [], [])
    assert store.status()["indexed_blocks"] == 2

    replacement = make_block(2, "new2", "new1")
    result = store.apply_block(replacement, [], [])
    status = store.status()
    assert result["reorg_detected"] is True
    assert status["indexed_blocks"] == 1
    assert status["last_indexed_block"] is None
    assert status["block_gaps"] == [[1, 1]]
    assert status["chain_contiguous"] is False


@pytest.mark.asyncio
async def test_index_next_resumes_and_respects_confirmations(monkeypatch, tmp_path):
    adapter = object.__new__(TronAdapter)
    blocks = {
        n: make_block(n, f"block{n}", f"block{n-1}")
        for n in range(10, 14)
    }

    async def fake_api(endpoint, payload=None):
        if endpoint == "wallet/getnowblock":
            return {"block_header": {"raw_data": {"number": 13}}}
        if endpoint == "wallet/getblockbynum":
            return blocks[payload["num"]]
        raise AssertionError(endpoint)

    adapter._api = AsyncMock(side_effect=fake_api)
    store = TronIndexStore(str(tmp_path / "resume.sqlite3"))
    indexer = TronIndexer(adapter, store)

    first = await indexer.index_next(start_block=10, batch_size=2, confirmations=1)
    second = await indexer.index_next(batch_size=2, confirmations=1)
    third = await indexer.index_next(batch_size=2, confirmations=1)

    assert first["requested_from_block"] == 10
    assert first["requested_to_block"] == 11
    assert second["requested_from_block"] == 12
    assert second["requested_to_block"] == 12
    assert third["status"] == "up_to_date"
    assert store.status()["last_indexed_block"] == 12


@pytest.mark.asyncio
async def test_indexer_rejects_ranges_over_limit(tmp_path):
    adapter = object.__new__(TronAdapter)
    store = TronIndexStore(str(tmp_path / "limit.sqlite3"))
    with pytest.raises(ValueError, match="cannot exceed"):
        await TronIndexer(adapter, store).index_range(0, 100)



def test_reorg_removes_orphaned_tron_wallet_activity_and_keeps_replacement(tmp_path):
    store = TronIndexStore(str(tmp_path / "tron-reorg.sqlite3"))
    wallet, sender = address("11"), address("22")

    def tx(tx_hash, number):
        return {"tx_hash": tx_hash, "transaction_index": 0, "contract_count": 1, "result": "SUCCESS"}

    def activity(tx_hash, number):
        return {
            "tx_hash": tx_hash, "activity_type": "native", "event_index": 0,
            "transaction_index": 0, "timestamp": 1760000000000 + number,
            "from_address": sender, "to_address": wallet, "raw_amount": str(number),
            "decimals": 6, "asset": "TRX", "contract_address": None,
        }

    block1 = make_block(1, "block1", "genesis")
    block2 = make_block(2, "old2", "block1")
    store.apply_block(block1, [tx("a" * 64, 1)], [activity("a" * 64, 1)])
    store.apply_block(block2, [tx("b" * 64, 2)], [activity("b" * 64, 2)])

    replacement = make_block(2, "new2", "block1")
    result = store.apply_block(replacement, [tx("c" * 64, 2)], [activity("c" * 64, 2)])

    rows = store.wallet_activity(wallet, 10, 0)["activities"]
    assert result["reorg_detected"] is True
    assert {item["tx_hash"] for item in rows} == {"a" * 64, "c" * 64}
    assert "b" * 64 not in {item["tx_hash"] for item in rows}
    canonical = next(item for item in rows if item["tx_hash"] == "c" * 64)
    assert canonical["block_hash"] == "new2"
    assert canonical["block_number"] == 2
