"""Shared investigations (master prompt section 29).

* The owner of a saved investigation creates a read-only share link.
* What is shared is a frozen copy made at share time: title, network, subject
  address, investigation summary and graph snapshot. Case links and data are
  never included; investigator notes only when the owner ticks "include notes".
* Links expire (1 hour to the Super Admin's maximum, default 30 days), can have a
  password, carry a watermark, and can be revoked by the owner or the Super Admin.
* The token is shown once and only its SHA-256 hash is stored. The viewer page
  keeps it in the URL fragment (#...), which browsers never send to servers.
* Invalid, expired, revoked and unknown links all get the same answer, so links
  cannot be probed. Password attempts are limited per link.
* Every view and every refused view is written to the audit trail.
"""
import hashlib
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app import audit, platform_settings, release_gate
from app.auth import get_current_user, hash_password, verify_password
from app.db import connect
from app.intel.workspace import ensure_schema as ensure_workspace_schema
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/shares", tags=["Shared investigations"])
public_router = APIRouter(prefix="/api/v1/public/share", tags=["Shared investigation viewer (public)"])
INVALID = "This share link is invalid, expired or has been revoked."
MAX_PASSWORD_ATTEMPTS = 5
LOCK_MINUTES = 15
MAX_GRAPH_NODES = 500
MAX_GRAPH_EDGES = 2000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_schema(db):
    ensure_workspace_schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS investigation_shares (
        id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, investigation_id TEXT NOT NULL,
        tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL, owner_name TEXT NOT NULL,
        content_json TEXT NOT NULL, content_sha256 TEXT NOT NULL,
        password_salt TEXT, password_hash TEXT, failed_attempts INTEGER NOT NULL DEFAULT 0, locked_until TEXT,
        include_notes INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
        revoked_at TEXT, revoked_by TEXT, view_count INTEGER NOT NULL DEFAULT 0, last_viewed_at TEXT)""")


def _graph_snapshot(graph: dict) -> dict:
    """Normalise auto-trace and fund-flow-canvas graphs to nodes + edges, keeping only display fields."""
    nodes, edges = [], []
    for n in (graph.get("nodes") or [])[:MAX_GRAPH_NODES]:
        if not isinstance(n, dict) or not n.get("address"):
            continue
        labels = [l.get("label") if isinstance(l, dict) else str(l) for l in (n.get("labels") or [])][:10]
        nodes.append({"address": str(n["address"])[:160], "network": n.get("net") or graph.get("network"),
                      "hop": n.get("hop"), "role": n.get("role"), "labels": [l for l in labels if l],
                      "sanctions": n.get("sanctions"), "flagged": bool(n.get("flagged")),
                      "name": n.get("name") if isinstance(n.get("name"), str) else None})
    raw_edges = graph.get("edges") or graph.get("transfers") or []
    for e in raw_edges[:MAX_GRAPH_EDGES]:
        if not isinstance(e, dict):
            continue
        edges.append({"from": e.get("from") or e.get("from_address"), "to": e.get("to") or e.get("to_address"),
                      "tx_hash": e.get("tx_hash"), "asset": e.get("asset"), "amount": e.get("amount"),
                      "timestamp": e.get("timestamp"), "hop": e.get("hop")})
    return {"nodes": nodes, "edges": edges, "kind": graph.get("kind") or "trace",
            "truncated": len(graph.get("nodes") or []) > MAX_GRAPH_NODES or len(raw_edges) > MAX_GRAPH_EDGES}


class ShareCreate(BaseModel):
    model_config = {"extra": "forbid"}
    investigation_id: str = Field(min_length=4, max_length=80)
    expires_in_hours: int = Field(default=168, ge=1)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    include_notes: bool = False


@router.post("", status_code=201)
def create_share(payload: ShareCreate, request: Request, user=Depends(get_current_user)):
    max_days = platform_settings.get("share_max_days")
    if max_days <= 0:
        raise HTTPException(status_code=403, detail="Sharing is turned off by the Super Admin")
    if payload.expires_in_hours > max_days * 24:
        raise HTTPException(status_code=422, detail=f"Links can last at most {max_days} days")
    with connect() as db:
        ensure_schema(db)
        inv = db.execute("SELECT * FROM investigations WHERE id=? AND owner_user_id=?",
                         (payload.investigation_id, user["id"])).fetchone()
        if inv is None:
            raise HTTPException(status_code=404, detail="Investigation not found")
        snapshot = json.loads(inv["snapshot_json"] or "{}")
        content = {
            "title": inv["title"], "network": inv["network"], "address": inv["address"], "investigation_id": inv["id"],
            "saved_at": inv["updated_at"],
            "summary": {k: snapshot[k] for k in ("trace_summary", "exposures", "canvas_summary") if k in snapshot},
            "graph": _graph_snapshot(json.loads(inv["graph_json"] or "{}")),
            "notes": inv["notes"] if payload.include_notes else None,
            "statement": "Read-only copy made when the link was created. Fund movement does not establish ownership or "
                         "control. Labels and screening reflect AMLPro data at that time.",
        }
        body = json.dumps(content, sort_keys=True, default=str)
        release_gate.gate(db, user, "share", inv["id"], content, title=inv["title"], case_id=release_gate.case_of_investigation(db, inv["id"]),
                          sha=hashlib.sha256(body.encode()).hexdigest())
        token = secrets.token_urlsafe(32)
        share_id = "SHR-" + uuid.uuid4().hex[:10].upper()
        salt = digest = None
        if payload.password:
            salt, digest = hash_password(payload.password)
        created, expires = _now(), _now() + timedelta(hours=payload.expires_in_hours)
        db.execute("""INSERT INTO investigation_shares (id,token_hash,investigation_id,tenant_id,owner_user_id,owner_name,content_json,
                      content_sha256,password_salt,password_hash,include_notes,created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (share_id, hashlib.sha256(token.encode()).hexdigest(), inv["id"], inv["tenant_id"], user["id"],
                    user.get("display_name") or user["email"], body, hashlib.sha256(body.encode()).hexdigest(), salt, digest,
                    int(payload.include_notes), created.isoformat(), expires.isoformat()))
        audit.record(db, "share.created", actor=user, target_type="investigation", target_id=inv["id"],
                     details={"share_id": share_id, "expires_at": expires.isoformat(), "password": bool(payload.password),
                              "include_notes": payload.include_notes})
    return {"id": share_id, "token": token, "path": f"/dashboard/share.html#{token}", "expires_at": expires.isoformat(),
            "password_protected": bool(payload.password),
            "notice": "Copy the link now: it is shown only once. Anyone with the link"
                      + (" and the password" if payload.password else "") + " can view this read-only copy until it expires."}


