"""Expiring evidence submission links (roadmap S1.12.03).

A case owner or editor creates a link that lets an outside party (for example a victim or their lawyer) upload
files into one case without an AMLPro account. The secret is shown once and only its SHA-256 is stored. A link
expires (1 hour to 14 days), allows a fixed number of files (1-20), can be revoked at any time and never reveals
the case title, other evidence or anything about the investigation. The page keeps the secret in the URL fragment
and sends it in a header, so it is not written to server access logs.

Uploads go through the same size, type, malware and organisation storage checks as analyst uploads, are labelled
as unverified external submissions, attributed to the link (not to a person), and recorded as case events.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect
from app.public_site import _client_hash

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
public_router = APIRouter(prefix="/api/v1/public/evidence-submissions", tags=["Public website"])
MAX_HOURS = 14 * 24
HOURLY_UPLOADS_PER_CLIENT = 20


def _now():
    return datetime.now(timezone.utc)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_submission_links (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, tenant_id TEXT NOT NULL, token_sha256 TEXT NOT NULL UNIQUE,
        instructions TEXT NOT NULL DEFAULT '', max_files INTEGER NOT NULL, used_files INTEGER NOT NULL DEFAULT 0,
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL, revoked_at TEXT, revoked_by TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS case_submission_uploads (
        id TEXT PRIMARY KEY, link_id TEXT NOT NULL, client_hash TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_submission_uploads_client ON case_submission_uploads(client_hash, created_at)")


def _public(row) -> dict:
    out = {k: row[k] for k in row.keys() if k != "token_sha256"}
    out["active"] = row["revoked_at"] is None and row["expires_at"] > _now().isoformat() and row["used_files"] < row["max_files"]
    return out


class LinkIn(BaseModel):
    model_config = {"extra": "forbid"}
    expires_hours: int = Field(default=72, ge=1, le=MAX_HOURS)
    max_files: int = Field(default=5, ge=1, le=20)
    instructions: str = Field(default="", max_length=1000)


@router.post("/{case_id}/submission-links", status_code=201)
def create_link(case_id: str, payload: LinkIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    token = secrets.token_urlsafe(32)
    with connect() as db:
        ensure_schema(db)
        case = ensure_case(db, case_id, user)      # owner, assignee, editor or Super Admin; viewers cannot
        if case["status"] == "closed":
            raise HTTPException(status_code=409, detail="Closed cases must be reopened before collecting evidence")
        lid, now = str(uuid.uuid4()), _now()
        db.execute("""INSERT INTO case_submission_links (id,case_id,tenant_id,token_sha256,instructions,max_files,created_by,
                      created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                   (lid, case_id, case["tenant_id"], _hash(token), payload.instructions.strip(), payload.max_files,
                    user["email"], now.isoformat(), (now + timedelta(hours=payload.expires_hours)).isoformat()))
        record_event(db, case_id, "submission_link_created", user["email"],
                     {"link_id": lid, "expires_hours": payload.expires_hours, "max_files": payload.max_files}, user)
        row = db.execute("SELECT * FROM case_submission_links WHERE id=?", (lid,)).fetchone()
    return _public(row) | {"path": "/submit#" + token,
                           "note": "Copy this link now: it is shown only once. Send it only to the person who should upload."}


@router.get("/{case_id}/submission-links")
def list_links(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        rows = db.execute("SELECT * FROM case_submission_links WHERE case_id=? ORDER BY created_at DESC", (case_id,)).fetchall()
    return {"items": [_public(r) for r in rows]}


@router.delete("/{case_id}/submission-links/{link_id}")
def revoke_link(case_id: str, link_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        row = db.execute("SELECT * FROM case_submission_links WHERE id=? AND case_id=?", (link_id, case_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Submission link not found")
        if row["revoked_at"] is None:
            db.execute("UPDATE case_submission_links SET revoked_at=?, revoked_by=? WHERE id=?", (_now().isoformat(), user["email"], link_id))
            record_event(db, case_id, "submission_link_revoked", user["email"], {"link_id": link_id}, user)
        return _public(db.execute("SELECT * FROM case_submission_links WHERE id=?", (link_id,)).fetchone())


def _active_link(db, token: str | None):
    if not token or len(token) > 200:
        raise HTTPException(status_code=404, detail="This link is not valid. Ask the investigator for a new one.")
    ensure_schema(db)
    row = db.execute("SELECT * FROM case_submission_links WHERE token_sha256=?", (_hash(token),)).fetchone()
    if row is None or not _public(row)["active"]:
        raise HTTPException(status_code=404, detail="This link is not valid, has expired or was used up. Ask the investigator for a new one.")
    return row


@public_router.get("")
def link_info(x_submission_token: str | None = Header(default=None)):
    with connect() as db:
        row = _active_link(db, x_submission_token)
    return {"instructions": row["instructions"], "expires_at": row["expires_at"],
            "files_remaining": row["max_files"] - row["used_files"]}


@public_router.post("", status_code=201)
async def submit(request: Request, file: UploadFile = File(...), description: str = Form(default="", max_length=2000),
                 consent: bool = Form(default=False), x_submission_token: str | None = Header(default=None)):
    from app.case_management import ensure_case
    from app.evidence_vault import store_evidence_upload
    if consent is not True:
        raise HTTPException(status_code=422, detail="Please confirm you are allowed to share this file")
    client = _client_hash(request)
    with connect() as db:
        link = _active_link(db, x_submission_token)
        since = (_now() - timedelta(hours=1)).isoformat()
        if db.execute("SELECT COUNT(*) FROM case_submission_uploads WHERE client_hash=? AND created_at>=?",
                      (client, since)).fetchone()[0] >= HOURLY_UPLOADS_PER_CLIENT:
            raise HTTPException(status_code=429, detail="Too many uploads from this connection. Please try again later.")
        case = ensure_case(db, link["case_id"])
        if case["status"] == "closed":
            raise HTTPException(status_code=404, detail="This link is no longer accepting files.")
    actor = {"id": "submission-link:" + link["id"], "email": "external submission (link " + link["id"][:8] + ")",
             "role": "external_submitter", "tenant_id": link["tenant_id"]}

    def recheck(db):
        row = db.execute("SELECT * FROM case_submission_links WHERE id=?", (link["id"],)).fetchone()
        if row is None or not _public(row)["active"]:
            raise HTTPException(status_code=404, detail="This link expired or was used up while uploading.")
        db.execute("UPDATE case_submission_links SET used_files=used_files+1 WHERE id=?", (link["id"],))
        db.execute("INSERT INTO case_submission_uploads VALUES (?,?,?,?)", (str(uuid.uuid4()), link["id"], client, _now().isoformat()))

    stored = await store_evidence_upload(
        link["case_id"], case, file, "[External submission, unverified] " + (file.filename or "file")[:120],
        ("Submitted through an expiring link. Not verified by an investigator. " + description.strip())[:5000],
        actor, recheck=recheck, event_type="external_evidence_submitted", extra_details={"link_id": link["id"]})
    return {"status": "received", "sha256": stored["sha256"], "size_bytes": stored["size_bytes"],
            "message": "Thank you. The file was received and will be reviewed by the investigator. Keep your original copy."}
