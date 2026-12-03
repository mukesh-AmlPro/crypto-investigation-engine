import pytest
from unittest.mock import AsyncMock

from app.blockchain.adapters.evm import EVMNetworkAdapter
from app.blockchain.evm_indexer import EVMIndexStore, EVMIndexer


def adapter(monkeypatch):
    monkeypatch.setenv("BNB_SMART_CHAIN_RPC_URL", "http://127.0.0.1:8545")
    item = EVMNetworkAdapter("bnb-smart-chain")
    item.verify_chain = AsyncMock(return_value={"verified": True})
    return item


def make_block(number, block_hash, parent_hash, transactions):
    return {
        "number": hex(number),
        "hash": block_hash,
        "parentHash": parent_hash,
        "timestamp": hex(1700000000 + number),
        "transactions": transactions,
    }


@pytest.mark.asyncio
async def test_indexer_persists_and_queries_wallet_native_activity(monkeypatch, tmp_path):
    item = adapter(monkeypatch)
    address = "0x" + "a" * 40
    other = "0x" + "b" * 40
    blocks = [
        make_block(100, "0xblock100", "0xblock99", [{
            "hash": "0x" + "1" * 64, "from": other, "to": address,
            "value": "0xde0b6b3a7640000", "transactionIndex": "0x0",
        }]),
        make_block(101, "0xblock101", "0xblock100", [{
            "hash": "0x" + "2" * 64, "from": address, "to": other,
            "value": "0x1bc16d674ec80000", "transactionIndex": "0x0",
        }]),
    ]
    item._rpc = AsyncMock(side_effect=blocks)
    store = EVMIndexStore(str(tmp_path / "index.sqlite3"))

    result = await EVMIndexer(item, store).index_range(100, 101)
    activity = store.address_activity("bnb-smart-chain", address, 50, 0)

    assert result["indexed_blocks"] == 2
    assert result["stored_native_transfers"] == 2
    assert activity["total"] == 2
    assert activity["transfers"][0]["direction"] == "outgoing"
    assert str(activity["transfers"][0]["amount"]) == "2"
    assert activity["transfers"][1]["direction"] == "incoming"
    assert store.status("bnb-smart-chain")["last_indexed_block"] == 101


def test_index_store_replaces_orphaned_blocks_on_reorg(tmp_path):
    store = EVMIndexStore(str(tmp_path / "index.sqlite3"))
    original = make_block(10, "0xold10", "0xparent", [])
    following = make_block(11, "0xold11", "0xold10", [])
    store.apply_block("ethereum", original, [])
    store.apply_block("ethereum", following, [])

    replacement = make_block(10, "0xnew10", "0xparent", [])
    result = store.apply_block("ethereum", replacement, [])

    status = store.status("ethereum")
    assert result["reorg_detected"] is True
    assert status["indexed_blocks"] == 1
    assert status["last_indexed_block"] == 10


@pytest.mark.asyncio
async def test_indexer_rejects_ranges_over_limit(monkeypatch, tmp_path):
    item = adapter(monkeypatch)
    store = EVMIndexStore(str(tmp_path / "index.sqlite3"))
    with pytest.raises(ValueError, match="cannot exceed"):
        await EVMIndexer(item, store).index_range(0, 100)
