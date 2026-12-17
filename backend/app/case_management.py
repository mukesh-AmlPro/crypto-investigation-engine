"""Tenant-aware AMLPro investigation case management API.

Investigators edit cases they own or are assigned. A designated reviewer can
read the case. The Super Admin manages assignments within their tenant.
"""
import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from app import audit
from app.auth import get_current_user, require_recent_authentication, require_roles
from app.roles import SUPER_ADMIN
from app.retention import retention_deadline, retention_expired
from app.db import connect as _shared_connect
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "amlpro_cases.sqlite3"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db_path() -> Path:
    return Path(os.getenv("AMLPRO_CASES_DB_PATH", str(DEFAULT_DB)))


def connect() -> sqlite3.Connection:
    return _shared_connect()


def initialize_case_store() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS cases (
            id TEXT PRIMARY KEY, title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '', subject_address TEXT NOT NULL DEFAULT '',
            network TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'open',
            priority TEXT NOT NULL DEFAULT 'medium', assigned_to TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, closed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS case_notes (
            id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
            author TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS case_evidence (
            id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
            evidence_type TEXT NOT NULL, label TEXT NOT NULL,
            reference TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS case_events (
            id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
            event_type TEXT NOT NULL, actor TEXT NOT NULL,
            details_json TEXT NOT NULL, created_at TEXT NOT NULL
        );
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(cases)")}
        migrations = {
            "tenant_id": "TEXT NOT NULL DEFAULT 'default'",
            "owner_user_id": "TEXT NOT NULL DEFAULT ''",
            "assigned_user_id": "TEXT",
            "reviewer_user_id": "TEXT",
            "reviewer_email": "TEXT NOT NULL DEFAULT ''",
            "retention_until": "TEXT",
            "legal_hold": "INTEGER NOT NULL DEFAULT 0",
            "deletion_requested_at": "TEXT",
            "deletion_requested_by": "TEXT",
        }
        for name, declaration in migrations.items():
            if name not in columns:
                db.execute(f"ALTER TABLE cases ADD COLUMN {name} {declaration}")
        for row in db.execute("SELECT id, created_at FROM cases WHERE retention_until IS NULL OR retention_until=''").fetchall():
            try:
                deadline = retention_deadline(row["created_at"])
            except (TypeError, ValueError, OverflowError):
                deadline = retention_deadline(utc_now())
            db.execute("UPDATE cases SET retention_until=? WHERE id=?", (deadline, row["id"]))
        db.execute("CREATE INDEX IF NOT EXISTS idx_cases_tenant_updated ON cases(tenant_id, updated_at DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_cases_owner ON cases(tenant_id, owner_user_id)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_cases_assignee ON cases(tenant_id, assigned_user_id)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_cases_reviewer ON cases(tenant_id, reviewer_user_id)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_notes_case ON case_notes(case_id, created_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_evidence_case ON case_evidence(case_id, created_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_events_case ON case_events(case_id, created_at)")
        # Backfill legacy assignments only when they resolve unambiguously to a
        # user in the same tenant. Unresolved text never grants access.
        tables = {row["name"] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "users" in tables:
            db.execute("""
                UPDATE cases SET assigned_user_id = (
                    SELECT u.id FROM users u
                    WHERE lower(u.email) = lower(cases.assigned_to)
                      AND u.tenant_id = cases.tenant_id
                    LIMIT 1
                )
                WHERE assigned_user_id IS NULL AND assigned_to <> ''
            """)


class CaseCreate(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(default="", max_length=10000)
    subject_address: str = Field(default="", max_length=160)
    network: str = Field(default="", max_length=80)
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    assigned_to: str = Field(default="", max_length=254)


class LegalHoldUpdate(BaseModel):
    legal_hold: bool


class CaseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=180)
    description: str | None = Field(default=None, max_length=10000)
    subject_address: str | None = Field(default=None, max_length=160)
    network: str | None = Field(default=None, max_length=80)
    status: str | None = Field(default=None, pattern="^(open|in_progress|pending_review|closed)$")
    priority: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")
    assigned_to: str | None = Field(default=None, max_length=254)
    reviewer_email: str | None = Field(default=None, max_length=254)


class NoteCreate(BaseModel):
    author: str = Field(default="", max_length=160)
    body: str = Field(min_length=1, max_length=10000)


class EvidenceCreate(BaseModel):
    evidence_type: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=180)
    reference: str = Field(default="", max_length=2000)
    description: str = Field(default="", max_length=5000)
    created_by: str = Field(default="", max_length=160)


def record_event(db: sqlite3.Connection, case_id: str, event_type: str,
                 actor: str, details: dict[str, Any], user: dict | None = None) -> None:
    db.execute(
        "INSERT INTO case_events VALUES (?, ?, ?, ?, ?, ?)",
        (str(uuid.uuid4()), case_id, event_type, actor,
         json.dumps(details, sort_keys=True), utc_now()),
    )
    audit.record(db, "case." + event_type, actor=user or {"email": actor},
                 target_type="case", target_id=case_id, details=details)


def can_edit_case(row: sqlite3.Row, user: dict) -> bool:
    return user["role"] == SUPER_ADMIN or user["id"] in (row["owner_user_id"], row["assigned_user_id"])


def ensure_case(db: sqlite3.Connection, case_id: str,
                user: dict | None = None, *, allow_reviewer: bool = False) -> sqlite3.Row:
    row = db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Investigation case not found")
    if user is not None:
        tenant_id = user.get("tenant_id", "default")
        can_edit = can_edit_case(row, user)
        can_review = allow_reviewer and user["id"] == row["reviewer_user_id"]
        denied = row["tenant_id"] != tenant_id or not (can_edit or can_review)
        if denied:
            # Record the denial durably, then answer exactly like a missing case
            # so case identifiers cannot be enumerated across permission boundaries.
            if db.in_transaction:
                db.rollback()
            audit.record(db, "case.access_denied", actor=user, outcome="denied",
                         target_type="case", target_id=case_id,
                         details={"reason": "tenant_boundary" if row["tenant_id"] != tenant_id else "not_owner_or_assignee"})
            db.commit()
            raise HTTPException(status_code=404, detail="Investigation case not found")
    return row


def case_payload(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["legal_hold"] = bool(item.get("legal_hold"))
    return item


def resolve_assignee(db: sqlite3.Connection, email: str, tenant_id: str, *, role_name: str = "Assignee") -> sqlite3.Row | None:
    email = email.strip()
    if not email:
        return None
    user = db.execute(
        "SELECT id,email FROM users WHERE lower(email)=lower(?) AND tenant_id=? AND is_active=1",
        (email, tenant_id),
    ).fetchone()
    if user is None:
        raise HTTPException(status_code=400, detail=f"{role_name} must be an active user in this tenant")
    return user


@router.post("", status_code=201)
def create_case(payload: CaseCreate, user=Depends(get_current_user)):
    now = utc_now()
    case_id = "AML-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:8].upper()
    tenant_id = user.get("tenant_id", "default")
    with connect() as db:
        assignee = None
        if payload.assigned_to:
            if user["role"] != SUPER_ADMIN:
                raise HTTPException(status_code=403, detail="Only the Super Admin can assign cases to other users")
            assignee = resolve_assignee(db, payload.assigned_to, tenant_id)
        db.execute("""
            INSERT INTO cases
            (id,title,description,subject_address,network,status,priority,assigned_to,
             created_at,updated_at,tenant_id,owner_user_id,assigned_user_id,retention_until,legal_hold)
            VALUES (?,?,?,?,?,'open',?,?,?,?,?,?,?,?,0)
        """, (case_id, payload.title, payload.description, payload.subject_address,
              payload.network, payload.priority, assignee["email"] if assignee else "",
              now, now, tenant_id, user["id"], assignee["id"] if assignee else None, retention_deadline(now)))
        record_event(db, case_id, "case_created", user["email"],
                     {"title": payload.title, "priority": payload.priority,
                      "assigned_user_id": assignee["id"] if assignee else None}, user=user)
        row = ensure_case(db, case_id, user)
    return case_payload(row)


@router.get("")
def list_cases(
    user=Depends(get_current_user),
    status: str | None = Query(default=None, pattern="^(open|in_progress|pending_review|closed)$"),
    priority: str | None = Query(default=None, pattern="^(low|medium|high|critical)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    clauses, params = ["tenant_id = ?"], [user.get("tenant_id", "default")]
    if user["role"] != SUPER_ADMIN:
        clauses.append("(owner_user_id = ? OR assigned_user_id = ? OR reviewer_user_id = ?)")
        params.extend([user["id"]] * 3)
    if status:
        clauses.append("status = ?"); params.append(status)
    if priority:
        clauses.append("priority = ?"); params.append(priority)
    where = " WHERE " + " AND ".join(clauses)
    with connect() as db:
        rows = db.execute("SELECT * FROM cases" + where +
                          " ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                          (*params, limit, offset)).fetchall()
        total = db.execute("SELECT COUNT(*) FROM cases" + where, params).fetchone()[0]
    return {"items": [case_payload(row) for row in rows],
            "total": total, "limit": limit, "offset": offset}


@router.get("/{case_id}")
def get_case(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        row = ensure_case(db, case_id, user, allow_reviewer=True)
        notes = db.execute("SELECT * FROM case_notes WHERE case_id=? ORDER BY created_at", (case_id,)).fetchall()
        evidence = db.execute("SELECT * FROM case_evidence WHERE case_id=? ORDER BY created_at", (case_id,)).fetchall()
        events = db.execute("SELECT * FROM case_events WHERE case_id=? ORDER BY created_at", (case_id,)).fetchall()
        from app.evidence_vault import list_case_files
        files = list_case_files(db, case_id)
    result = case_payload(row)
    result.update({"can_edit": can_edit_case(row, user), "notes": [dict(x) for x in notes], "evidence_files": files,
                   "evidence": [dict(x) for x in evidence],
                   "events": [{**dict(x), "details": json.loads(x["details_json"])} for x in events]})
    return result


@router.patch("/{case_id}")
def update_case(case_id: str, payload: CaseUpdate, user=Depends(get_current_user)):
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No case fields supplied for update")
    with connect() as db:
        old = ensure_case(db, case_id, user)
        if old["status"] == "closed" and changes.get("status") != "open" and set(changes) != {"reviewer_email"}:
            raise HTTPException(status_code=409, detail="Closed cases must be reopened before editing")
        if "assigned_to" in changes:
            if user["role"] != SUPER_ADMIN:
                raise HTTPException(status_code=403, detail="Only the Super Admin can reassign cases")
            assignee = resolve_assignee(db, changes["assigned_to"] or "", user.get("tenant_id", "default"))
            changes["assigned_user_id"] = assignee["id"] if assignee else None
            changes["assigned_to"] = assignee["email"] if assignee else ""
        if "reviewer_email" in changes:
            if user["role"] != SUPER_ADMIN:
                raise HTTPException(status_code=403, detail="Only the Super Admin can designate a case reviewer")
            reviewer = resolve_assignee(db, changes["reviewer_email"], old["tenant_id"], role_name="Reviewer")
            changes["reviewer_user_id"] = reviewer["id"] if reviewer else None
            changes["reviewer_email"] = reviewer["email"] if reviewer else ""
        if changes.get("status") == "closed":
            changes["closed_at"] = utc_now()
        elif changes.get("status") == "open":
            changes["closed_at"] = None
        changes["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in changes)
        db.execute(f"UPDATE cases SET {assignments} WHERE id = ?", (*changes.values(), case_id))
        record_event(db, case_id, "case_updated", user["email"],
                     {"changed_fields": sorted(changes.keys())}, user=user)
        if "reviewer_user_id" in changes and changes["reviewer_user_id"] != old["reviewer_user_id"]:
            record_event(db, case_id, "reviewer_changed", user["email"],
                         {"previous_user_id": old["reviewer_user_id"], "reviewer_user_id": changes["reviewer_user_id"]}, user=user)
        row = ensure_case(db, case_id, user)
    return case_payload(row)


@router.patch("/{case_id}/legal-hold")
def set_case_legal_hold(case_id: str, payload: LegalHoldUpdate,
                        user=Depends(require_roles(SUPER_ADMIN)),
                        _step_up=Depends(require_recent_authentication)):
    with connect() as db:
        case = ensure_case(db, case_id, user)
        db.execute("UPDATE cases SET legal_hold=?, updated_at=? WHERE id=?",
                   (int(payload.legal_hold), utc_now(), case_id))
        record_event(db, case_id, "case_legal_hold_changed", user["email"],
                     {"legal_hold": payload.legal_hold}, user=user)
        row = ensure_case(db, case_id, user)
    return case_payload(row)


@router.post("/{case_id}/deletion-request", status_code=202)
def request_case_deletion(case_id: str, user=Depends(require_roles(SUPER_ADMIN)),
                          _step_up=Depends(require_recent_authentication)):
    with connect() as db:
        case = ensure_case(db, case_id, user)
        if case["status"] != "closed":
            raise HTTPException(status_code=409, detail="Only closed cases are eligible for a deletion request")
        if case["legal_hold"]:
            raise HTTPException(status_code=409, detail="Case is under legal hold")
        if not case["retention_until"] or not retention_expired(case["retention_until"]):
            raise HTTPException(status_code=409, detail="Case is still within its retention period")
        if case["deletion_requested_at"]:
            raise HTTPException(status_code=409, detail="A deletion request is already pending")
        requested_at = utc_now()
        db.execute("UPDATE cases SET deletion_requested_at=?, deletion_requested_by=?, updated_at=? WHERE id=?",
                   (requested_at, user["email"], requested_at, case_id))
        record_event(db, case_id, "case_deletion_requested", user["email"],
                     {"retention_until": case["retention_until"], "physical_deletion": False}, user=user)
        updated = ensure_case(db, case_id, user)
    return {"status": "deletion_requested", "physical_deletion": False, "case": case_payload(updated)}


@router.post("/{case_id}/notes", status_code=201)
def add_note(case_id: str, payload: NoteCreate, user=Depends(get_current_user)):
    now, note_id = utc_now(), str(uuid.uuid4())
    with connect() as db:
        ensure_case(db, case_id, user)
        db.execute("INSERT INTO case_notes (id, case_id, author, body, created_at) VALUES (?,?,?,?,?)",
                   (note_id, case_id, user["email"], payload.body, now))
        db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now, case_id))
        record_event(db, case_id, "note_added", user["email"], {"note_id": note_id}, user=user)
        return dict(db.execute("SELECT * FROM case_notes WHERE id=?", (note_id,)).fetchone())


@router.post("/{case_id}/evidence", status_code=201)
def add_evidence(case_id: str, payload: EvidenceCreate, user=Depends(get_current_user)):
    now, evidence_id = utc_now(), str(uuid.uuid4())
    with connect() as db:
        ensure_case(db, case_id, user)
        db.execute("INSERT INTO case_evidence VALUES (?,?,?,?,?,?,?,?)",
                   (evidence_id, case_id, payload.evidence_type, payload.label,
                    payload.reference, payload.description, user["email"], now))
        db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now, case_id))
        record_event(db, case_id, "evidence_added", user["email"],
                     {"evidence_id": evidence_id, "evidence_type": payload.evidence_type}, user=user)
        return dict(db.execute("SELECT * FROM case_evidence WHERE id=?", (evidence_id,)).fetchone())


@router.get("/{case_id}/events")
def get_case_events(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_case(db, case_id, user)
        rows = db.execute("SELECT * FROM case_events WHERE case_id=? ORDER BY created_at", (case_id,)).fetchall()
    return [{"id": r["id"], "case_id": r["case_id"], "event_type": r["event_type"],
             "actor": r["actor"], "details": json.loads(r["details_json"]),
             "created_at": r["created_at"]} for r in rows]
