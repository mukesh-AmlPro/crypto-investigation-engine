"""Owner-managed opaque bearer tokens limited to explicit, read-only scopes.

The initial public API scope set is intentionally small. Tokens are shown once,
stored only as SHA-256 digests, and never accepted as browser session cookies.
"""
import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field, field_validator

from app import audit
from app.auth import get_current_user, public_user, require_recent_authentication
from app.db import connect
from app.intel import routes as intel_routes

router = APIRouter(prefix="/api/v1/tokens", tags=["Scoped API tokens"])

SUPPORTED_SCOPES = frozenset({"wallet:read", "trace:read"})
MAX_TOKEN_DAYS = 90
MAX_ACTIVE_TOKENS = 10


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def ensure_schema(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS api_tokens (
        id TEXT PRIMARY KEY,
        token_hash TEXT NOT NULL UNIQUE,
        user_id TEXT NOT NULL,
        tenant_id TEXT NOT NULL,
        name TEXT NOT NULL,
        scopes_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        last_used_at TEXT,
        revoked_at TEXT
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_api_tokens_owner ON api_tokens(tenant_id, user_id, created_at)")


class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    scopes: list[str] = Field(min_length=1, max_length=4)
    expires_in_days: int = Field(default=30, ge=1, le=MAX_TOKEN_DAYS)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value or any(ord(char) < 32 for char in value):
            raise ValueError("Token name must be a printable label")
        return value

    @field_validator("scopes")
    @classmethod
    def validate_scopes(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("Scopes must not be repeated")
        unsupported = set(value) - SUPPORTED_SCOPES
        if unsupported:
            raise ValueError("One or more API token scopes are unsupported")
        return sorted(value)


def _token_summary(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "scopes": json.loads(row["scopes_json"]),
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "last_used_at": row["last_used_at"],
        "revoked_at": row["revoked_at"],
    }


@router.post("", status_code=201)
def create_token(payload: TokenCreate, user=Depends(get_current_user),
                 _step_up=Depends(require_recent_authentication)):
    timestamp = _now()
    token_id = "atk_" + uuid.uuid4().hex[:16]
    raw_token = "amlpro_at_" + secrets.token_urlsafe(32)
    expires_at = _timestamp(timestamp + timedelta(days=payload.expires_in_days))
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    with connect() as db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        active = db.execute(
            """SELECT COUNT(*) FROM api_tokens
               WHERE tenant_id=? AND user_id=? AND revoked_at IS NULL AND expires_at>?""",
            (user.get("tenant_id", "default"), user["id"], _timestamp(timestamp)),
        ).fetchone()[0]
        if active >= MAX_ACTIVE_TOKENS:
            raise HTTPException(status_code=409, detail="The active API token limit has been reached")
        db.execute(
            """INSERT INTO api_tokens
               (id,token_hash,user_id,tenant_id,name,scopes_json,created_at,expires_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (token_id, token_hash, user["id"], user.get("tenant_id", "default"), payload.name,
             json.dumps(payload.scopes, separators=(",", ":")), _timestamp(timestamp), expires_at),
        )
        audit.record(db, "auth.api_token_created", actor=user, target_type="api_token", target_id=token_id,
                     details={"name": payload.name, "scopes": payload.scopes, "expires_at": expires_at})
    return {"id": token_id, "name": payload.name, "scopes": payload.scopes,
            "created_at": _timestamp(timestamp), "expires_at": expires_at, "token": raw_token}


@router.get("")
def list_tokens(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute(
            """SELECT id,name,scopes_json,created_at,expires_at,last_used_at,revoked_at
               FROM api_tokens WHERE tenant_id=? AND user_id=? ORDER BY created_at DESC LIMIT 100""",
            (user.get("tenant_id", "default"), user["id"]),
        ).fetchall()
    return {"items": [_token_summary(row) for row in rows]}


@router.delete("/{token_id}")
def revoke_token(token_id: str, user=Depends(get_current_user),
                 _step_up=Depends(require_recent_authentication)):
    with connect() as db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT id,revoked_at FROM api_tokens WHERE id=? AND tenant_id=? AND user_id=?",
            (token_id, user.get("tenant_id", "default"), user["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="API token not found")
        if row["revoked_at"] is None:
            revoked_at = _timestamp(_now())
            db.execute("UPDATE api_tokens SET revoked_at=? WHERE id=? AND revoked_at IS NULL",
                       (revoked_at, token_id))
            audit.record(db, "auth.api_token_revoked", actor=user, target_type="api_token", target_id=token_id,
                         details={"revoked_at": revoked_at})
    return {"id": token_id, "status": "revoked"}


def require_scope(required_scope: str):
    if required_scope not in SUPPORTED_SCOPES:
        raise ValueError("Unregistered API token scope")

    def dependency(request: Request, authorization: str | None = Header(default=None)):
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="A scoped API bearer token is required")
        raw_token = authorization[7:].strip()
        if not raw_token or len(raw_token) > 160:
            raise HTTPException(status_code=401, detail="API token is invalid or expired")
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        timestamp = _timestamp(_now())
        denied_user = None
        with connect() as db:
            ensure_schema(db)
            row = db.execute(
                """SELECT u.*, t.id AS api_token_id, t.scopes_json, t.expires_at AS token_expires_at,
                          t.revoked_at AS token_revoked_at
                   FROM api_tokens t JOIN users u ON u.id=t.user_id AND u.tenant_id=t.tenant_id
                   WHERE t.token_hash=? AND t.revoked_at IS NULL AND t.expires_at>? AND u.is_active=1""",
                (token_hash, timestamp),
            ).fetchone()
            if row is not None:
                try:
                    scopes = json.loads(row["scopes_json"])
                except (TypeError, ValueError):
                    scopes = []
                user = public_user(row)
                if required_scope not in scopes:
                    audit.record(db, "auth.api_token_scope_denied", actor=user, outcome="denied",
                                 target_type="api_token", target_id=row["api_token_id"],
                                 details={"required_scope": required_scope, "method": request.method,
                                          "path": request.url.path[:160]})
                    denied_user = user
                else:
                    db.execute("UPDATE api_tokens SET last_used_at=? WHERE id=?",
                               (timestamp, row["api_token_id"]))
                    audit.record(db, "auth.api_token_authenticated", actor=user, target_type="api_token",
                                 target_id=row["api_token_id"],
                                 details={"scope": required_scope, "method": request.method,
                                          "path": request.url.path[:160]})
                    user["api_token_id"] = row["api_token_id"]
                    user["api_token_scopes"] = scopes
                    return user
        if denied_user is not None:
            raise HTTPException(status_code=403, detail={
                "code": "api_token_scope_required", "required_scope": required_scope,
            })
        audit.record_standalone("auth.api_token_rejected", outcome="denied",
                                target_type="api_token", details={"required_scope": required_scope})
        raise HTTPException(status_code=401, detail="API token is invalid or expired")

    return dependency


@router.get("/wallet/{network}/{address}")
async def token_wallet(network: str = Path(..., pattern=r"^[a-z0-9-]{2,40}$"),
                       address: str = Path(..., min_length=2, max_length=130),
                       pages: int = Query(default=2, ge=1, le=6),
                       user=Depends(require_scope("wallet:read"))):
    result = await intel_routes.wallet_intelligence(network, address, pages, trace_hops=0, user=user)
    audit.record_standalone(
        "auth.api_token_wallet_read", actor=user, target_type="address",
        target_id=f"{network}:{address}",
        details={"api_token_id": user["api_token_id"], "scope": "wallet:read", "pages": pages},
    )
    return result


@router.post("/trace")
async def token_trace(payload: intel_routes.TraceIn, user=Depends(require_scope("trace:read"))):
    result = await intel_routes.trace_funds(payload, user)
    audit.record_standalone(
        "auth.api_token_trace_read", actor=user, target_type="address",
        target_id=f"{payload.network}:{payload.seed}",
        details={"api_token_id": user["api_token_id"], "scope": "trace:read"},
    )
    return result
