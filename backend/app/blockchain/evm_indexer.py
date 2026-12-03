"""Persistent, bounded EVM block/transaction/receipt and wallet-activity index.

SQLite is intended for a single backend instance on durable storage. Use a shared
server database before horizontal scaling. This index covers direct native transfers
and ERC-20 Transfer logs; it does not index internal execution traces.
"""
import os
import re
import sqlite3
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.blockchain.adapters.evm import (
    EVMNetworkAdapter,
    MAX_NATIVE_HISTORY_BLOCK_RANGE,
    MAX_NATIVE_HISTORY_TRANSACTIONS,
    WEI_PER_NATIVE,
)
from app.blockchain.adapters.ethereum import TRANSFER_EVENT_TOPIC


MAX_RECEIPTS_PER_INDEX_REQUEST = 1000
MAX_TOKEN_EVENTS_PER_INDEX_REQUEST = 5000
TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
WORD_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")


def _quantity(value: Any, field: str) -> int:
    return EVMNetworkAdapter._quantity(value, field)


def _optional_quantity(value: Any, field: str) -> int | None:
    return _quantity(value, field) if isinstance(value, str) else None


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
                CREATE TABLE IF NOT EXISTS evm_transactions (
                    network_id TEXT NOT NULL,
                    tx_hash TEXT NOT NULL,
                    block_number INTEGER NOT NULL,
                    transaction_index INTEGER NOT NULL,
                    from_address TEXT,
                    to_address TEXT,
                    raw_value_wei TEXT NOT NULL,
                    nonce TEXT,
                    gas_limit TEXT,
                    gas_price_wei TEXT,
                    input_data TEXT,
                    PRIMARY KEY (network_id, tx_hash),
                    FOREIGN KEY (network_id, block_number)
                        REFERENCES evm_blocks(network_id, block_number) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_evm_tx_from
                    ON evm_transactions(network_id, from_address, block_number);
                CREATE INDEX IF NOT EXISTS idx_evm_tx_to
                    ON evm_transactions(network_id, to_address, block_number);
                CREATE TABLE IF NOT EXISTS evm_receipts (
                    network_id TEXT NOT NULL,
                    tx_hash TEXT NOT NULL,
                    status INTEGER,
                    gas_used TEXT,
                    effective_gas_price_wei TEXT,
                    cumulative_gas_used TEXT,
                    contract_address TEXT,
                    logs_count INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (network_id, tx_hash),
                    FOREIGN KEY (network_id, tx_hash)
                        REFERENCES evm_transactions(network_id, tx_hash) ON DELETE CASCADE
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
                CREATE TABLE IF NOT EXISTS evm_token_transfers (
                    network_id TEXT NOT NULL,
                    tx_hash TEXT NOT NULL,
                    event_index INTEGER NOT NULL,
                    block_number INTEGER NOT NULL,
                    transaction_index INTEGER NOT NULL,
                    block_hash TEXT NOT NULL,
                    timestamp INTEGER,
                    contract_address TEXT NOT NULL,
                    from_address TEXT NOT NULL,
                    to_address TEXT NOT NULL,
                    raw_amount TEXT NOT NULL,
                    decimals INTEGER,
                    symbol TEXT,
                    PRIMARY KEY (network_id, tx_hash, event_index),
                    FOREIGN KEY (network_id, tx_hash)
                        REFERENCES evm_transactions(network_id, tx_hash) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_evm_token_from
                    ON evm_token_transfers(network_id, from_address, block_number);
                CREATE INDEX IF NOT EXISTS idx_evm_token_to
                    ON evm_token_transfers(network_id, to_address, block_number);
                CREATE TABLE IF NOT EXISTS evm_index_state (
                    network_id TEXT PRIMARY KEY,
                    last_indexed_block INTEGER NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)
            state_columns = {
                row["name"] for row in db.execute("PRAGMA table_info(evm_index_state)").fetchall()
            }
            if "start_block" not in state_columns:
                db.execute("ALTER TABLE evm_index_state ADD COLUMN start_block INTEGER")
            db.execute(
                """UPDATE evm_index_state
                   SET start_block = (
                       SELECT MIN(block_number) FROM evm_blocks
                       WHERE evm_blocks.network_id = evm_index_state.network_id
                   )
                   WHERE start_block IS NULL"""
            )

    def apply_block(
        self,
        network_id: str,
        block: dict,
        transactions: list[dict] | None = None,
        receipts: list[dict] | None = None,
        native_transfers: list[dict] | None = None,
        token_transfers: list[dict] | None = None,
    ) -> dict:
        number = _quantity(block.get("number"), "block.number")
        block_hash = block.get("hash")
        if not isinstance(block_hash, str) or not block_hash:
            raise ValueError("Block hash is missing")
        parent_hash = block.get("parentHash")
        timestamp = _quantity(block.get("timestamp", "0x0"), "block.timestamp")
        transactions = transactions or []
        receipts = receipts or []
        native_transfers = native_transfers or []
        token_transfers = token_transfers or []

        with self._connection() as db:
            previous = db.execute(
                "SELECT block_hash FROM evm_blocks WHERE network_id=? AND block_number=?",
                (network_id, number - 1),
            ).fetchone()
            existing = db.execute(
                "SELECT block_hash FROM evm_blocks WHERE network_id=? AND block_number=?",
                (network_id, number),
            ).fetchone()
            hash_changed = bool(existing and existing["block_hash"].lower() != block_hash.lower())
            parent_changed = bool(
                previous and isinstance(parent_hash, str)
                and previous["block_hash"].lower() != parent_hash.lower()
            )
            reorg = hash_changed or parent_changed
            rollback_from = None
            if reorg:
                # If the parent differs, the parent itself is the first known orphan.
                rollback_from = number if hash_changed and not parent_changed else number - 1
                db.execute(
                    "DELETE FROM evm_blocks WHERE network_id=? AND block_number>=?",
                    (network_id, rollback_from),
                )

            # Rebuild this block's child rows atomically on every pass. This makes
            # retries idempotent and removes stale partial rows from interrupted runs.
            db.execute(
                "DELETE FROM evm_native_transfers WHERE network_id=? AND block_number=?",
                (network_id, number),
            )
            db.execute(
                "DELETE FROM evm_transactions WHERE network_id=? AND block_number=?",
                (network_id, number),
            )
            db.execute(
                "INSERT INTO evm_blocks "
                "(network_id, block_number, block_hash, parent_hash, timestamp) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(network_id, block_number) DO UPDATE SET "
                "block_hash=excluded.block_hash, parent_hash=excluded.parent_hash, timestamp=excluded.timestamp",
                (network_id, number, block_hash, parent_hash, timestamp),
            )
            for tx in transactions:
                db.execute(
                    """INSERT INTO evm_transactions
                    (network_id, tx_hash, block_number, transaction_index, from_address, to_address,
                     raw_value_wei, nonce, gas_limit, gas_price_wei, input_data)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(network_id, tx_hash) DO UPDATE SET
                    block_number=excluded.block_number, transaction_index=excluded.transaction_index,
                    from_address=excluded.from_address, to_address=excluded.to_address,
                    raw_value_wei=excluded.raw_value_wei, nonce=excluded.nonce,
                    gas_limit=excluded.gas_limit, gas_price_wei=excluded.gas_price_wei,
                    input_data=excluded.input_data""",
                    (
                        network_id, tx["tx_hash"].lower(), number, tx["transaction_index"],
                        tx.get("from_address").lower() if isinstance(tx.get("from_address"), str) else None,
                        tx.get("to_address").lower() if isinstance(tx.get("to_address"), str) else None,
                        tx["raw_value_wei"], tx.get("nonce"), tx.get("gas_limit"),
                        tx.get("gas_price_wei"), tx.get("input_data"),
                    ),
                )
            for receipt in receipts:
                db.execute(
                    """INSERT INTO evm_receipts
                    (network_id, tx_hash, status, gas_used, effective_gas_price_wei,
                     cumulative_gas_used, contract_address, logs_count)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(network_id, tx_hash) DO UPDATE SET
                    status=excluded.status, gas_used=excluded.gas_used,
                    effective_gas_price_wei=excluded.effective_gas_price_wei,
                    cumulative_gas_used=excluded.cumulative_gas_used,
                    contract_address=excluded.contract_address, logs_count=excluded.logs_count""",
                    (
                        network_id, receipt["tx_hash"].lower(), receipt.get("status"),
                        receipt.get("gas_used"), receipt.get("effective_gas_price_wei"),
                        receipt.get("cumulative_gas_used"), receipt.get("contract_address"),
                        receipt.get("logs_count", 0),
                    ),
                )
            for item in native_transfers:
                db.execute(
                    """INSERT INTO evm_native_transfers
                    (network_id, tx_hash, block_number, transaction_index, block_hash,
                     timestamp, from_address, to_address, raw_amount_wei)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(network_id, tx_hash) DO UPDATE SET
                    block_number=excluded.block_number, transaction_index=excluded.transaction_index,
                    block_hash=excluded.block_hash, timestamp=excluded.timestamp,
                    from_address=excluded.from_address, to_address=excluded.to_address,
                    raw_amount_wei=excluded.raw_amount_wei""",
                    (
                        network_id, item["tx_hash"].lower(), number, item["transaction_index"],
                        block_hash, timestamp, item["from_address"].lower(),
                        item["to_address"].lower(), item["raw_amount_wei"],
                    ),
                )
            for item in token_transfers:
                db.execute(
                    """INSERT INTO evm_token_transfers
                    (network_id, tx_hash, event_index, block_number, transaction_index,
                     block_hash, timestamp, contract_address, from_address, to_address,
                     raw_amount, decimals, symbol)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(network_id, tx_hash, event_index) DO UPDATE SET
                    block_number=excluded.block_number, transaction_index=excluded.transaction_index,
                    block_hash=excluded.block_hash, timestamp=excluded.timestamp,
                    contract_address=excluded.contract_address, from_address=excluded.from_address,
                    to_address=excluded.to_address, raw_amount=excluded.raw_amount,
                    decimals=excluded.decimals, symbol=excluded.symbol""",
                    (
                        network_id, item["tx_hash"].lower(), item["event_index"], number,
                        item["transaction_index"], block_hash, timestamp,
                        item["contract_address"].lower(), item["from_address"].lower(),
                        item["to_address"].lower(), item["raw_amount"],
                        item.get("decimals"), item.get("symbol"),
                    ),
                )
            # Advance only from the saved contiguous checkpoint; this avoids loading
            # every indexed block on each write and lets a reorg rewind the cursor.
            state_row = db.execute(
                "SELECT last_indexed_block, start_block FROM evm_index_state WHERE network_id=?",
                (network_id,),
            ).fetchone()
            start_checkpoint = (
                min(state_row["start_block"], number)
                if state_row and state_row["start_block"] is not None
                else number
            )
            if state_row and state_row["start_block"] is not None:
                contiguous_tip = state_row["last_indexed_block"]
            else:
                contiguous_tip = start_checkpoint - 1
            if number < (state_row["start_block"] if state_row and state_row["start_block"] is not None else number):
                contiguous_tip = start_checkpoint - 1
            if rollback_from is not None:
                contiguous_tip = min(contiguous_tip, rollback_from - 1)
            # Fill any previously stored blocks immediately following the checkpoint.
            while True:
                next_number = contiguous_tip + 1
                next_row = db.execute(
                    "SELECT block_hash, parent_hash FROM evm_blocks "
                    "WHERE network_id=? AND block_number=?",
                    (network_id, next_number),
                ).fetchone()
                if next_row is None:
                    break
                if contiguous_tip >= start_checkpoint:
                    prior_row = db.execute(
                        "SELECT block_hash FROM evm_blocks WHERE network_id=? AND block_number=?",
                        (network_id, contiguous_tip),
                    ).fetchone()
                    if (
                        next_row["parent_hash"] and prior_row
                        and next_row["parent_hash"].lower() != prior_row["block_hash"].lower()
                    ):
                        break
                contiguous_tip = next_number
            db.execute(
                """INSERT INTO evm_index_state(network_id, last_indexed_block, start_block)
                VALUES (?, ?, ?) ON CONFLICT(network_id) DO UPDATE SET
                last_indexed_block=excluded.last_indexed_block,
                start_block=excluded.start_block,
                updated_at=CURRENT_TIMESTAMP""",
                (network_id, contiguous_tip, start_checkpoint),
            )
        return {"block_number": number, "block_hash": block_hash, "reorg_detected": reorg}

    def status(self, network_id: str) -> dict:
        with self._connection() as db:
            row = db.execute(
                "SELECT MIN(block_number) AS first_block, MAX(block_number) AS last_block, COUNT(*) AS indexed_blocks "
                "FROM evm_blocks WHERE network_id=?",
                (network_id,),
            ).fetchone()
            counts = {}
            for table in ("evm_transactions", "evm_receipts", "evm_native_transfers", "evm_token_transfers"):
                counts[table] = db.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE network_id=?", (network_id,)
                ).fetchone()[0]
            diagnostics = db.execute(
                """WITH ordered AS (
                    SELECT block_number, block_hash, parent_hash,
                           LAG(block_number) OVER (ORDER BY block_number) AS previous_number,
                           LAG(block_hash) OVER (ORDER BY block_number) AS previous_hash
                    FROM evm_blocks WHERE network_id=?
                )
                SELECT block_number, previous_number, previous_hash, parent_hash
                FROM ordered
                WHERE (previous_number IS NOT NULL AND block_number != previous_number + 1)
                   OR (parent_hash IS NOT NULL AND previous_hash IS NOT NULL
                       AND LOWER(parent_hash) != LOWER(previous_hash))
                ORDER BY block_number LIMIT 100""",
                (network_id,),
            ).fetchall()
            issue_count = db.execute(
                """WITH ordered AS (
                    SELECT block_number, block_hash, parent_hash,
                           LAG(block_number) OVER (ORDER BY block_number) AS previous_number,
                           LAG(block_hash) OVER (ORDER BY block_number) AS previous_hash
                    FROM evm_blocks WHERE network_id=?
                )
                SELECT COUNT(*) FROM ordered
                WHERE (previous_number IS NOT NULL AND block_number != previous_number + 1)
                   OR (parent_hash IS NOT NULL AND previous_hash IS NOT NULL
                       AND LOWER(parent_hash) != LOWER(previous_hash))""",
                (network_id,),
            ).fetchone()[0]
            state = db.execute(
                "SELECT last_indexed_block, start_block, updated_at FROM evm_index_state WHERE network_id=?",
                (network_id,),
            ).fetchone()
        gaps = [
            [item["previous_number"] + 1, item["block_number"] - 1]
            for item in diagnostics
            if item["block_number"] != item["previous_number"] + 1
        ]
        broken_links = [
            item["block_number"] for item in diagnostics
            if item["parent_hash"] and item["previous_hash"]
            and item["parent_hash"].lower() != item["previous_hash"].lower()
        ]
        start_missing = bool(
            state and state["start_block"] is not None
            and row["first_block"] != state["start_block"]
        )
        return {
            "network": network_id,
            "first_indexed_block": row["first_block"],
            "start_block": state["start_block"] if state else None,
            "last_indexed_block": (
                state["last_indexed_block"]
                if state and state["start_block"] is not None
                and state["last_indexed_block"] >= state["start_block"]
                else None
            ),
            "last_stored_block": row["last_block"],
            "indexed_blocks": row["indexed_blocks"],
            "transaction_count": counts["evm_transactions"],
            "receipt_count": counts["evm_receipts"],
            "native_transfer_count": counts["evm_native_transfers"],
            "token_transfer_count": counts["evm_token_transfers"],
            "block_gaps": gaps,
            "broken_parent_links": broken_links,
            "chain_contiguous": not start_missing and issue_count == 0,
            "diagnostics_truncated": issue_count > len(diagnostics),
            "updated_at": state["updated_at"] if state else None,
            "storage": "sqlite",
        }

    def wallet_activity(self, network_id: str, address: str, limit: int, offset: int) -> dict:
        normalized = address.lower()
        with self._connection() as db:
            rows = db.execute(
                """SELECT activity_type, tx_hash, block_number, transaction_index, event_index,
                          block_hash, timestamp, from_address, to_address, raw_amount,
                          decimals, symbol, contract_address
                   FROM (
                     SELECT 'native' AS activity_type, tx_hash, block_number, transaction_index,
                            -1 AS event_index, block_hash, timestamp, from_address, to_address,
                            raw_amount_wei AS raw_amount, 18 AS decimals, NULL AS symbol,
                            NULL AS contract_address
                     FROM evm_native_transfers
                     WHERE network_id=? AND (from_address=? OR to_address=?)
                     UNION ALL
                     SELECT 'erc20' AS activity_type, tx_hash, block_number, transaction_index,
                            event_index, block_hash, timestamp, from_address, to_address,
                            raw_amount, decimals, symbol, contract_address
                     FROM evm_token_transfers
                     WHERE network_id=? AND (from_address=? OR to_address=?)
                   )
                   ORDER BY block_number DESC, transaction_index DESC, event_index DESC
                   LIMIT ? OFFSET ?""",
                (network_id, normalized, normalized, network_id, normalized, normalized, limit, offset),
            ).fetchall()
            total = db.execute(
                """SELECT
                    (SELECT COUNT(*) FROM evm_native_transfers
                     WHERE network_id=? AND (from_address=? OR to_address=?)) +
                    (SELECT COUNT(*) FROM evm_token_transfers
                     WHERE network_id=? AND (from_address=? OR to_address=?))""",
                (network_id, normalized, normalized, network_id, normalized, normalized),
            ).fetchone()[0]
        items = []
        for row in rows:
            decimals = row["decimals"]
            amount = (
                Decimal(row["raw_amount"]) / (Decimal(10) ** decimals)
                if decimals is not None else None
            )
            items.append({
                "activity_type": row["activity_type"],
                "network": network_id,
                "tx_hash": row["tx_hash"],
                "block_number": row["block_number"],
                "block_hash": row["block_hash"],
                "transaction_index": row["transaction_index"],
                "event_index": row["event_index"] if row["activity_type"] == "erc20" else None,
                "timestamp": row["timestamp"],
                "from_address": row["from_address"],
                "to_address": row["to_address"],
                "raw_amount": row["raw_amount"],
                "decimals": decimals,
                "amount": amount,
                "asset": row["symbol"] or row["contract_address"] or "native",
                "contract_address": row["contract_address"],
                "direction": "outgoing" if row["from_address"] == normalized else "incoming",
            })
        return {"network": network_id, "address": address, "total": total,
                "limit": limit, "offset": offset, "activities": items}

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

    def transaction_details(self, network_id: str, tx_hash: str) -> dict | None:
        with self._connection() as db:
            row = db.execute(
                """SELECT t.*, b.block_hash, b.timestamp, r.status AS receipt_status,
                          r.gas_used, r.effective_gas_price_wei, r.cumulative_gas_used,
                          r.contract_address, r.logs_count
                   FROM evm_transactions t
                   JOIN evm_blocks b ON b.network_id=t.network_id AND b.block_number=t.block_number
                   LEFT JOIN evm_receipts r ON r.network_id=t.network_id AND r.tx_hash=t.tx_hash
                   WHERE t.network_id=? AND t.tx_hash=?""",
                (network_id, tx_hash.lower()),
            ).fetchone()
        if row is None:
            return None
        return dict(row)


class EVMIndexer:
    def __init__(self, adapter: EVMNetworkAdapter, store: EVMIndexStore):
        self.adapter = adapter
        self.store = store

    async def index_next(
        self,
        start_block: int | None = None,
        batch_size: int = 25,
        confirmations: int = 12,
    ) -> dict:
        """Index the next safe block batch, resuming from the contiguous checkpoint."""
        if batch_size < 1 or batch_size > MAX_NATIVE_HISTORY_BLOCK_RANGE:
            raise ValueError(
                f"Batch size must be between 1 and {MAX_NATIVE_HISTORY_BLOCK_RANGE}"
            )
        if confirmations < 0 or confirmations > 10_000:
            raise ValueError("Confirmations must be between 0 and 10000")
        await self.adapter.verify_chain()
        latest = _quantity(await self.adapter._rpc("eth_blockNumber"), "blockNumber")
        safe_tip = latest - confirmations
        checkpoint_status = self.store.status(self.adapter.network_name)
        checkpoint = checkpoint_status["last_indexed_block"]
        if checkpoint is None:
            persisted_start = checkpoint_status["start_block"]
            if persisted_start is None and start_block is None:
                raise ValueError("start_block is required before the first index batch")
            if persisted_start is not None and start_block is not None and start_block != persisted_start:
                raise ValueError("start_block must match the persisted initial index height")
            next_block = persisted_start if persisted_start is not None else start_block
        else:
            next_block = checkpoint + 1
            if start_block is not None and start_block != next_block:
                raise ValueError("start_block must match the next contiguous block checkpoint")
        if next_block < 0:
            raise ValueError("Invalid start block")
        if next_block > safe_tip:
            return {
                "network": self.adapter.network_name,
                "indexed_blocks": 0,
                "next_block": next_block,
                "safe_tip": safe_tip,
                "status": "up_to_date",
                "index": self.store.status(self.adapter.network_name),
            }
        to_block = min(next_block + batch_size - 1, safe_tip)
        result = await self.index_range(next_block, to_block)
        result["safe_tip"] = safe_tip
        checkpoint_after = result["status"]["last_indexed_block"]
        result["next_block"] = (
            checkpoint_after + 1 if checkpoint_after is not None
            else result["status"]["start_block"]
        )
        return result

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
        stored_transactions = 0
        receipt_count = 0
        native_count = 0
        token_count = 0
        token_events_truncated = False
        unavailable_receipts = 0
        receipt_requests = 0
        reorgs = []
        truncated = False
        receipts_truncated = False

        for number in range(from_block, to_block + 1):
            block = await self.adapter._rpc("eth_getBlockByNumber", [hex(number), True])
            if block is None:
                continue
            if not isinstance(block, dict) or not isinstance(block.get("transactions"), list):
                raise ValueError("EVM RPC must return full block transactions")
            actual_number = _quantity(block.get("number", hex(number)), "block.number")
            if actual_number != number:
                raise ValueError("EVM RPC returned a block with an unexpected height")
            txs = block["transactions"]
            if examined + len(txs) > MAX_NATIVE_HISTORY_TRANSACTIONS:
                truncated = True
                break
            timestamp = _quantity(block.get("timestamp", "0x0"), "block.timestamp")
            block_hash = block.get("hash")
            if not isinstance(block_hash, str) or not block_hash:
                raise ValueError("EVM RPC block hash is missing")
            parent_hash = block.get("parentHash")
            if number > 0 and (not isinstance(parent_hash, str) or not parent_hash):
                raise ValueError("EVM RPC block parent hash is missing")

            normalized_txs = []
            receipts = []
            native_transfers = []
            token_transfers = []
            for tx in txs:
                examined += 1
                if not isinstance(tx, dict):
                    continue
                tx_hash = tx.get("hash")
                if not isinstance(tx_hash, str) or not TX_HASH_RE.fullmatch(tx_hash):
                    continue
                sender = tx.get("from")
                recipient = tx.get("to")
                try:
                    sender = self.adapter._validate_address(sender) if sender else None
                    recipient = self.adapter._validate_address(recipient) if recipient else None
                    raw_value = _quantity(tx.get("value", "0x0"), "transaction.value")
                    tx_index = _quantity(tx.get("transactionIndex", "0x0"), "transaction.transactionIndex")
                except (ValueError, TypeError):
                    continue
                normalized_txs.append({
                    "tx_hash": tx_hash.lower(),
                    "transaction_index": tx_index,
                    "from_address": sender,
                    "to_address": recipient,
                    "raw_value_wei": str(raw_value),
                    "nonce": tx.get("nonce"),
                    "gas_limit": tx.get("gas"),
                    "gas_price_wei": tx.get("gasPrice"),
                    "input_data": tx.get("input"),
                })
                if raw_value > 0 and sender and recipient:
                    native_transfers.append({
                        "tx_hash": tx_hash.lower(),
                        "transaction_index": tx_index,
                        "from_address": sender,
                        "to_address": recipient,
                        "raw_amount_wei": str(raw_value),
                    })

                if receipt_requests >= MAX_RECEIPTS_PER_INDEX_REQUEST:
                    receipts_truncated = True
                    continue
                receipt_requests += 1
                receipt = await self.adapter._rpc("eth_getTransactionReceipt", [tx_hash])
                if receipt is None:
                    unavailable_receipts += 1
                    continue
                if not isinstance(receipt, dict):
                    raise ValueError("EVM RPC returned a malformed transaction receipt")
                receipt_tx_hash = receipt.get("transactionHash", tx_hash)
                if not isinstance(receipt_tx_hash, str) or receipt_tx_hash.lower() != tx_hash.lower():
                    raise ValueError("EVM RPC returned a receipt for a different transaction")
                status = _optional_quantity(receipt.get("status"), "receipt.status")
                gas_used = receipt.get("gasUsed")
                effective_gas_price = receipt.get("effectiveGasPrice")
                cumulative_gas = receipt.get("cumulativeGasUsed")
                logs = receipt.get("logs") if isinstance(receipt.get("logs"), list) else []
                receipts.append({
                    "tx_hash": tx_hash.lower(),
                    "status": status,
                    "gas_used": gas_used,
                    "effective_gas_price_wei": effective_gas_price,
                    "cumulative_gas_used": cumulative_gas,
                    "contract_address": receipt.get("contractAddress"),
                    "logs_count": len(logs),
                })
                for log in logs:
                    if token_count + len(token_transfers) >= MAX_TOKEN_EVENTS_PER_INDEX_REQUEST:
                        token_events_truncated = True
                        break
                    if not isinstance(log, dict):
                        continue
                    topics = log.get("topics")
                    data = log.get("data")
                    contract = log.get("address")
                    if (
                        not isinstance(topics, list) or len(topics) < 3
                        or not isinstance(topics[0], str)
                        or topics[0].lower() != TRANSFER_EVENT_TOPIC
                        or not isinstance(data, str) or not WORD_RE.fullmatch(data)
                        or not all(isinstance(t, str) and WORD_RE.fullmatch(t) for t in topics[1:3])
                        or not isinstance(contract, str)
                    ):
                        continue
                    try:
                        contract = self.adapter._validate_address(contract)
                        from_address = self.adapter._validate_address("0x" + topics[1][-40:])
                        to_address = self.adapter._validate_address("0x" + topics[2][-40:])
                        event_index = _quantity(log.get("logIndex"), "log.logIndex")
                        if isinstance(log.get("blockNumber"), str):
                            if _quantity(log["blockNumber"], "log.blockNumber") != number:
                                continue
                    except (ValueError, TypeError):
                        continue
                    token_transfers.append({
                        "tx_hash": tx_hash.lower(),
                        "event_index": event_index,
                        "transaction_index": tx_index,
                        "contract_address": contract,
                        "from_address": from_address,
                        "to_address": to_address,
                        "raw_amount": str(int(data, 16)),
                        "decimals": None,
                        "symbol": None,
                    })

            result = self.store.apply_block(
                self.adapter.network_name,
                block,
                normalized_txs,
                receipts,
                native_transfers,
                token_transfers,
            )
            if result["reorg_detected"]:
                reorgs.append(number)
            indexed_blocks += 1
            stored_transactions += len(normalized_txs)
            receipt_count += len(receipts)
            native_count += len(native_transfers)
            token_count += len(token_transfers)

        return {
            "network": self.adapter.network_name,
            "requested_from_block": from_block,
            "requested_to_block": to_block,
            "indexed_blocks": indexed_blocks,
            "examined_transactions": examined,
            "stored_transactions": stored_transactions,
            "stored_receipts": receipt_count,
            "receipt_requests": receipt_requests,
            "receipts_unavailable": unavailable_receipts,
            "receipts_truncated": receipts_truncated,
            "stored_native_transfers": native_count,
            "stored_erc20_transfers": token_count,
            "token_events_truncated": token_events_truncated,
            "truncated": truncated,
            "reorg_blocks_replaced": reorgs,
            "status": self.store.status(self.adapter.network_name),
            "scope": "block transactions, available receipts, direct native transfers and ERC-20 Transfer logs; no internal execution traces",
        }
