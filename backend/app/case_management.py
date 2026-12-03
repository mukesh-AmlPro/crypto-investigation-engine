"""SQLite-backed AMLPro investigation case management API.

Audit events are append-only through this API, but this is not a tamper-proof
or cryptographically signed evidence store.
"""
import json
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "amlpro_cases.sqlite3"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db_path() -> Path:
    return Path(os.getenv("AMLPRO_CASES_DB_PATH", str(DEFAULT_DB)))


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_case_store() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS cases (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            subject_address TEXT NOT NULL DEFAULT '',
            network TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            priority TEXT NOT NULL DEFAULT 'medium',
            assigned_to TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            closed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS case_notes (
            id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL REFERENCES cases(id),
            author TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS case_evidence (
            id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL REFERENCES cases(id),
            evidence_type TEXT NOT NULL,
            label TEXT NOT NULL,
            reference TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS case_events (
            id TEXT PRIMARY KEY,
            case_id TEXT NOT NULL REFERENCES cases(id),
            event_type TEXT NOT NULL,
            actor TEXT NOT NULL,
            details_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_cases_updated ON cases(updated_at DESC);
        CREATE INDEX IF NOT EXISTS idx_notes_case ON case_notes(case_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_evidence_case ON case_evidence(case_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_events_case ON case_events(case_id, created_at);
        """)


def require_case_access(x_amlpro_api_key: str | None = Header(default=None)) -> None:
    configured = os.getenv("AMLPRO_CASES_API_KEY", "").strip()
    environment = os.getenv("ENVIRONMENT", "development").lower()
    if not configured:
        if environment in {"production", "prod"}:
            raise HTTPException(status_code=503, detail="Case API is disabled until AMLPRO_CASES_API_KEY is configured")
        return
    if not x_amlpro_api_key or not secrets.compare_digest(x_amlpro_api_key, configured):
        raise HTTPException(status_code=401, detail="A valid X-AMLPro-API-Key header is required")


class CaseCreate(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(default="", max_length=10000)
    subject_address: str = Field(default="", max_length=160)
    network: str = Field(default="", max_length=80)
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    assigned_to: str = Field(default="", max_length=160)


class CaseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=180)
    description: str | None = Field(default=None, max_length=10000)
    subject_address: str | None = Field(default=None, max_length=160)
    network: str | None = Field(default=None, max_length=80)
    status: str | None = Field(default=None, pattern="^(open|in_progress|pending_review|closed)$")
    priority: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")
    assigned_to: str | None = Field(default=None, max_length=160)


class NoteCreate(BaseModel):
    author: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=10000)


class EvidenceCreate(BaseModel):
    evidence_type: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=180)
    reference: str = Field(default="", max_length=2000)
    description: str = Field(default="", max_length=5000)
    created_by: str = Field(default="", max_length=160)


def record_event(db: sqlite3.Connection, case_id: str, event_type: str, actor: str, details: dict[str, Any]) -> None:
    db.execute(
        "INSERT INTO case_events VALUES (?, ?, ?, ?, ?, ?)",
        (str(uuid.uuid4()), case_id, event_type, actor, json.dumps(details, sort_keys=True), utc_now()),
    )


def ensure_case(db: sqlite3.Connection, case_id: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Investigation case not found")
    return row


def case_payload(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


@router.post("", status_code=201, dependencies=[Depends(require_case_access)])
def create_case(payload: CaseCreate):
    now = utc_now()
    case_id = "AML-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:8].upper()
    values = payload.model_dump()
    with connect() as db:
        db.execute(
            """INSERT INTO cases
            (id,title,description,subject_address,network,status,priority,assigned_to,created_at,updated_at)
            VALUES (?,?,?,?,?,'open',?,?,?,?)""",
            (case_id, values["title"], values["description"], values["subject_address"], values["network"],
             values["priority"], values["assigned_to"], now, now),
        )
        record_event(db, case_id, "case_created", "system", {"title": values["title"], "priority": values["priority"]})
        row = ensure_case(db, case_id)
    return case_payload(row)


@router.get("", dependencies=[Depends(require_case_access)])
def list_cases(
    status: str | None = Query(default=None, pattern="^(open|in_progress|pending_review|closed)$"),
    priority: str | None = Query(default=None, pattern="^(low|medium|high|critical)$"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    clauses, params = [], []
    if status:
        clauses.append("status = ?"); params.append(status)
    if priority:
        clauses.append("priority = ?"); params.append(priority)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with connect() as db:
        rows = db.execute("SELECT * FROM cases" + where + " ORDER BY updated_at DESC LIMIT ? OFFSET ?", (*params, limit, offset)).fetchall()
        total = db.execute("SELECT COUNT(*) FROM cases" + where, params).fetchone()[0]
    return {"items": [case_payload(row) for row in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{case_id}", dependencies=[Depends(require_case_access)])
def get_case(case_id: str):
    with connect() as db:
        row = ensure_case(db, case_id)
        notes = db.execute("SELECT * FROM case_notes WHERE case_id = ? ORDER BY created_at", (case_id,)).fetchall()
        evidence = db.execute("SELECT * FROM case_evidence WHERE case_id = ? ORDER BY created_at", (case_id,)).fetchall()
        events = db.execute("SELECT * FROM case_events WHERE case_id = ? ORDER BY created_at", (case_id,)).fetchall()
    result = case_payload(row)
    result.update({
        "notes": [dict(x) for x in notes],
        "evidence": [dict(x) for x in evidence],
        "events": [{**dict(x), "details": json.loads(x["details_json"])} for x in events],
    })
    return result


@router.patch("/{case_id}", dependencies=[Depends(require_case_access)])
def update_case(case_id: str, payload: CaseUpdate):
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No case fields supplied for update")
    with connect() as db:
        old = ensure_case(db, case_id)
        if old["status"] == "closed" and changes.get("status") != "open":
            raise HTTPException(status_code=409, detail="Closed cases must be reopened before editing")
        if changes.get("status") == "closed":
            changes["closed_at"] = utc_now()
        elif changes.get("status") == "open":
            changes["closed_at"] = None
        changes["updated_at"] = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in changes)
        db.execute(f"UPDATE cases SET {assignments} WHERE id = ?", (*changes.values(), case_id))
        record_event(db, case_id, "case_updated", "system", {"changed_fields": sorted(changes.keys())})
        row = ensure_case(db, case_id)
    return case_payload(row)


@router.post("/{case_id}/notes", status_code=201, dependencies=[Depends(require_case_access)])
def add_note(case_id: str, payload: NoteCreate):
    now, note_id = utc_now(), str(uuid.uuid4())
    with connect() as db:
        ensure_case(db, case_id)
        db.execute("INSERT INTO case_notes VALUES (?,?,?,?,?)", (note_id, case_id, payload.author, payload.body, now))
        db.execute("UPDATE cases SET updated_at = ? WHERE id = ?", (now, case_id))
        record_event(db, case_id, "note_added", payload.author, {"note_id": note_id})
        return dict(db.execute("SELECT * FROM case_notes WHERE id = ?", (note_id,)).fetchone())


@router.post("/{case_id}/evidence", status_code=201, dependencies=[Depends(require_case_access)])
def add_evidence(case_id: str, payload: EvidenceCreate):
    now, evidence_id = utc_now(), str(uuid.uuid4())
    with connect() as db:
        ensure_case(db, case_id)
        db.execute("INSERT INTO case_evidence VALUES (?,?,?,?,?,?,?,?)",
                   (evidence_id, case_id, payload.evidence_type, payload.label, payload.reference,
                    payload.description, payload.created_by, now))
        db.execute("UPDATE cases SET updated_at = ? WHERE id = ?", (now, case_id))
        record_event(db, case_id, "evidence_added", payload.created_by or "system", {"evidence_id": evidence_id, "evidence_type": payload.evidence_type})
        return dict(db.execute("SELECT * FROM case_evidence WHERE id = ?", (evidence_id,)).fetchone())


@router.get("/{case_id}/events", dependencies=[Depends(require_case_access)])
def get_case_events(case_id: str):
    with connect() as db:
        ensure_case(db, case_id)
        rows = db.execute("SELECT * FROM case_events WHERE case_id = ? ORDER BY created_at", (case_id,)).fetchall()
    return [{"id": r["id"], "case_id": r["case_id"], "event_type": r["event_type"],
             "actor": r["actor"], "details": json.loads(r["details_json"]), "created_at": r["created_at"]} for r in rows]
