import pytest
from unittest.mock import AsyncMock

from app.blockchain.adapters.evm import EVMNetworkAdapter
from app.blockchain.evm_indexer import EVMIndexStore, EVMIndexer
from app.blockchain.adapters.ethereum import TRANSFER_EVENT_TOPIC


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
    async def fake_rpc(method, params=None):
        if method == "eth_getBlockByNumber":
            return blocks.pop(0)
        if method == "eth_getTransactionReceipt":
            return {
                "transactionHash": params[0],
                "status": "0x1",
                "gasUsed": "0x5208",
                "effectiveGasPrice": "0x3b9aca00",
                "cumulativeGasUsed": "0x5208",
                "contractAddress": None,
                "logs": [],
            }
        raise AssertionError(f"Unexpected RPC method: {method}")

    item._rpc = AsyncMock(side_effect=fake_rpc)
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

@pytest.mark.asyncio
async def test_indexer_persists_receipts_and_erc20_wallet_activity(monkeypatch, tmp_path):
    item = adapter(monkeypatch)
    sender = "0x" + "a" * 40
    receiver = "0x" + "b" * 40
    contract = "0x" + "c" * 40
    tx_hash = "0x" + "4" * 64
    topic_from = "0x" + ("0" * 24) + sender[2:]
    topic_to = "0x" + ("0" * 24) + receiver[2:]
    block = make_block(200, "0xblock200", "0xblock199", [{
        "hash": tx_hash, "from": sender, "to": receiver,
        "value": "0x0", "transactionIndex": "0x0",
        "nonce": "0x1", "gas": "0x5208", "gasPrice": "0x3b9aca00",
        "input": "0x",
    }])

    async def fake_rpc(method, params=None):
        if method == "eth_getBlockByNumber":
            return block
        if method == "eth_getTransactionReceipt":
            return {
                "transactionHash": tx_hash,
                "status": "0x1",
                "gasUsed": "0x5208",
                "effectiveGasPrice": "0x3b9aca00",
                "cumulativeGasUsed": "0x5208",
                "contractAddress": None,
                "logs": [{
                    "address": contract,
                    "topics": [TRANSFER_EVENT_TOPIC, topic_from, topic_to],
                    "data": "0x" + format(2500000, "064x"),
                    "logIndex": "0x2",
                    "blockNumber": "0xc8",
                }],
            }
        raise AssertionError(f"Unexpected RPC method: {method}")

    item._rpc = AsyncMock(side_effect=fake_rpc)
    store = EVMIndexStore(str(tmp_path / "receipts.sqlite3"))
    indexer = EVMIndexer(item, store)

    result = await indexer.index_range(200, 200)
    repeated = await indexer.index_range(200, 200)
    details = store.transaction_details("bnb-smart-chain", tx_hash)
    activity = store.wallet_activity("bnb-smart-chain", sender, 20, 0)

    assert result["stored_transactions"] == 1
    assert result["stored_receipts"] == 1
    assert result["stored_erc20_transfers"] == 1
    assert repeated["status"]["transaction_count"] == 1
    assert repeated["status"]["receipt_count"] == 1
    assert repeated["status"]["token_transfer_count"] == 1
    assert details["receipt_status"] == 1
    assert details["gas_used"] == "0x5208"
    assert activity["total"] == 1
    assert activity["activities"][0]["activity_type"] == "erc20"
    assert activity["activities"][0]["contract_address"] == contract
    assert activity["activities"][0]["direction"] == "outgoing"


def test_reorg_rolls_back_transactions_receipts_and_token_events(tmp_path):
    store = EVMIndexStore(str(tmp_path / "reorg.sqlite3"))
    address = "0x" + "a" * 40
    other = "0x" + "b" * 40
    contract = "0x" + "c" * 40
    tx_hash = "0x" + "5" * 64
    block = make_block(30, "0xold30", "0xparent", [])
    store.apply_block("ethereum", block, [{
        "tx_hash": tx_hash, "transaction_index": 0,
        "from_address": address, "to_address": other,
        "raw_value_wei": "1",
    }], [{
        "tx_hash": tx_hash, "status": 1, "gas_used": "0x1",
        "effective_gas_price_wei": "0x1", "logs_count": 1,
    }], [{
        "tx_hash": tx_hash, "transaction_index": 0,
        "from_address": address, "to_address": other, "raw_amount_wei": "1",
    }], [{
        "tx_hash": tx_hash, "event_index": 0, "transaction_index": 0,
        "contract_address": contract, "from_address": address,
        "to_address": other, "raw_amount": "10",
    }])

    replacement = make_block(30, "0xnew30", "0xparent", [])
    store.apply_block("ethereum", replacement, [], [], [], [])

    status = store.status("ethereum")
    assert status["transaction_count"] == 0
    assert status["receipt_count"] == 0
    assert status["native_transfer_count"] == 0
    assert status["token_transfer_count"] == 0



