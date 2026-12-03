"""Tamper-evident security audit trail.

Every security-relevant action is appended to ``audit_log``. Each entry stores
the SHA-256 hash of the previous entry, forming a hash chain:

    entry_hash = SHA256(prev_hash || canonical_json(entry_fields))

* Modifying or deleting any entry in the middle of the log breaks the chain.
* SQLite triggers reject UPDATE/DELETE on the log (defence in depth; someone
  with raw file access can drop triggers, which is why the chain exists).
* Truncating the tail is detected with signed checkpoints: an HMAC-SHA256 over
  (seq, entry_hash) made with ``AMLPRO_AUDIT_SIGNING_KEY``. Checkpoints are
  written to the database and, when ``AMLPRO_AUDIT_CHECKPOINT_DIR`` is set, to an
  append-only JSONL file that should live on separate (ideally WORM) storage.
"""
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.crypto_utils import audit_signing_key, key_fingerprint
from app.db import connect
from app.request_context import current_context

logger = logging.getLogger("amlpro.audit")
GENESIS_HASH = "0" * 64
CHECKPOINT_FILE = "audit_checkpoints.jsonl"
HASHED_FIELDS = (
    "event_id", "created_at", "tenant_id", "actor_user_id", "actor_email", "actor_role",
    "action", "outcome", "target_type", "target_id", "request_id", "ip", "user_agent",
    "method", "path", "details_json",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def checkpoint_interval() -> int:
    return max(0, int(os.getenv("AMLPRO_AUDIT_CHECKPOINT_INTERVAL", "100")))


def ensure_audit_schema(db: sqlite3.Connection) -> None:
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_log'").fetchone()
    if exists:
        return
    statements = [
        """CREATE TABLE IF NOT EXISTS audit_log (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            actor_user_id TEXT NOT NULL DEFAULT '',
            actor_email TEXT NOT NULL DEFAULT '',
            actor_role TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL,
            outcome TEXT NOT NULL CHECK(outcome IN ('success','failure','denied')),
            target_type TEXT NOT NULL DEFAULT '',
            target_id TEXT NOT NULL DEFAULT '',
            request_id TEXT NOT NULL DEFAULT '',
            ip TEXT NOT NULL DEFAULT '',
            user_agent TEXT NOT NULL DEFAULT '',
            method TEXT NOT NULL DEFAULT '',
            path TEXT NOT NULL DEFAULT '',
            details_json TEXT NOT NULL DEFAULT '{}',
            prev_hash TEXT NOT NULL UNIQUE,
            entry_hash TEXT NOT NULL UNIQUE
        )""",
        "CREATE INDEX IF NOT EXISTS idx_audit_tenant_time ON audit_log(tenant_id, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_log(actor_user_id, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_log(action, created_at)",
        """CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
           BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END""",
        """CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
           BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END""",
        """CREATE TABLE IF NOT EXISTS audit_checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            seq INTEGER NOT NULL,
            entry_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            key_id TEXT NOT NULL,
            signature TEXT NOT NULL,
            created_by TEXT NOT NULL DEFAULT 'system'
        )""",
        """CREATE TRIGGER IF NOT EXISTS audit_checkpoints_no_update BEFORE UPDATE ON audit_checkpoints
           BEGIN SELECT RAISE(ABORT, 'audit_checkpoints is append-only'); END""",
        """CREATE TRIGGER IF NOT EXISTS audit_checkpoints_no_delete BEFORE DELETE ON audit_checkpoints
           BEGIN SELECT RAISE(ABORT, 'audit_checkpoints is append-only'); END""",
    ]
    for statement in statements:
        db.execute(statement)


def initialize_audit_store() -> None:
    with connect() as db:
        ensure_audit_schema(db)


def compute_entry_hash(prev_hash: str, fields: dict[str, Any]) -> str:
    canonical = json.dumps({key: fields[key] for key in HASHED_FIELDS}, sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256((prev_hash + "|" + canonical).encode()).hexdigest()


def sign_checkpoint(seq: int, entry_hash: str, created_at: str, key: bytes | None = None) -> str:
    key = key or audit_signing_key()
    message = f"amlpro-audit-checkpoint|{seq}|{entry_hash}|{created_at}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def _sanitize_details(details: dict[str, Any] | None) -> str:
    blocked = {"password", "new_password", "current_password", "token", "code", "secret", "recovery_code", "mfa_token"}
    clean = {k: ("[redacted]" if k.lower() in blocked else v) for k, v in (details or {}).items()}
    return json.dumps(clean, sort_keys=True, default=str)[:8000]


def record(db: sqlite3.Connection, action: str, *, actor: dict | None = None,
           outcome: str = "success", target_type: str = "", target_id: str = "",
           tenant_id: str | None = None, details: dict[str, Any] | None = None) -> dict[str, Any]:
    """Append an audit entry using the caller's connection and transaction.

    The write lock is taken before the chain tail is read, so concurrent writers
    cannot fork the chain. The caller's transaction commit makes the entry
    durable together with the business change it describes.
    """
    ensure_audit_schema(db)
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    actor = actor or {}
    context = current_context()
    fields = {
        "event_id": str(uuid.uuid4()),
        "created_at": utc_now(),
        "tenant_id": tenant_id or actor.get("tenant_id") or "default",
        "actor_user_id": str(actor.get("id") or ""),
        "actor_email": str(actor.get("email") or ""),
        "actor_role": str(actor.get("role") or ""),
        "action": action,
        "outcome": outcome,
        "target_type": target_type,
        "target_id": str(target_id or ""),
        "request_id": context["request_id"],
        "ip": context["ip"],
        "user_agent": context["user_agent"],
        "method": context["method"],
        "path": context["path"],
        "details_json": _sanitize_details(details),
    }
    tail = db.execute("SELECT entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
    prev_hash = tail["entry_hash"] if tail else GENESIS_HASH
    entry_hash = compute_entry_hash(prev_hash, fields)
    cursor = db.execute(
        f"INSERT INTO audit_log ({','.join(HASHED_FIELDS)},prev_hash,entry_hash) VALUES ({','.join('?' for _ in HASHED_FIELDS)},?,?)",
        (*[fields[k] for k in HASHED_FIELDS], prev_hash, entry_hash),
    )
    seq = cursor.lastrowid
    interval = checkpoint_interval()
    if interval and seq % interval == 0:
        _insert_checkpoint(db, seq, entry_hash, "system")
    logger.info(json.dumps({"audit": action, "outcome": outcome, "actor": fields["actor_email"],
                            "target": f"{target_type}:{fields['target_id']}", "request_id": fields["request_id"]}))
    return {**fields, "seq": seq, "prev_hash": prev_hash, "entry_hash": entry_hash}


def record_standalone(action: str, **kwargs) -> None:
    """Record an event in its own transaction (e.g. authorization denials)."""
    try:
        with connect() as db:
            record(db, action, **kwargs)
    except Exception:  # Audit failures must never leak details to clients.
        logger.exception("Failed to write audit event %s", action)


def _insert_checkpoint(db: sqlite3.Connection, seq: int, entry_hash: str, created_by: str) -> dict[str, Any]:
    key = audit_signing_key()
    created_at = utc_now()
    signature = sign_checkpoint(seq, entry_hash, created_at, key)
    checkpoint = {"seq": seq, "entry_hash": entry_hash, "created_at": created_at,
                  "key_id": key_fingerprint(key), "signature": signature, "created_by": created_by}
    db.execute("INSERT INTO audit_checkpoints (seq,entry_hash,created_at,key_id,signature,created_by) VALUES (?,?,?,?,?,?)",
               (seq, entry_hash, created_at, checkpoint["key_id"], signature, created_by))
    return checkpoint


def external_checkpoint_path() -> Path | None:
    directory = os.getenv("AMLPRO_AUDIT_CHECKPOINT_DIR", "").strip()
    return Path(directory) / CHECKPOINT_FILE if directory else None


def create_checkpoint(created_by: str = "system") -> dict[str, Any] | None:
    """Sign the current chain head, commit it, then append it to external storage."""
    with connect() as db:
        ensure_audit_schema(db)
        db.execute("BEGIN IMMEDIATE")
        tail = db.execute("SELECT seq, entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
        if tail is None:
            return None
        checkpoint = _insert_checkpoint(db, tail["seq"], tail["entry_hash"], created_by)
    path = external_checkpoint_path()
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(checkpoint, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    return checkpoint


def verify_chain(db: sqlite3.Connection | None = None, max_errors: int = 20) -> dict[str, Any]:
    owns = db is None
    db = db or connect()
    try:
        ensure_audit_schema(db)
        errors: list[str] = []
        prev_hash = GENESIS_HASH
        expected_seq_hash: dict[int, str] = {}
        count, last_seq = 0, 0
        for row in db.execute("SELECT * FROM audit_log ORDER BY seq"):
            count += 1
            fields = {key: row[key] for key in HASHED_FIELDS}
            if row["prev_hash"] != prev_hash:
                errors.append(f"seq {row['seq']}: chain link broken (entry removed or reordered before this point)")
            recomputed = compute_entry_hash(row["prev_hash"], fields)
            if recomputed != row["entry_hash"]:
                errors.append(f"seq {row['seq']}: entry content does not match its hash (modified)")
            if last_seq and row["seq"] != last_seq + 1:
                errors.append(f"seq {row['seq']}: sequence gap after {last_seq}")
            expected_seq_hash[row["seq"]] = row["entry_hash"]
            prev_hash, last_seq = row["entry_hash"], row["seq"]
            if len(errors) >= max_errors:
                break

        try:
            key = audit_signing_key()
        except Exception as exc:
            key = None
            errors.append(f"checkpoint key unavailable: {exc}")
        checkpoints = db.execute("SELECT * FROM audit_checkpoints ORDER BY id").fetchall()
        known_key_id = key_fingerprint(key) if key else None
        for cp in checkpoints:
            if expected_seq_hash.get(cp["seq"]) != cp["entry_hash"]:
                errors.append(f"checkpoint {cp['id']}: log entry {cp['seq']} missing or altered (possible truncation)")
            if key and cp["key_id"] == known_key_id:
                if not hmac.compare_digest(sign_checkpoint(cp["seq"], cp["entry_hash"], cp["created_at"], key), cp["signature"]):
                    errors.append(f"checkpoint {cp['id']}: invalid signature")

        external_checked = 0
        path = external_checkpoint_path()
        if path is not None and path.exists():
            for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if not line.strip():
                    continue
                external_checked += 1
                try:
                    cp = json.loads(line)
                except json.JSONDecodeError:
                    errors.append(f"external checkpoint line {line_no}: unreadable")
                    continue
                if expected_seq_hash.get(cp.get("seq")) != cp.get("entry_hash"):
                    errors.append(f"external checkpoint line {line_no}: database no longer contains entry {cp.get('seq')} with the signed hash (possible truncation or rewrite)")
                if key and cp.get("key_id") == known_key_id and not hmac.compare_digest(
                        sign_checkpoint(cp["seq"], cp["entry_hash"], cp["created_at"], key), cp.get("signature", "")):
                    errors.append(f"external checkpoint line {line_no}: invalid signature")
        return {
            "valid": not errors,
            "entries_checked": count,
            "last_seq": last_seq,
            "head_hash": prev_hash if count else None,
            "checkpoints_checked": len(checkpoints),
            "external_checkpoints_checked": external_checked,
            "external_checkpoint_storage": "configured" if path is not None else "not_configured",
            "errors": errors[:max_errors],
            "verified_at": utc_now(),
        }
    finally:
        if owns:
            db.close()


def public_event(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["details"] = json.loads(item.pop("details_json") or "{}")
    return item
