"""Persistent, bounded TRON block and wallet-activity index.

SQLite is intended for one backend instance on durable storage. It indexes direct
TransferContract TRX movements and TRC-20 Transfer event logs only. It does not
index internal contract traces or infer token metadata absent from provider data.
"""
import hashlib
import os
import re
import sqlite3
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

from app.blockchain.adapters.tron import (
    SUN_PER_TRX,
    TronAdapter,
    _tron_address_from_hex,
)

MAX_TRON_INDEX_BLOCK_RANGE = 100
MAX_TRON_INDEX_TRANSACTIONS = 5000
MAX_TRON_INDEX_RECEIPTS = 1000
TRANSFER_TOPIC = "ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
TX_HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"Invalid {field}")
    try:
        result = int(value, 16) if isinstance(value, str) and value.lower().startswith('0x') else int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}") from exc
    if result < 0:
        raise ValueError(f"Invalid {field}")
    return result


def _address(value: Any) -> str | None:
    return _tron_address_from_hex(value) if isinstance(value, str) else None


class TronIndexStore:
    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or os.getenv(
            "TRON_INDEX_DB_PATH", "./data/amlpro_tron_index.sqlite3"
        )
        if self.db_path != ":memory:":
            Path(self.db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connection(self):
        db = sqlite3.connect(self.db_path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _initialize(self):
        with self._connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS tron_blocks (
                    block_number INTEGER PRIMARY KEY,
                    block_hash TEXT NOT NULL,
                    parent_hash TEXT,
                    timestamp INTEGER
                );
                CREATE TABLE IF NOT EXISTS tron_transactions (
                    tx_hash TEXT PRIMARY KEY,
                    block_number INTEGER NOT NULL,
                    transaction_index INTEGER NOT NULL,
                    contract_count INTEGER NOT NULL DEFAULT 0,
                    result TEXT,
                    FOREIGN KEY(block_number) REFERENCES tron_blocks(block_number) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_tron_tx_block
                    ON tron_transactions(block_number, transaction_index);
                CREATE TABLE IF NOT EXISTS tron_wallet_activities (
                    tx_hash TEXT NOT NULL,
                    activity_type TEXT NOT NULL,
                    event_index INTEGER NOT NULL,
                    block_number INTEGER NOT NULL,
                    transaction_index INTEGER NOT NULL,
                    block_hash TEXT NOT NULL,
                    timestamp INTEGER,
                    from_address TEXT NOT NULL,
                    to_address TEXT NOT NULL,
                    raw_amount TEXT NOT NULL,
                    decimals INTEGER,
                    asset TEXT,
                    contract_address TEXT,
                    PRIMARY KEY(tx_hash, activity_type, event_index),
                    FOREIGN KEY(tx_hash) REFERENCES tron_transactions(tx_hash) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_tron_activity_from
                    ON tron_wallet_activities(from_address, block_number);
                CREATE INDEX IF NOT EXISTS idx_tron_activity_to
                    ON tron_wallet_activities(to_address, block_number);
                CREATE TABLE IF NOT EXISTS tron_index_state (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    start_block INTEGER NOT NULL,
                    last_indexed_block INTEGER NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)

    def apply_block(self, block: dict, transactions: list[dict],
                    activities: list[dict]) -> dict:
        header = (block.get("block_header") or {}).get("raw_data") or {}
        number = _int(header.get("number"), "block number")
        block_hash = block.get("blockID")
        if not isinstance(block_hash, str) or not block_hash:
            raise ValueError("TRON block hash is missing")
        parent_hash = header.get("parentHash")
        timestamp = _int(header.get("timestamp", 0), "block timestamp")
        with self._connection() as db:
            previous = db.execute(
                "SELECT block_hash FROM tron_blocks WHERE block_number=?", (number - 1,)
            ).fetchone()
            existing = db.execute(
                "SELECT block_hash FROM tron_blocks WHERE block_number=?", (number,)
            ).fetchone()
            hash_changed = bool(existing and existing["block_hash"].lower() != block_hash.lower())
            parent_changed = bool(
                previous and isinstance(parent_hash, str)
                and previous["block_hash"].lower() != parent_hash.lower()
            )
            reorg = hash_changed or parent_changed
            rollback_from = None
            if reorg:
                rollback_from = number if hash_changed and not parent_changed else number - 1
                db.execute("DELETE FROM tron_blocks WHERE block_number>=?", (rollback_from,))
            db.execute("DELETE FROM tron_blocks WHERE block_number=?", (number,))
            db.execute(
                "INSERT INTO tron_blocks(block_number,block_hash,parent_hash,timestamp) VALUES(?,?,?,?)",
                (number, block_hash, parent_hash, timestamp),
            )
            for tx in transactions:
                db.execute(
                    """INSERT INTO tron_transactions
                    (tx_hash,block_number,transaction_index,contract_count,result)
                    VALUES(?,?,?,?,?)""",
                    (tx["tx_hash"], number, tx["transaction_index"],
                     tx["contract_count"], tx.get("result")),
                )
            for item in activities:
                db.execute(
                    """INSERT INTO tron_wallet_activities
                    (tx_hash,activity_type,event_index,block_number,transaction_index,
                     block_hash,timestamp,from_address,to_address,raw_amount,decimals,
                     asset,contract_address) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (item["tx_hash"], item["activity_type"], item["event_index"],
                     number, item["transaction_index"], block_hash, timestamp,
                     item["from_address"], item["to_address"], item["raw_amount"],
                     item.get("decimals"), item.get("asset"), item.get("contract_address")),
                )
            state = db.execute(
                "SELECT start_block,last_indexed_block FROM tron_index_state WHERE singleton=1"
            ).fetchone()
            start = min(state["start_block"], number) if state else number
            tip = state["last_indexed_block"] if state else start - 1
            if rollback_from is not None:
                tip = min(tip, rollback_from - 1)
            if number < start:
                tip = start - 1
                start = number
            while True:
                nxt = db.execute(
                    "SELECT block_hash,parent_hash FROM tron_blocks WHERE block_number=?",
                    (tip + 1,),
                ).fetchone()
                if not nxt:
                    break
                if tip >= start:
                    prior = db.execute(
                        "SELECT block_hash FROM tron_blocks WHERE block_number=?", (tip,)
                    ).fetchone()
                    if (nxt["parent_hash"] and prior and
                            nxt["parent_hash"].lower() != prior["block_hash"].lower()):
                        break
                tip += 1
            db.execute(
                """INSERT INTO tron_index_state(singleton,start_block,last_indexed_block)
                VALUES(1,?,?) ON CONFLICT(singleton) DO UPDATE SET
                start_block=excluded.start_block,last_indexed_block=excluded.last_indexed_block,
                updated_at=CURRENT_TIMESTAMP""",
                (start, tip),
            )
        return {"block_number": number, "block_hash": block_hash, "reorg_detected": reorg}

    def status(self) -> dict:
        with self._connection() as db:
            blocks = db.execute(
                "SELECT MIN(block_number) first_block,MAX(block_number) last_block,COUNT(*) count FROM tron_blocks"
            ).fetchone()
            state = db.execute(
                "SELECT start_block,last_indexed_block,updated_at FROM tron_index_state WHERE singleton=1"
            ).fetchone()
            tx_count = db.execute("SELECT COUNT(*) FROM tron_transactions").fetchone()[0]
            activity_count = db.execute("SELECT COUNT(*) FROM tron_wallet_activities").fetchone()[0]
            native_count = db.execute(
                "SELECT COUNT(*) FROM tron_wallet_activities WHERE activity_type='native'"
            ).fetchone()[0]
            token_count = db.execute(
                "SELECT COUNT(*) FROM tron_wallet_activities WHERE activity_type='trc20'"
            ).fetchone()[0]
            gaps = []
            if blocks["first_block"] is not None:
                rows = db.execute(
                    "SELECT block_number FROM tron_blocks ORDER BY block_number"
                ).fetchall()
                expected = state["start_block"] if state else rows[0]["block_number"]
                for row in rows:
                    current = row["block_number"]
                    if current > expected:
                        gaps.append([expected, current - 1])
                    expected = current + 1
        return {
            "network": "tron",
            "first_indexed_block": blocks["first_block"],
            "last_stored_block": blocks["last_block"],
            "start_block": state["start_block"] if state else None,
            "last_indexed_block": (
                state["last_indexed_block"] if state and
                state["last_indexed_block"] >= state["start_block"] else None
            ),
            "indexed_blocks": blocks["count"],
            "transaction_count": tx_count,
            "activity_count": activity_count,
            "native_transfer_count": native_count,
            "trc20_transfer_count": token_count,
            "block_gaps": gaps,
            "chain_contiguous": not gaps and bool(state),
            "updated_at": state["updated_at"] if state else None,
            "storage": "sqlite",
        }

    def wallet_activity(self, address: str, limit: int, offset: int) -> dict:
        with self._connection() as db:
            rows = db.execute(
                """SELECT * FROM tron_wallet_activities
                WHERE from_address=? OR to_address=?
                ORDER BY block_number DESC,transaction_index DESC,event_index DESC
                LIMIT ? OFFSET ?""", (address, address, limit, offset)
            ).fetchall()
            total = db.execute(
                "SELECT COUNT(*) FROM tron_wallet_activities WHERE from_address=? OR to_address=?",
                (address, address),
            ).fetchone()[0]
        items = []
        for row in rows:
            decimals = row["decimals"]
            amount = Decimal(row["raw_amount"]) / (Decimal(10) ** decimals) if decimals is not None else None
            items.append({
                "network": "tron", "activity_type": row["activity_type"],
                "tx_hash": row["tx_hash"], "block_number": row["block_number"],
                "block_hash": row["block_hash"], "timestamp": row["timestamp"],
                "transaction_index": row["transaction_index"], "event_index": row["event_index"],
                "from_address": row["from_address"], "to_address": row["to_address"],
                "raw_amount": row["raw_amount"], "decimals": decimals, "amount": amount,
                "asset": row["asset"] or row["contract_address"] or ("TRX" if row["activity_type"] == "native" else None),
                "contract_address": row["contract_address"],
                "direction": "outgoing" if row["from_address"] == address else "incoming",
            })
        return {"network": "tron", "address": address, "total": total,
                "limit": limit, "offset": offset, "activities": items}


    def token_flow_dataset(self, contract_address: str, limit: int = 5000) -> dict:
        """Return a bounded, transaction-grouped TRC-20 transfer dataset."""
        if limit < 1 or limit > 5000:
            raise ValueError("Token flow dataset limit must be between 1 and 5000")
        with self._connection() as db:
            total = db.execute(
                """SELECT COUNT(DISTINCT tx_hash) FROM tron_wallet_activities
                WHERE activity_type='trc20' AND contract_address=?""",
                (contract_address,),
            ).fetchone()[0]
            rows = db.execute(
                """WITH selected AS (
                    SELECT tx_hash, MIN(block_number) AS first_block,
                           MIN(transaction_index) AS first_tx_index
                    FROM tron_wallet_activities
                    WHERE activity_type='trc20' AND contract_address=?
                    GROUP BY tx_hash
                    ORDER BY first_block, first_tx_index, tx_hash
                    LIMIT ?
                )
                SELECT a.* FROM tron_wallet_activities a
                JOIN selected s ON s.tx_hash=a.tx_hash
                WHERE a.activity_type='trc20' AND a.contract_address=?
                ORDER BY a.block_number, a.transaction_index, a.event_index""",
                (contract_address, limit, contract_address),
            ).fetchall()
        grouped = {}
        for row in rows:
            tx_hash = row["tx_hash"]
            item = grouped.setdefault(tx_hash, {
                "network": "tron",
                "tx_hash": tx_hash,
                "block_height": row["block_number"],
                "block_hash": row["block_hash"],
                "timestamp": row["timestamp"],
                "status": "confirmed",
                "token_transfers": [],
            })
            item["token_transfers"].append({
                "contract_address": row["contract_address"],
                "from_address": row["from_address"],
                "to_address": row["to_address"],
                "raw_amount": row["raw_amount"],
                "event_index": row["event_index"],
                "decimals": row["decimals"],
                "amount": None,
                "symbol": row["asset"],
            })
        return {
            "transactions": list(grouped.values()),
            "total_transactions": total,
            "scanned_transactions": len(grouped),
            "truncated": total > limit,
        }


class TronIndexer:
    def __init__(self, adapter: TronAdapter, store: TronIndexStore):
        self.adapter = adapter
        self.store = store

    @staticmethod
    def _normalize_block(block: dict) -> tuple[list[dict], list[dict]]:
        transactions = block.get("transactions") or []
        normalized = []
        activities = []
        for tx_index, tx in enumerate(transactions):
            if not isinstance(tx, dict):
                continue
            tx_hash = tx.get("txID")
            if not isinstance(tx_hash, str) or not TX_HASH_RE.fullmatch(tx_hash):
                continue
            tx_hash = tx_hash.lower()
            contracts = ((tx.get("raw_data") or {}).get("contract") or [])
            ret = tx.get("ret") or []
            result = ret[0].get("contractRet") if ret and isinstance(ret[0], dict) else None
            normalized.append({
                "tx_hash": tx_hash, "transaction_index": tx_index,
                "contract_count": len(contracts), "result": result,
            })
            for contract_index, contract in enumerate(contracts):
                if not isinstance(contract, dict) or contract.get("type") != "TransferContract":
                    continue
                value = ((contract.get("parameter") or {}).get("value") or {})
                sender, recipient = _address(value.get("owner_address")), _address(value.get("to_address"))
                raw = value.get("amount")
                if sender and recipient and raw is not None and _int(raw, "TRX amount") > 0:
                    activities.append({
                        "tx_hash": tx_hash, "activity_type": "native",
                        "event_index": contract_index, "transaction_index": tx_index,
                        "from_address": sender, "to_address": recipient,
                        "raw_amount": str(_int(raw, "TRX amount")), "decimals": 6,
                        "asset": "TRX", "contract_address": None,
                    })
        return normalized, activities

    async def _transaction_info(self, tx_hash: str) -> dict:
        info = await self.adapter._api("wallet/gettransactioninfobyid", {"value": tx_hash})
        if not isinstance(info, dict):
            raise ValueError("TRON provider returned malformed transaction info")
        return info

    async def index_range(self, from_block: int, to_block: int) -> dict:
        if from_block < 0 or to_block < from_block:
            raise ValueError("Invalid TRON block range")
        if to_block - from_block + 1 > MAX_TRON_INDEX_BLOCK_RANGE:
            raise ValueError(f"TRON indexing range cannot exceed {MAX_TRON_INDEX_BLOCK_RANGE} blocks")
        indexed = examined = receipt_requests = native_count = token_count = stored_transactions = 0
        receipts_truncated = False
        reorgs = []
        for number in range(from_block, to_block + 1):
            block = await self.adapter._api("wallet/getblockbynum", {"num": number})
            if not isinstance(block, dict) or not isinstance(block.get("transactions"), list):
                raise ValueError("TRON provider must return a full block with transactions")
            header = (block.get("block_header") or {}).get("raw_data") or {}
            if _int(header.get("number"), "block number") != number:
                raise ValueError("TRON provider returned an unexpected block height")
            txs = block["transactions"]
            if examined + len(txs) > MAX_TRON_INDEX_TRANSACTIONS:
                raise ValueError(f"TRON batch exceeds {MAX_TRON_INDEX_TRANSACTIONS} transactions")
            normalized, activities = self._normalize_block(block)
            stored_transactions += len(normalized)
            examined += len(txs)
            for tx in normalized:
                if receipt_requests >= MAX_TRON_INDEX_RECEIPTS:
                    receipts_truncated = True
                    break
                receipt_requests += 1
                info = await self._transaction_info(tx["tx_hash"])
                info_height = info.get("blockNumber")
                if info_height is not None and _int(info_height, "transaction info block") != number:
                    raise ValueError("TRON provider returned transaction info for a different block")
                for log_index, log in enumerate(info.get("log") or []):
                    if not isinstance(log, dict):
                        continue
                    topics = log.get("topics")
                    data = log.get("data")
                    if (not isinstance(topics, list) or len(topics) < 3 or
                        not isinstance(topics[0], str) or topics[0].lower().removeprefix("0x") != TRANSFER_TOPIC or
                        not isinstance(data, str) or not re.fullmatch(r"(?:0x)?[0-9a-fA-F]{64}", data)):
                        continue
                    try:
                        sender = _address("41" + topics[1][-40:])
                        recipient = _address("41" + topics[2][-40:])
                        contract_address = _address(log.get("address"))
                        raw_amount = str(int(data.removeprefix("0x"), 16))
                    except (ValueError, TypeError):
                        continue
                    if sender and recipient and contract_address:
                        activities.append({
                            "tx_hash": tx["tx_hash"], "activity_type": "trc20",
                            "event_index": _int(log.get("index", log_index), "TRC20 event index"),
                            "transaction_index": tx["transaction_index"],
                            "from_address": sender, "to_address": recipient,
                            "raw_amount": raw_amount, "decimals": None,
                            "asset": None, "contract_address": contract_address,
                        })
            native_count += sum(item["activity_type"] == "native" for item in activities)
            token_count += sum(item["activity_type"] == "trc20" for item in activities)
            result = self.store.apply_block(block, normalized, activities)
            if result["reorg_detected"]:
                reorgs.append(number)
            indexed += 1
        return {
            "network": "tron", "requested_from_block": from_block,
            "requested_to_block": to_block, "indexed_blocks": indexed,
            "examined_transactions": examined, "receipt_requests": receipt_requests,
            "stored_transactions": stored_transactions,
            "stored_native_transfers": native_count, "stored_trc20_transfers": token_count,
            "receipt_requests_truncated": receipts_truncated,
            "reorg_blocks_replaced": reorgs, "truncated": False,
            "status": self.store.status(),
            "scope": "direct TRX TransferContract movements and TRC-20 Transfer event logs; no internal contract traces",
        }

    async def index_next(self, start_block: int | None = None,
                         batch_size: int = 10, confirmations: int = 20) -> dict:
        if batch_size < 1 or batch_size > MAX_TRON_INDEX_BLOCK_RANGE:
            raise ValueError(f"Batch size must be between 1 and {MAX_TRON_INDEX_BLOCK_RANGE}")
        if confirmations < 0 or confirmations > 10000:
            raise ValueError("Confirmations must be between 0 and 10000")
        latest = await self.adapter._api("wallet/getnowblock")
        latest_height = _int(((latest.get("block_header") or {}).get("raw_data") or {}).get("number"), "latest block")
        safe_tip = latest_height - confirmations
        status = self.store.status()
        checkpoint = status["last_indexed_block"]
        if checkpoint is None:
            persisted_start = status["start_block"]
            if persisted_start is None and start_block is None:
                raise ValueError("start_block is required before the first TRON index batch")
            if persisted_start is not None and start_block is not None and start_block != persisted_start:
                raise ValueError("start_block must match the persisted initial TRON index height")
            next_block = persisted_start if persisted_start is not None else start_block
        else:
            next_block = checkpoint + 1
            if start_block is not None and start_block != next_block:
                raise ValueError("start_block must match the next contiguous TRON block checkpoint")
        if next_block > safe_tip:
            return {"network": "tron", "indexed_blocks": 0, "next_block": next_block,
                    "safe_tip": safe_tip, "status": "up_to_date", "index": self.store.status()}
        end = min(next_block + batch_size - 1, safe_tip)
        result = await self.index_range(next_block, end)
        result["safe_tip"] = safe_tip
        result["next_block"] = (result["status"]["last_indexed_block"] + 1
                                if result["status"]["last_indexed_block"] is not None
                                else result["status"]["start_block"])
        return result