def _public(row) -> dict:
    keys = ("id", "investigation_id", "owner_name", "include_notes", "created_at", "expires_at", "revoked_at", "revoked_by",
            "view_count", "last_viewed_at")
    d = {k: row[k] for k in keys}
    d["password_protected"] = bool(row["password_hash"])
    d["title"] = json.loads(row["content_json"]).get("title")
    d["active"] = not row["revoked_at"] and row["expires_at"] > _now().isoformat()
    return d


@router.get("")
def list_shares(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        if user["role"] == SUPER_ADMIN:
            rows = db.execute("SELECT * FROM investigation_shares WHERE tenant_id=? ORDER BY created_at DESC LIMIT 300",
                              (user.get("tenant_id", "default"),)).fetchall()
        else:
            rows = db.execute("SELECT * FROM investigation_shares WHERE owner_user_id=? ORDER BY created_at DESC LIMIT 300",
                              (user["id"],)).fetchall()
    return {"items": [_public(r) for r in rows]}


@router.delete("/{share_id}")
def revoke_share(share_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM investigation_shares WHERE id=? AND tenant_id=?",
                         (share_id, user.get("tenant_id", "default"))).fetchone()
        if row is None or (user["role"] != SUPER_ADMIN and row["owner_user_id"] != user["id"]):
            raise HTTPException(status_code=404, detail="Share not found")
        if not row["revoked_at"]:
            db.execute("UPDATE investigation_shares SET revoked_at=?, revoked_by=? WHERE id=?",
                       (_now().isoformat(), user["email"], share_id))
            audit.record(db, "share.revoked", actor=user, target_type="share", target_id=share_id,
                         details={"investigation_id": row["investigation_id"]})
        return _public(db.execute("SELECT * FROM investigation_shares WHERE id=?", (share_id,)).fetchone())


class ViewRequest(BaseModel):
    model_config = {"extra": "forbid"}
    token: str = Field(min_length=20, max_length=100)
    password: str | None = Field(default=None, max_length=128)


@public_router.post("/view")
def view_share(payload: ViewRequest, request: Request):
    """Public, unauthenticated read-only view. POST keeps the token out of URLs and access logs."""
    from app.request_context import client_ip
    ip = client_ip(request)
    token_hash = hashlib.sha256(payload.token.encode()).hexdigest()
    now = _now().isoformat()
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM investigation_shares WHERE token_hash=?", (token_hash,)).fetchone()
        exists = row is not None and db.execute("SELECT 1 FROM investigations WHERE id=?", (row["investigation_id"],)).fetchone()
        if row is None or row["revoked_at"] or row["expires_at"] <= now or not exists or not release_gate.may_leave(
                db, row["tenant_id"], "share", row["investigation_id"], row["content_sha256"]):
            audit.record(db, "share.view_denied", outcome="denied", target_type="share",
                         target_id=row["id"] if row else "unknown",
                         tenant_id=row["tenant_id"] if row else None, details={"ip": ip, "reason": "invalid_or_expired"})
            db.commit()
            raise HTTPException(status_code=404, detail=INVALID)
        if row["password_hash"]:
            if row["locked_until"] and row["locked_until"] > now:
                raise HTTPException(status_code=429, detail="Too many wrong passwords. Try again later.")
            if not payload.password:
                raise HTTPException(status_code=401, detail={"code": "password_required", "message": "This link needs a password."})
            if not verify_password(payload.password, row["password_salt"], row["password_hash"]):
                attempts = row["failed_attempts"] + 1
                locked = (_now() + timedelta(minutes=LOCK_MINUTES)).isoformat() if attempts >= MAX_PASSWORD_ATTEMPTS else None
                db.execute("UPDATE investigation_shares SET failed_attempts=?, locked_until=? WHERE id=?",
                           (0 if locked else attempts, locked, row["id"]))
                audit.record(db, "share.view_denied", outcome="failure", target_type="share", target_id=row["id"],
                             tenant_id=row["tenant_id"], details={"ip": ip, "reason": "wrong_password", "locked": bool(locked)})
                db.commit()
                raise HTTPException(status_code=401, detail={"code": "password_incorrect", "message": "Wrong password."})
        db.execute("UPDATE investigation_shares SET view_count=view_count+1, last_viewed_at=?, failed_attempts=0 WHERE id=?",
                   (now, row["id"]))
        audit.record(db, "share.viewed", actor={"email": "public-link"}, target_type="share", target_id=row["id"],
                     tenant_id=row["tenant_id"], details={"ip": ip, "user_agent": (request.headers.get("user-agent") or "")[:200]})
        content = json.loads(row["content_json"])
    content["watermark"] = (f"Shared by {row['owner_name']} · read-only copy · {row['id']} · created {row['created_at'][:16]} UTC · "
                            f"expires {row['expires_at'][:16]} UTC · confidential")
    content["share"] = {"id": row["id"], "created_at": row["created_at"], "expires_at": row["expires_at"],
                        "content_sha256": row["content_sha256"]}
    return content
