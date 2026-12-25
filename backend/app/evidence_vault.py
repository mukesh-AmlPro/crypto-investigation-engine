"""Encrypted evidence vault with SHA-256 integrity verification.

* Files are encrypted at rest (Fernet: AES-128-CBC + HMAC-SHA256) with the
  platform data key and stored outside any web-served directory.
* The SHA-256 of the original bytes is recorded at intake; every download and
  verification recomputes it, so silent corruption or substitution is detected.
* Access follows the same case-level policy as the case itself (tenant boundary,
  analyst ownership/assignment).
* Files are retained until ``retention_until``; legal hold blocks deletion.
  Deletion removes the ciphertext but keeps the metadata and hash for the record.
"""
import hashlib
import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel

from app import audit, malware, release_gate, upload_safety
from app.auth import get_current_user, require_recent_authentication, require_roles
from app.roles import SUPER_ADMIN
from app.case_management import connect, ensure_case, insert_case_evidence, record_event, utc_now
from app.crypto_utils import data_dir, decrypt_bytes, encrypt_bytes

router = APIRouter(prefix="/api/v1/cases", tags=["Evidence Vault"])
CHUNK = 1024 * 1024


def max_upload_bytes() -> int:
    return int(os.getenv("AMLPRO_EVIDENCE_MAX_BYTES", str(25 * 1024 * 1024)))


def tenant_storage_limit_bytes() -> int:
    """Zero-spend storage ceiling (S1.16): total live evidence per organisation, so the free volume never
    fills up or forces a paid storage upgrade. Default 1 GiB; 0 or less is treated as 1 byte (uploads refused)."""
    raw = os.getenv("AMLPRO_EVIDENCE_TENANT_MAX_BYTES", "").strip()
    try:
        value = int(raw) if raw else 1024 ** 3
    except ValueError:
        value = 1024 ** 3
    return max(1, value)


def tenant_storage_used(db: sqlite3.Connection, tenant_id: str) -> int:
    return int(db.execute("SELECT COALESCE(SUM(size_bytes),0) FROM evidence_files WHERE tenant_id=? AND deleted_at IS NULL",
                          (tenant_id,)).fetchone()[0])


def _enforce_tenant_storage(db: sqlite3.Connection, tenant_id: str, incoming: int, user: dict, case_id: str,
                            audit_refusal: bool = True) -> None:
    limit, used = tenant_storage_limit_bytes(), tenant_storage_used(db, tenant_id)
    if used + incoming > limit:
        if audit_refusal:
            audit.record_standalone("evidence.storage_limit_reached", actor=user, outcome="denied", target_type="case",
                                    target_id=case_id, details={"used_bytes": used, "incoming_bytes": incoming,
                                                                "limit_bytes": limit})
        raise HTTPException(status_code=413, detail={
            "code": "evidence_storage_limit_reached", "used_bytes": used, "incoming_bytes": incoming,
            "limit_bytes": limit,
            "message": "Your organisation's evidence storage is full. Delete evidence that is past retention or ask "
                       "the Super Admin to raise AMLPRO_EVIDENCE_TENANT_MAX_BYTES within the free storage available."})


def retention_days() -> int:
    return int(os.getenv("AMLPRO_EVIDENCE_RETENTION_DAYS", "2555"))  # ~7 years


def vault_root() -> Path:
    configured = os.getenv("AMLPRO_EVIDENCE_DIR", "").strip()
    return Path(configured) if configured else data_dir() / "evidence_vault"


