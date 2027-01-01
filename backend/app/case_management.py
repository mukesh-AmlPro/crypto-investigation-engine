"""Tenant-aware AMLPro investigation case management API.

Investigators edit cases they own or are assigned. A designated reviewer can
read the case. The Super Admin manages assignments within their tenant.
"""
import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from app import audit
from app.auth import get_current_user, require_recent_authentication, require_roles
from app.roles import SUPER_ADMIN
from app.retention import retention_deadline, retention_expired
from app.db import connect as _shared_connect
from pydantic import BaseModel, Field, field_validator

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "amlpro_cases.sqlite3"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db_path() -> Path:
    return Path(os.getenv("AMLPRO_CASES_DB_PATH", str(DEFAULT_DB)))


def connect() -> sqlite3.Connection:
    return _shared_connect()


def ensure_evidence_metadata_schema(db: sqlite3.Connection) -> None:
    """Additive migration for provenance metadata on legacy case evidence rows."""
    columns = {row["name"] for row in db.execute("PRAGMA table_info(case_evidence)")}
    additions = {
        "source": "TEXT NOT NULL DEFAULT ''",
        "source_url": "TEXT NOT NULL DEFAULT ''",
        "captured_at": "TEXT",
        "retrieved_at": "TEXT",
        "published_at": "TEXT",
        "verification_status": "TEXT NOT NULL DEFAULT 'unverified'",
        "limitations": "TEXT NOT NULL DEFAULT ''",
        "linked_findings_json": "TEXT NOT NULL DEFAULT '[]'",
    }
    for name, declaration in additions.items():
        if name not in columns:
            db.execute(f"ALTER TABLE case_evidence ADD COLUMN {name} {declaration}")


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
        ensure_evidence_metadata_schema(db)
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
    # Retained for request compatibility; the server always records the authenticated analyst.
    created_by: str = Field(default="", max_length=160)
    source: str = Field(default="", max_length=300)
    source_url: str = Field(default="", max_length=1000)
    captured_at: datetime | None = None
    published_at: datetime | None = None
    limitations: str = Field(default="", max_length=3000)
    linked_findings: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("source", "limitations")
    @classmethod
    def normalize_provenance_text(cls, value: str) -> str:
        return " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())

    @field_validator("source_url")
    @classmethod
    def safe_source_url(cls, value: str) -> str:
        value = value.strip()
        if not value:
            return value
        try:
            parsed = urlsplit(value)
            safe = (parsed.scheme.lower() in {"http", "https"} and bool(parsed.hostname)
                    and parsed.username is None and parsed.password is None
                    and not parsed.query and not parsed.fragment)
        except ValueError:
            safe = False
        if not safe:
            raise ValueError("source_url must be an HTTP(S) URL without credentials, query, or fragment")
        return value

    @field_validator("captured_at", "published_at")
    @classmethod
    def source_times_require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("source-reported timestamps must include a timezone")
        return value

    @field_validator("linked_findings")
    @classmethod
    def finding_ids_are_bounded_identifiers(cls, values: list[str]) -> list[str]:
        import re
        cleaned = []
        for value in values:
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,160}", value):
                raise ValueError("linked_findings must contain bounded finding identifiers")
            if value not in cleaned:
                cleaned.append(value)
        return cleaned



