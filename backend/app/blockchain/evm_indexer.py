"""Small, persistent SQLite index for bounded EVM native-coin investigations.

Use a mounted persistent volume for EVM_INDEX_DB_PATH in production. SQLite is intended
for a single backend instance; use a server database before horizontal scaling.
"""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from decimal import Decimal

from app.blockchain.adapters.evm import (
    EVMNetworkAdapter,
    MAX_NATIVE_HISTORY_BLOCK_RANGE,
    MAX_NATIVE_HISTORY_TRANSACTIONS,
    WEI_PER_NATIVE,
)


def _quantity(value: Any, field: str) -> int:
    return EVMNetworkAdapter._quantity(value, field)


class EVMIndexStore:
    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or os.getenv("EVM_INDEX_DB_PATH", "./data/amlpro_evm_index.sqlite3")
        if self.db_path != ":memory:":
            Path(self.db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connection(self):
        connection = sqlite3.connect(self.db_path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self):
        with self._connection() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS evm_blocks (
                    network_id TEXT NOT NULL,
                    block_number INTEGER NOT NULL,
                    block_hash TEXT NOT NULL,
                    parent_hash TEXT,
                    timestamp INTEGER,
                    PRIMARY KEY (network_id, block_number)
                );
                CREATE TABLE IF NOT EXISTS evm_native_transfers (
                    network_id TEXT NOT NULL,
                    tx_hash TEXT NOT NULL,
                    block_number INTEGER NOT NULL,
                    transaction_index INTEGER NOT NULL,
                    block_hash TEXT NOT NULL,
                    timestamp INTEGER,
                    from_address TEXT NOT NULL,
                    to_address TEXT NOT NULL,
                    raw_amount_wei TEXT NOT NULL,
                    PRIMARY KEY (network_id, tx_hash),
                    FOREIGN KEY (network_id, block_number)
                        REFERENCES evm_blocks(network_id, block_number) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_evm_native_from
                    ON evm_native_transfers(network_id, from_address, block_number);
                CREATE INDEX IF NOT EXISTS idx_evm_native_to
                    ON evm_native_transfers(network_id, to_address, block_number);
                CREATE TABLE IF NOT EXISTS evm_index_state (
                    network_id TEXT PRIMARY KEY,
                    last_indexed_block INTEGER NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)

    def apply_block(self, network_id: str, block: dict, transfers: list[dict]) -> dict:
        number = _quantity(block.get("number"), "block.number")
        block_hash = block.get("hash")
        if not isinstance(block_hash, str) or not block_hash:
            raise ValueError("Block hash is missing")
        parent_hash = block.get("parentHash")
        timestamp = _quantity(block.get("timestamp", "0x0"), "block.timestamp")
        with self._connection() as db:
            previous = db.execute(
                "SELECT block_hash FROM evm_blocks WHERE network_id=? AND block_number=?",
                (network_id, number - 1),
            ).fetchone()
            existing = db.execute(
                "SELECT block_hash FROM evm_blocks WHERE network_id=? AND block_number=?",
                (network_id, number),
            ).fetchone()
            reorg = bool(
                (existing and existing["block_hash"].lower() != block_hash.lower())
                or (
                    previous and isinstance(parent_hash, str)
                    and previous["block_hash"].lower() != parent_hash.lower()
                )
            )
            if reorg:
                db.execute(
                    "DELETE FROM evm_blocks WHERE network_id=? AND block_number>=?",
                    (network_id, number),
                )
                db.execute(
                    "DELETE FROM evm_index_state WHERE network_id=?",
                    (network_id,),
                )
            db.execute(
                "INSERT OR REPLACE INTO evm_blocks "
                "(network_id, block_number, block_hash, parent_hash, timestamp) VALUES (?, ?, ?, ?, ?)",
                (network_id, number, block_hash, parent_hash, timestamp),
            )
            db.execute(
                "DELETE FROM evm_native_transfers WHERE network_id=? AND block_number=?",
                (network_id, number),
            )
            for item in transfers:
                db.execute(
                    """INSERT OR REPLACE INTO evm_native_transfers
                    (network_id, tx_hash, block_number, transaction_index, block_hash,
                     timestamp, from_address, to_address, raw_amount_wei)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        network_id, item["tx_hash"], number, item["transaction_index"],
                        block_hash, timestamp, item["from_address"].lower(),
                        item["to_address"].lower(), item["raw_amount_wei"],
                    ),
                )
            db.execute(
                """INSERT INTO evm_index_state(network_id, last_indexed_block)
                VALUES (?, ?) ON CONFLICT(network_id) DO UPDATE SET
                last_indexed_block=MAX(evm_index_state.last_indexed_block, excluded.last_indexed_block),
                updated_at=CURRENT_TIMESTAMP""",
                (network_id, number),
            )
        return {"block_number": number, "block_hash": block_hash, "reorg_detected": reorg}

    def status(self, network_id: str) -> dict:
        with self._connection() as db:
            row = db.execute(
                "SELECT MIN(block_number) AS first_block, MAX(block_number) AS last_block, COUNT(*) AS indexed_blocks "
                "FROM evm_blocks WHERE network_id=?",
                (network_id,),
            ).fetchone()
            state = db.execute(
                "SELECT last_indexed_block, updated_at FROM evm_index_state WHERE network_id=?",
                (network_id,),
            ).fetchone()
        return {
            "network": network_id,
            "first_indexed_block": row["first_block"],
            "last_indexed_block": row["last_block"],
            "indexed_blocks": row["indexed_blocks"],
            "updated_at": state["updated_at"] if state else None,
            "storage": "sqlite",
        }

    def address_activity(self, network_id: str, address: str, limit: int, offset: int) -> dict:
        normalized = address.lower()
        with self._connection() as db:
            rows = db.execute(
                """SELECT * FROM evm_native_transfers
                WHERE network_id=? AND (from_address=? OR to_address=?)
                ORDER BY block_number DESC, transaction_index DESC
                LIMIT ? OFFSET ?""",
                (network_id, normalized, normalized, limit, offset),
            ).fetchall()
            total = db.execute(
                """SELECT COUNT(*) FROM evm_native_transfers
                WHERE network_id=? AND (from_address=? OR to_address=?)""",
                (network_id, normalized, normalized),
            ).fetchone()[0]
        items = []
        for row in rows:
            amount = Decimal(row["raw_amount_wei"]) / WEI_PER_NATIVE
            items.append({
                "network": network_id,
                "tx_hash": row["tx_hash"],
                "block_number": row["block_number"],
                "block_hash": row["block_hash"],
                "transaction_index": row["transaction_index"],
                "timestamp": row["timestamp"],
                "from_address": row["from_address"],
                "to_address": row["to_address"],
                "raw_amount_wei": row["raw_amount_wei"],
                "amount": amount,
                "asset": None,
                "direction": "outgoing" if row["from_address"] == normalized else "incoming",
            })
        return {"network": network_id, "address": address, "total": total,
                "limit": limit, "offset": offset, "transfers": items}


class EVMIndexer:
    def __init__(self, adapter: EVMNetworkAdapter, store: EVMIndexStore):
        self.adapter = adapter
        self.store = store

    async def index_range(self, from_block: int, to_block: int) -> dict:
        if from_block < 0 or to_block < from_block:
            raise ValueError("Invalid block range")
        if to_block - from_block + 1 > MAX_NATIVE_HISTORY_BLOCK_RANGE:
            raise ValueError(
                f"Indexing range cannot exceed {MAX_NATIVE_HISTORY_BLOCK_RANGE} blocks"
            )
        await self.adapter.verify_chain()
        indexed_blocks = 0
        examined = 0
        transfer_count = 0
        reorgs = []
        truncated = False
        for number in range(from_block, to_block + 1):
            block = await self.adapter._rpc("eth_getBlockByNumber", [hex(number), True])
            if block is None:
                continue
            if not isinstance(block, dict) or not isinstance(block.get("transactions"), list):
                raise ValueError("EVM RPC must return full block transactions")
            transactions = block["transactions"]
            if examined + len(transactions) > MAX_NATIVE_HISTORY_TRANSACTIONS:
                truncated = True
                break
            timestamp = _quantity(block.get("timestamp", "0x0"), "block.timestamp")
            transfers = []
            for tx in transactions:
                examined += 1
                if not isinstance(tx, dict) or not isinstance(tx.get("from"), str) or not isinstance(tx.get("to"), str):
                    continue
                try:
                    sender = self.adapter._validate_address(tx["from"])
                    recipient = self.adapter._validate_address(tx["to"])
                    raw_value = _quantity(tx.get("value", "0x0"), "transaction.value")
                    tx_hash = tx.get("hash")
                    tx_index = _quantity(tx.get("transactionIndex", "0x0"), "transaction.transactionIndex")
                except (ValueError, TypeError):
                    continue
                if raw_value <= 0 or not isinstance(tx_hash, str):
                    continue
                transfers.append({
                    "tx_hash": tx_hash.lower(),
                    "transaction_index": tx_index,
                    "from_address": sender,
                    "to_address": recipient,
                    "raw_amount_wei": str(raw_value),
                })
            block_to_store = {**block, "number": block.get("number", hex(number))}
            result = self.store.apply_block(self.adapter.network_name, block_to_store, transfers)
            if result["reorg_detected"]:
                reorgs.append(number)
            indexed_blocks += 1
            transfer_count += len(transfers)
        return {
            "network": self.adapter.network_name,
            "requested_from_block": from_block,
            "requested_to_block": to_block,
            "indexed_blocks": indexed_blocks,
            "examined_transactions": examined,
            "stored_native_transfers": transfer_count,
            "truncated": truncated,
            "reorg_blocks_replaced": reorgs,
            "status": self.store.status(self.adapter.network_name),
            "scope": "direct native-coin transactions only; no internal traces or token events",
        }