@pytest.mark.asyncio
async def test_index_next_resumes_from_contiguous_checkpoint_and_honors_confirmations(monkeypatch, tmp_path):
    item = adapter(monkeypatch)
    blocks = {}
    for number in range(300, 304):
        parent = f"0xblock{number - 1}"
        blocks[number] = make_block(number, f"0xblock{number}", parent, [])

    async def fake_rpc(method, params=None):
        if method == "eth_blockNumber":
            return "0x131"  # 305; with 2 confirmations, safe tip is 303.
        if method == "eth_getBlockByNumber":
            return blocks[int(params[0], 16)]
        raise AssertionError(f"Unexpected RPC method: {method}")

    item._rpc = AsyncMock(side_effect=fake_rpc)
    store = EVMIndexStore(str(tmp_path / "incremental.sqlite3"))
    indexer = EVMIndexer(item, store)

    first = await indexer.index_next(start_block=300, batch_size=2, confirmations=2)
    second = await indexer.index_next(batch_size=2, confirmations=2)
    third = await indexer.index_next(batch_size=2, confirmations=2)

    assert first["requested_from_block"] == 300
    assert first["requested_to_block"] == 301
    assert second["requested_from_block"] == 302
    assert second["requested_to_block"] == 303
    assert third["status"] == "up_to_date"
    assert store.status("bnb-smart-chain")["last_indexed_block"] == 303


def test_reorg_rewinds_contiguous_checkpoint_to_first_gap(tmp_path):
    store = EVMIndexStore(str(tmp_path / "checkpoint-reorg.sqlite3"))
    store.apply_block("ethereum", make_block(1, "0xone", "0xzero", []), [])
    store.apply_block("ethereum", make_block(2, "0xtwo", "0xone", []), [])
    store.apply_block("ethereum", make_block(3, "0xthree", "0xtwo", []), [])

    # The replacement block's parent differs, so the old parent block is orphaned.
    store.apply_block("ethereum", make_block(3, "0xthree-new", "0xtwo-new", []), [])

    status = store.status("ethereum")
    assert status["last_indexed_block"] == 1
    assert status["last_stored_block"] == 3
    assert status["block_gaps"] == [[2, 2]]
    assert status["chain_contiguous"] is False



@pytest.mark.asyncio
async def test_index_next_recovers_persisted_start_after_reorg_removes_anchor(monkeypatch, tmp_path):
    item = adapter(monkeypatch)
    store = EVMIndexStore(str(tmp_path / "reorg-resume.sqlite3"))
    store.apply_block("bnb-smart-chain", make_block(10, "0xold10", "0xparent", []), [])
    store.apply_block("bnb-smart-chain", make_block(11, "0xold11", "0xold10", []), [])
    store.apply_block("bnb-smart-chain", make_block(11, "0xnew11", "0xnew10", []), [])

    before = store.status("bnb-smart-chain")
    assert before["start_block"] == 10
    assert before["last_indexed_block"] is None

    blocks = {
        10: make_block(10, "0xnew10", "0xparent", []),
        11: make_block(11, "0xnew11", "0xnew10", []),
    }

    async def fake_rpc(method, params=None):
        if method == "eth_blockNumber":
            return "0x14"
        if method == "eth_getBlockByNumber":
            return blocks[int(params[0], 16)]
        raise AssertionError(f"Unexpected RPC method: {method}")

    item._rpc = AsyncMock(side_effect=fake_rpc)
    result = await EVMIndexer(item, store).index_next(batch_size=2, confirmations=0)

    assert result["requested_from_block"] == 10
    assert result["requested_to_block"] == 11
    assert result["status"]["last_indexed_block"] == 11
    assert result["status"]["chain_contiguous"] is True



def test_reorg_replaces_orphaned_native_activity_with_canonical_transfer(tmp_path):
    store = EVMIndexStore(str(tmp_path / "index.sqlite3"))
    wallet = "0x" + "a" * 40
    sender = "0x" + "b" * 40

    def native(tx_hash, block_hash, number):
        return {
            "tx_hash": tx_hash,
            "transaction_index": 0,
            "from_address": sender,
            "to_address": wallet,
            "raw_amount_wei": str(number * 100),
        }

    store.apply_block("ethereum", make_block(10, "0xold10", "0xparent", []), [],
                      native_transfers=[native("0x" + "1" * 64, "0xold10", 10)])
    store.apply_block("ethereum", make_block(11, "0xold11", "0xold10", []), [],
                      native_transfers=[native("0x" + "2" * 64, "0xold11", 11)])

    result = store.apply_block(
        "ethereum", make_block(10, "0xnew10", "0xparent", []), [],
        native_transfers=[native("0x" + "3" * 64, "0xnew10", 12)],
    )

    activity = store.address_activity("ethereum", wallet, 10, 0)
    assert result["reorg_detected"] is True
    assert activity["total"] == 1
    assert [item["tx_hash"] for item in activity["transfers"]] == ["0x" + "3" * 64]
    assert activity["transfers"][0]["block_hash"] == "0xnew10"
    assert activity["transfers"][0]["block_number"] == 10