def _evidence_timestamp(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value is not None else None


def insert_case_evidence(db: sqlite3.Connection, *, evidence_id: str, case_id: str,
                         evidence_type: str, label: str, reference: str = "",
                         description: str = "", created_by: str = "", created_at: str | None = None,
                         source: str = "", source_url: str = "", captured_at: str | None = None,
                         retrieved_at: str | None = None, published_at: str | None = None,
                         verification_status: str = "unverified", limitations: str = "",
                         linked_findings: list[str] | None = None) -> None:
    now = created_at or utc_now()
    db.execute(
        """INSERT INTO case_evidence
           (id,case_id,evidence_type,label,reference,description,created_by,created_at,
            source,source_url,captured_at,retrieved_at,published_at,verification_status,
            limitations,linked_findings_json)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (evidence_id, case_id, evidence_type, label, reference, description, created_by, now,
         source, source_url, captured_at, retrieved_at or now, published_at, verification_status,
         limitations, json.dumps(linked_findings or [], separators=(",", ":"))),
    )


def case_evidence_payload(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    try:
        linked = json.loads(item.pop("linked_findings_json", "[]"))
    except (TypeError, ValueError):
        linked = []
    item["linked_findings"] = linked if isinstance(linked, list) else []
    return item


def _finding_belongs_to_case(db: sqlite3.Connection, case_id: str, finding_id: str) -> bool:
    tables = {row["name"] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('case_assistant_runs','case_assistant_reviews')")}
    if tables != {"case_assistant_runs", "case_assistant_reviews"}:
        return False
    return db.execute(
        """SELECT 1 FROM case_assistant_reviews r
           JOIN case_assistant_runs a ON a.id=r.run_id
           WHERE r.finding_id=? AND r.case_id=? AND a.case_id=? AND r.decision='accepted' LIMIT 1""",
        (finding_id, case_id, case_id),
    ).fetchone() is not None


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
    if user["role"] == SUPER_ADMIN or user["id"] in (row["owner_user_id"], row["assigned_user_id"]):
        return True
    from app.case_members import member_access_standalone
    return row["tenant_id"] == user.get("tenant_id", "default") and member_access_standalone(row["id"], user["id"]) == "editor"


def ensure_case(db: sqlite3.Connection, case_id: str,
                user: dict | None = None, *, allow_reviewer: bool = False) -> sqlite3.Row:
    row = db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Investigation case not found")
    if user is not None:
        tenant_id = user.get("tenant_id", "default")
        can_edit = can_edit_case(row, user)
        can_review = allow_reviewer and user["id"] == row["reviewer_user_id"]
        if allow_reviewer and not can_review and not can_edit:
            from app.case_members import member_access
            can_review = member_access(db, case_id, user["id"]) == "viewer"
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
        from app.case_members import ensure_schema as ensure_members
        with connect() as mdb:
            ensure_members(mdb)
        clauses.append("(owner_user_id = ? OR assigned_user_id = ? OR reviewer_user_id = ? "
                       "OR id IN (SELECT case_id FROM case_members WHERE user_id = ?))")
        params.extend([user["id"]] * 4)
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
                   "evidence": [case_evidence_payload(x) for x in evidence],
                   "events": [{**dict(x), "details": json.loads(x["details_json"])} for x in events]})
    return result


@router.patch("/{case_id}")
def update_case(case_id: str, payload: CaseUpdate, user=Depends(get_current_user)):
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No case fields supplied for update")
    with connect() as db:
        # Serialize closure and reviewer reassignment with decision and sign-off writes.
        if changes.get("status") == "closed":
            from app.case_report import ensure_schema as ensure_report_schema
            ensure_report_schema(db, decision_write=True)
        else:
            db.execute("BEGIN IMMEDIATE")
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
            latest = db.execute("""
                SELECT d.origin, d.actor_user_id, r.outcome, r.reviewer_user_id
                FROM case_decisions d
                LEFT JOIN case_decision_reviews r ON r.decision_id = d.id
                WHERE d.case_id = ? ORDER BY d.rowid DESC LIMIT 1
            """, (case_id,)).fetchone()
            reviewer = changes.get("reviewer_user_id", old["reviewer_user_id"])
            if latest and (
                latest["origin"] != "analyst" or not latest["actor_user_id"]
                or latest["outcome"] != "approved" or not reviewer
                or latest["reviewer_user_id"] != reviewer or latest["actor_user_id"] == reviewer
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Closing requires the designated reviewer’s approval of the latest decision. "
                           "Record a new decision if the previous one was returned, legacy or reviewed by someone else.",
                )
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
    if payload.evidence_type.strip().casefold() == "osint wallet document":
        raise HTTPException(status_code=422, detail="Submit the matching document to cite it.")
    return _save_evidence(case_id, payload, user)


def add_wallet_document(case_id, result, digest, user):
    from app.intel import wallet_mentions

    payload = EvidenceCreate(**wallet_mentions.document_citation(result, digest))
    return _save_evidence(case_id, payload, user)


def _save_evidence(case_id: str, payload: EvidenceCreate, user: dict):
    now, evidence_id = utc_now(), str(uuid.uuid4())
    with connect() as db:
        case = ensure_case(db, case_id, user)
        kind = payload.evidence_type.strip().casefold()
        if kind in ("osint wallet mention", "osint wallet document"):
            from app import features
            from app.intel import osint, wallet_mentions
            if not features.is_enabled(db, user.get("tenant_id", "default"), "osint"):
                raise HTTPException(status_code=403, detail="OSINT is disabled.")
            if case["status"] == "closed":
                raise HTTPException(status_code=409, detail="Choose an open case.")
            if kind == "osint wallet mention":
                payload = EvidenceCreate(**wallet_mentions.citation(payload.reference, osint.disabled_sources()))
        for finding_id in payload.linked_findings:
            if not _finding_belongs_to_case(db, case_id, finding_id):
                raise HTTPException(status_code=422, detail="One or more linked findings are unavailable for this case")
        insert_case_evidence(
            db, evidence_id=evidence_id, case_id=case_id, evidence_type=payload.evidence_type,
            label=payload.label, reference=payload.reference, description=payload.description,
            created_by=user["email"], created_at=now, source=payload.source,
            source_url=payload.source_url, captured_at=_evidence_timestamp(payload.captured_at),
            retrieved_at=now, published_at=_evidence_timestamp(payload.published_at),
            verification_status="unverified", limitations=payload.limitations,
            linked_findings=payload.linked_findings)
        db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now, case_id))
        record_event(db, case_id, "evidence_added", user["email"],
                     {"evidence_id": evidence_id, "evidence_type": payload.evidence_type,
                      "source": payload.source, "linked_findings_count": len(payload.linked_findings)}, user=user)
        return case_evidence_payload(db.execute(
            "SELECT * FROM case_evidence WHERE id=?", (evidence_id,)).fetchone())


@router.get("/{case_id}/events")
def get_case_events(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_case(db, case_id, user)
        rows = db.execute("SELECT * FROM case_events WHERE case_id=? ORDER BY created_at", (case_id,)).fetchall()
    return [{"id": r["id"], "case_id": r["case_id"], "event_type": r["event_type"],
             "actor": r["actor"], "details": json.loads(r["details_json"]),
             "created_at": r["created_at"]} for r in rows]