def ensure_vault_schema(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS evidence_files (
        id TEXT PRIMARY KEY,
        case_id TEXT NOT NULL REFERENCES cases(id),
        evidence_id TEXT NOT NULL REFERENCES case_evidence(id),
        tenant_id TEXT NOT NULL,
        original_filename TEXT NOT NULL,
        declared_content_type TEXT NOT NULL DEFAULT 'application/octet-stream',
        size_bytes INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        storage_key TEXT NOT NULL UNIQUE,
        encryption TEXT NOT NULL DEFAULT 'fernet-aes128cbc-hmacsha256',
        uploaded_by TEXT NOT NULL,
        uploaded_by_user_id TEXT NOT NULL,
        uploaded_at TEXT NOT NULL,
        retention_until TEXT NOT NULL,
        legal_hold INTEGER NOT NULL DEFAULT 0,
        last_verified_at TEXT,
        last_verification_result TEXT,
        deleted_at TEXT,
        deleted_by TEXT
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_evidence_files_case ON evidence_files(case_id, uploaded_at)")
    columns = {row["name"] for row in db.execute("PRAGMA table_info(evidence_files)")}
    for name, declaration in {"scan_status": "TEXT NOT NULL DEFAULT 'not_scanned'",
                              "scanner": "TEXT NOT NULL DEFAULT 'none'"}.items():
        if name not in columns:
            db.execute(f"ALTER TABLE evidence_files ADD COLUMN {name} {declaration}")


def initialize_vault_store() -> None:
    with connect() as db:
        ensure_vault_schema(db)
    root = vault_root()
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass


def safe_filename(name: str | None) -> str:
    base = os.path.basename((name or "evidence.bin").replace("\\", "/"))
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .") or "evidence.bin"
    return base[:180]


def _storage_path(storage_key: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+/[0-9a-f]{2}/[0-9a-f]{32}\.enc", storage_key):
        raise HTTPException(status_code=500, detail="Evidence storage key is invalid")
    root = vault_root().resolve()
    path = (root / storage_key).resolve()
    if root not in path.parents:
        raise HTTPException(status_code=500, detail="Evidence storage path is invalid")
    return path


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp-" + uuid.uuid4().hex)
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def public_file(row: sqlite3.Row) -> dict[str, Any]:
    item = {k: row[k] for k in row.keys() if k != "storage_key"}
    item["legal_hold"] = bool(row["legal_hold"])
    item["available"] = row["deleted_at"] is None
    return item


def list_case_files(db: sqlite3.Connection, case_id: str) -> list[dict[str, Any]]:
    ensure_vault_schema(db)
    rows = db.execute("SELECT * FROM evidence_files WHERE case_id=? ORDER BY uploaded_at", (case_id,)).fetchall()
    return [public_file(r) for r in rows]


def _file_row(db: sqlite3.Connection, case_id: str, file_id: str) -> sqlite3.Row:
    ensure_vault_schema(db)
    row = db.execute("SELECT * FROM evidence_files WHERE id=? AND case_id=?", (file_id, case_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Evidence file not found")
    return row


def _read_and_verify(row: sqlite3.Row) -> tuple[bytes | None, dict[str, Any]]:
    result: dict[str, Any] = {"file_id": row["id"], "sha256_recorded": row["sha256"], "size_recorded": row["size_bytes"]}
    if row["deleted_at"]:
        result.update(intact=None, status="deleted", sha256_computed=None)
        return None, result
    path = _storage_path(row["storage_key"])
    if not path.exists():
        result.update(intact=False, status="missing", sha256_computed=None)
        return None, result
    try:
        plaintext = decrypt_bytes(path.read_bytes())
    except ValueError:
        result.update(intact=False, status="ciphertext_authentication_failed", sha256_computed=None)
        return None, result
    computed = hashlib.sha256(plaintext).hexdigest()
    intact = computed == row["sha256"] and len(plaintext) == row["size_bytes"]
    result.update(intact=intact, status="intact" if intact else "hash_mismatch", sha256_computed=computed)
    return (plaintext if intact else None), result


def _record_verification(db: sqlite3.Connection, row: sqlite3.Row, result: dict[str, Any], user: dict, action: str, counts: dict | None = None):
    db.execute("UPDATE evidence_files SET last_verified_at=?, last_verification_result=? WHERE id=?",
               (utc_now(), result["status"], row["id"]))
    verification_status = ("integrity_verified" if result["intact"] is True else
                           "integrity_unavailable" if result["intact"] is None or result["status"] in {"missing", "deleted"}
                           else "integrity_failed")
    db.execute("UPDATE case_evidence SET verification_status=? WHERE id=?",
               (verification_status, row["evidence_id"]))
    audit.record(db, action, actor=user, outcome="success" if result["intact"] is True else "failure",
                 target_type="evidence_file", target_id=row["id"],
                 details={"case_id": row["case_id"], "status": result["status"], "sha256": row["sha256"], **(counts or {})})


@router.post("/{case_id}/evidence/files", status_code=201)
async def upload_evidence_file(case_id: str, file: UploadFile = File(...),
                               label: str = Form(default="", max_length=180),
                               description: str = Form(default="", max_length=5000),
                               user=Depends(get_current_user)):
    with connect() as db:
        case = ensure_case(db, case_id, user)
        if case["status"] == "closed":
            raise HTTPException(status_code=409, detail="Closed cases must be reopened before adding evidence")
    return await store_evidence_upload(case_id, case, file, label, description, user,
                                       recheck=lambda db: ensure_case(db, case_id, user))


async def store_evidence_upload(case_id: str, case, file: UploadFile, label: str, description: str, user: dict, *,
                                recheck, event_type: str = "evidence_file_uploaded", extra_details: dict | None = None) -> dict:
    """Size, type, malware and storage checks, then encrypted storage and the case evidence record. Shared by analyst
    uploads and expiring external submission links (S1.12.03); `recheck(db)` re-verifies access in the final transaction."""
    limit = max_upload_bytes()
    hasher, chunks, size = hashlib.sha256(), [], 0
    while True:
        chunk = await file.read(CHUNK)
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise HTTPException(status_code=413, detail=f"Evidence file exceeds the {limit} byte limit")
        hasher.update(chunk)
        chunks.append(chunk)
    if size == 0:
        raise HTTPException(status_code=400, detail="Evidence file is empty")
    with connect() as db:
        ensure_vault_schema(db)
        _enforce_tenant_storage(db, case["tenant_id"], size, user, case_id)
    data = b"".join(chunks)
    digest = hasher.hexdigest()
    filename = safe_filename(file.filename)
    if upload_safety.enabled():
        try:
            kind = upload_safety.classify(data, file.filename or filename)
        except upload_safety.Refused as exc:
            audit.record_standalone("evidence.type_refused", actor=user, outcome="denied", target_type="case",
                                    target_id=case_id, details={"sha256": digest, "filename": filename, "reason": str(exc)})
            raise HTTPException(status_code=415, detail=str(exc)) from None
    else:
        kind = "unchecked"
    scan = await run_in_threadpool(malware.scan_bytes, data)
    if scan["status"] == "infected":
        audit.record_standalone("evidence.malware_rejected", actor=user, outcome="denied", target_type="case",
                                target_id=case_id, details={"sha256": digest, "filename": filename,
                                                            "signature": scan["signature"], "scanner": scan["scanner"]})
        raise HTTPException(status_code=422, detail=f"File rejected: malware detected ({scan['signature']})")
    if scan["status"] == "scan_error" and malware.scan_required():
        audit.record_standalone("evidence.scan_unavailable", actor=user, outcome="failure", target_type="case",
                                target_id=case_id, details={"sha256": digest, "error": scan.get("error")})
        raise HTTPException(status_code=503, detail="Malware scanner unavailable; evidence upload is temporarily blocked")
    file_id, evidence_id = str(uuid.uuid4()), str(uuid.uuid4())
    tenant = re.sub(r"[^A-Za-z0-9_-]", "_", case["tenant_id"]) or "default"
    storage_key = f"{tenant}/{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}.enc"
    path = _storage_path(storage_key)
    _write_atomic(path, encrypt_bytes(data))
    now = utc_now()
    retention_until = (datetime.now(timezone.utc) + timedelta(days=retention_days())).isoformat()
    try:
        with connect() as db:
            ensure_vault_schema(db)
            recheck(db)
            # Recheck just before recording: another upload may have finished while this file was scanned.
            _enforce_tenant_storage(db, case["tenant_id"], size, user, case_id, audit_refusal=False)
            insert_case_evidence(
                db, evidence_id=evidence_id, case_id=case_id, evidence_type="file",
                label=label or filename, reference=f"sha256:{digest}", description=description,
                created_by=user["email"], created_at=now, retrieved_at=now,
                verification_status="integrity_verified_at_capture")
            db.execute("""INSERT INTO evidence_files (id,case_id,evidence_id,tenant_id,original_filename,
                          declared_content_type,size_bytes,sha256,storage_key,uploaded_by,uploaded_by_user_id,
                          uploaded_at,retention_until,legal_hold,last_verified_at,last_verification_result,
                          scan_status,scanner)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,'intact',?,?)""",
                       (file_id, case_id, evidence_id, case["tenant_id"], filename,
                        (file.content_type or "application/octet-stream")[:120], size, digest, storage_key,
                        user["email"], user["id"], now, retention_until, now, scan["status"], scan["scanner"]))
            db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now, case_id))
            record_event(db, case_id, event_type, user["email"],
                         {"file_id": file_id, "evidence_id": evidence_id, "sha256": digest,
                          "size_bytes": size, "filename": filename, "malware_scan": scan["status"],
                          "detected_type": kind, **(extra_details or {})}, user=user)
            row = db.execute("SELECT * FROM evidence_files WHERE id=?", (file_id,)).fetchone()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return public_file(row)


@router.get("/{case_id}/evidence/files")
def list_evidence_files(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        return {"items": list_case_files(db, case_id)}


@router.get("/{case_id}/evidence/files/{file_id}/download")
def download_evidence_file(case_id: str, file_id: str, user=Depends(get_current_user)):
    with connect() as db:
        case = ensure_case(db, case_id, user, allow_reviewer=True)
        row = _file_row(db, case_id, file_id)
        if row["deleted_at"]:
            raise HTTPException(status_code=410, detail="Evidence file was deleted after its retention period")
        plaintext, result = _read_and_verify(row)
        if result["intact"] and user["role"] != SUPER_ADMIN and user["id"] != case["reviewer_user_id"]:  # they open a file to decide on it
            release_gate.gate(db, user, "evidence_file", file_id, {"name": row["original_filename"], "size_bytes": row["size_bytes"], "sha256": row["sha256"]},
                              title=row["original_filename"], case_id=case_id)
        _record_verification(db, row, result, user, "evidence.downloaded" if result["intact"] else "evidence.integrity_failure")
        if result["intact"]:  # S1.11: released files appear in the case export history
            record_event(db, case_id, "evidence_file_downloaded", user["email"],
                         {"file_id": row["id"], "sha256": row["sha256"], "size_bytes": row["size_bytes"]}, user)
        db.commit()
        if not result["intact"]:
            raise HTTPException(status_code=409, detail={"message": "Evidence integrity check failed. The file was not released.", **result})
    return Response(content=plaintext, media_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="{row["original_filename"]}"',
        "X-Evidence-SHA256": row["sha256"],
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    })


@router.get("/{case_id}/evidence/files/{file_id}/verify")
def verify_evidence_file(case_id: str, file_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_case(db, case_id, user)
        row = _file_row(db, case_id, file_id)
        _, result = _read_and_verify(row)
        _record_verification(db, row, result, user, "evidence.verified")
    return {**result, "verified_at": utc_now()}


@router.post("/{case_id}/evidence/verify")
def verify_case_evidence(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_case(db, case_id, user)
        ensure_vault_schema(db)
        rows = db.execute("SELECT * FROM evidence_files WHERE case_id=? ORDER BY uploaded_at", (case_id,)).fetchall()
        results = []
        for row in rows:
            _, result = _read_and_verify(row)
            _record_verification(db, row, result, user, "evidence.verified")
            results.append(result)
    failures = sum(r["intact"] is False for r in results)
    unavailable = sum(r["intact"] is None for r in results)
    return {"case_id": case_id, "files_checked": len(results), "failures": failures,
            "unavailable": unavailable, "all_intact": bool(results) and failures == unavailable == 0,
            "results": results, "verified_at": utc_now()}


CUSTODY_EVENT_LIMIT = 500
_CUSTODY_CASE_ACTIONS = ("case.evidence_file_uploaded", "case.evidence_file_redacted_copy", "case.external_evidence_submitted",
                         "case.investigation_snapshot_frozen", "case.evidence_legal_hold_changed", "case.evidence_file_deleted")
_CUSTODY_SAFE_DETAILS = ("status", "sha256", "size_bytes", "legal_hold", "malware_scan", "detected_type", "source_file_id",
                         "source_sha256")


def _custody_label(action: str, outcome: str, details: dict[str, Any]) -> str:
    if action == "case.evidence_file_uploaded":
        return "Uploaded to the encrypted vault"
    if action == "case.evidence_file_redacted_copy":
        return "Made as a redacted copy of another evidence file (source named; source unchanged)"
    if action == "case.external_evidence_submitted":
        return "Received through an external submission link (unverified)"
    if action == "case.investigation_snapshot_frozen":
        return "Investigation snapshot frozen into the encrypted vault"
    if action == "case.evidence_legal_hold_changed":
        return "Legal hold set" if details.get("legal_hold") else "Legal hold removed"
    if action == "case.evidence_file_deleted":
        return "Encrypted file deleted (metadata and hash kept)"
    if action == "evidence.downloaded":
        return "Downloaded after integrity check"
    if action == "evidence.integrity_failure":
        return "Download refused: integrity check failed"
    if action == "evidence.verified":
        return "Integrity verified" if outcome == "success" else "Integrity check did not pass"
    if action == "evidence.text_read":
        return "Text searched for wallets and websites after integrity check"
    if action == "evidence.picture_text_read":
        return "Text recognised in the investigator's browser searched for wallets and websites after integrity check"
    if action == "evidence.media_described":
        return "Entries inside the picture read after integrity check"
    return action


def custody_events(db: sqlite3.Connection, case_id: str, file_id: str) -> tuple[list[dict[str, Any]], bool]:
    """Chronological custody record for one vault file, read only from the append-only audit log."""
    audit.ensure_audit_schema(db)
    placeholders = ",".join("?" for _ in _CUSTODY_CASE_ACTIONS)
    rows = db.execute(
        f"""SELECT seq,event_id,created_at,actor_email,actor_role,action,outcome,details_json,entry_hash
            FROM audit_log
            WHERE (target_type='evidence_file' AND target_id=?)
               OR (target_type='case' AND target_id=? AND action IN ({placeholders})
                   AND json_extract(details_json,'$.file_id')=?)
            ORDER BY seq LIMIT ?""",
        (file_id, case_id, *_CUSTODY_CASE_ACTIONS, file_id, CUSTODY_EVENT_LIMIT + 1),
    ).fetchall()
    truncated = len(rows) > CUSTODY_EVENT_LIMIT
    events = []
    for row in rows[:CUSTODY_EVENT_LIMIT]:
        try:
            details = json.loads(row["details_json"] or "{}")
        except ValueError:
            details = {}
        if row["action"].startswith("evidence.") and details.get("case_id") not in (None, case_id):
            continue
        events.append({
            "seq": row["seq"], "event_id": row["event_id"], "at": row["created_at"],
            "action": row["action"], "label": _custody_label(row["action"], row["outcome"], details),
            "outcome": row["outcome"], "actor_email": row["actor_email"], "actor_role": row["actor_role"],
            "audit_entry_hash": row["entry_hash"],
            "details": {k: details[k] for k in _CUSTODY_SAFE_DETAILS if k in details},
        })
    return events, truncated


@router.get("/{case_id}/evidence/files/{file_id}/custody")
def evidence_file_custody(case_id: str, file_id: str, user=Depends(get_current_user)):
    """Who uploaded, downloaded, verified, held or deleted one evidence file, and when (S8.12)."""
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        row = _file_row(db, case_id, file_id)
        events, truncated = custody_events(db, case_id, file_id)
    return {
        "case_id": case_id,
        "file": {"id": row["id"], "original_filename": row["original_filename"], "sha256": row["sha256"],
                 "size_bytes": row["size_bytes"], "uploaded_at": row["uploaded_at"],
                 "available": row["deleted_at"] is None, "legal_hold": bool(row["legal_hold"])},
        "events": events,
        "event_count": len(events),
        "truncated": truncated,
        "limit": CUSTODY_EVENT_LIMIT,
        "source": "append-only hash-chained audit log",
        "limitations": [
            "Opening the case evidence list is not recorded per file; downloads, integrity checks, legal-hold "
            "changes, uploads and deletions are.",
            "Copies made after a download leaves the platform cannot be tracked.",
            "Each entry carries its audit hash; a Super Admin can verify the whole chain from the audit log.",
        ],
    }


class LegalHold(BaseModel):
    legal_hold: bool


@router.patch("/{case_id}/evidence/files/{file_id}/legal-hold")
def set_legal_hold(case_id: str, file_id: str, payload: LegalHold,
                   user=Depends(require_roles(SUPER_ADMIN)),
                   _step_up=Depends(require_recent_authentication)):
    with connect() as db:
        ensure_case(db, case_id, user)
        row = _file_row(db, case_id, file_id)
        db.execute("UPDATE evidence_files SET legal_hold=? WHERE id=?", (int(payload.legal_hold), file_id))
        record_event(db, case_id, "evidence_legal_hold_changed", user["email"],
                     {"file_id": file_id, "legal_hold": payload.legal_hold}, user=user)
        return public_file(db.execute("SELECT * FROM evidence_files WHERE id=?", (row["id"],)).fetchone())


@router.delete("/{case_id}/evidence/files/{file_id}")
def delete_evidence_file(case_id: str, file_id: str, user=Depends(require_roles(SUPER_ADMIN)),
                         _step_up=Depends(require_recent_authentication)):
    with connect() as db:
        case = ensure_case(db, case_id, user)
        row = _file_row(db, case_id, file_id)
        if row["deleted_at"]:
            raise HTTPException(status_code=410, detail="Evidence file already deleted")
        if row["legal_hold"]:
            raise HTTPException(status_code=409, detail="Evidence file is under legal hold")
        if case["legal_hold"]:
            raise HTTPException(status_code=409, detail="The whole case is under legal hold, so none of its evidence files can be deleted")
        if row["retention_until"] > utc_now():
            raise HTTPException(status_code=409, detail=f"Evidence is retained until {row['retention_until']}")
        _storage_path(row["storage_key"]).unlink(missing_ok=True)
        db.execute("UPDATE evidence_files SET deleted_at=?, deleted_by=? WHERE id=?", (utc_now(), user["email"], file_id))
        record_event(db, case_id, "evidence_file_deleted", user["email"],
                     {"file_id": file_id, "sha256": row["sha256"]}, user=user)
    return {"status": "deleted", "file_id": file_id, "metadata_retained": True}


@router.post("/{case_id}/evidence/snapshots", status_code=201)
async def create_investigation_snapshot(case_id: str, request: Request,
                                        user=Depends(get_current_user)):
    """Freeze a bounded canonical graph JSON document as encrypted case evidence."""
    limit = max_upload_bytes()
    content_length = request.headers.get("content-length", "")
    if content_length.isdigit() and int(content_length) > limit:
        raise HTTPException(status_code=413, detail="Investigation snapshot exceeds the configured size limit")
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail="Investigation snapshot must use application/json")
    with connect() as db:
        case = ensure_case(db, case_id, user)
        if case["status"] == "closed":
            raise HTTPException(status_code=409, detail="Closed cases must be reopened before adding evidence")

    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(status_code=413, detail="Investigation snapshot exceeds the configured size limit")
        chunks.append(chunk)
    if not size:
        raise HTTPException(status_code=400, detail="Investigation snapshot body is empty")
    try:
        payload = json.loads(b"".join(chunks))
        graph = payload.get("graph") if isinstance(payload, dict) else None
        if (not isinstance(payload, dict) or set(payload) != {"schema_version", "graph"} or
                type(payload.get("schema_version")) is not int or payload["schema_version"] != 1 or
                not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list) or
                not isinstance(graph.get("edges"), list)):
            raise ValueError("invalid snapshot shape")
        data = json.dumps({"schema_version": 1, "graph": graph}, sort_keys=True,
                          separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (UnicodeDecodeError, UnicodeEncodeError, json.JSONDecodeError, TypeError, ValueError, RecursionError):
        raise HTTPException(status_code=422, detail="Snapshot must contain schema_version 1 and a graph with nodes and edges") from None
    if len(data) > limit:
        raise HTTPException(status_code=413, detail="Canonical investigation snapshot exceeds the configured size limit")

    digest = hashlib.sha256(data).hexdigest()
    file_id, evidence_id = str(uuid.uuid4()), str(uuid.uuid4())
    tenant = re.sub(r"[^A-Za-z0-9_-]", "_", case["tenant_id"]) or "default"
    storage_key = f"{tenant}/{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}.enc"
    path = _storage_path(storage_key)
    _write_atomic(path, encrypt_bytes(data))
    now = utc_now()
    retention_until = (datetime.now(timezone.utc) + timedelta(days=retention_days())).isoformat()
    try:
        with connect() as db:
            ensure_vault_schema(db)
            case = ensure_case(db, case_id, user)
            if case["status"] == "closed":
                raise HTTPException(status_code=409, detail="Closed cases must be reopened before adding evidence")
            insert_case_evidence(
                db, evidence_id=evidence_id, case_id=case_id, evidence_type="investigation_snapshot",
                label="Investigation snapshot", reference=f"sha256:{digest}",
                description="Canonical graph snapshot (schema_version 1); download by evidence file id.",
                created_by=user["email"], created_at=now, source="AMLPro graph snapshot",
                captured_at=now, retrieved_at=now, verification_status="integrity_verified_at_capture",
                limitations="Preserves the submitted graph; does not establish ownership or wrongdoing.")
            db.execute("""INSERT INTO evidence_files (id,case_id,evidence_id,tenant_id,original_filename,
                          declared_content_type,size_bytes,sha256,storage_key,uploaded_by,uploaded_by_user_id,
                          uploaded_at,retention_until,legal_hold,last_verified_at,last_verification_result,
                          scan_status,scanner)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,'intact','not_required','canonical_json')""",
                       (file_id, case_id, evidence_id, case["tenant_id"], "investigation-snapshot.json",
                        "application/json", len(data), digest, storage_key, user["email"], user["id"],
                        now, retention_until, now))
            db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now, case_id))
            record_event(db, case_id, "investigation_snapshot_frozen", user["email"],
                         {"file_id": file_id, "evidence_id": evidence_id, "sha256": digest,
                          "size_bytes": len(data), "schema_version": 1}, user=user)
            row = db.execute("SELECT * FROM evidence_files WHERE id=?", (file_id,)).fetchone()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {"snapshot_id": file_id, "evidence_id": evidence_id, "sha256": digest,
            "size_bytes": len(data), "file": public_file(row)}
