"""Password-based AMLPro authentication, opaque sessions and role management."""
import hashlib
import hmac
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
ROLES = {"admin", "senior_analyst", "analyst"}
SESSION_HOURS = int(os.getenv("AMLPRO_SESSION_HOURS", "8"))
PBKDF2_ITERATIONS = 310_000
COOKIE_NAME = "amlpro_session"


def now():
    return datetime.now(timezone.utc)


def database_path():
    return Path(os.getenv("AMLPRO_CASES_DB_PATH", str(Path(__file__).resolve().parents[1] / "data" / "amlpro_cases.sqlite3")))


def db_connect():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path), timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return salt.hex(), digest.hex()


def verify_password(password: str, salt_hex: str, digest_hex: str) -> bool:
    _, candidate = hash_password(password, bytes.fromhex(salt_hex))
    return hmac.compare_digest(candidate, digest_hex)


def initialize_auth_store():
    with db_connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            display_name TEXT NOT NULL,
            password_salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin','senior_analyst','analyst')),
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS auth_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id),
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            revoked_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_sessions_user ON auth_sessions(user_id, expires_at);
        """)
        admin_email = os.getenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
        admin_password = os.getenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", "")
        admin_name = os.getenv("AMLPRO_BOOTSTRAP_ADMIN_NAME", "AMLPro Administrator").strip()
        if admin_email and admin_password:
            if len(admin_password) < 12:
                raise RuntimeError("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD must contain at least 12 characters")
            existing_admin = db.execute("SELECT id FROM users WHERE role='admin' LIMIT 1").fetchone()
            if not existing_admin:
                salt, digest = hash_password(admin_password)
                timestamp = now().isoformat()
                db.execute(
                    "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES (?,?,?,?,?,'admin',1,?,?)",
                    (str(uuid.uuid4()), admin_email, admin_name, salt, digest, timestamp, timestamp),
                )


class LoginRequest(BaseModel):
    email: str = Field(pattern=r'^[^\\s@]+@[^\\s@]+\\.[^\\s@]+
    password: str = Field(min_length=1, max_length=256)


class UserCreate(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=256)
    role: str = Field(pattern="^(admin|senior_analyst|analyst)$")


class UserUpdate(BaseModel):
    role: str | None = Field(default=None, pattern="^(admin|senior_analyst|analyst)$")
    is_active: bool | None = None
    display_name: str | None = Field(default=None, min_length=2, max_length=120)


def public_user(row):
    return {"id": row["id"], "email": row["email"], "display_name": row["display_name"],
            "role": row["role"], "is_active": bool(row["is_active"]), "created_at": row["created_at"]}


def get_current_user(request: Request, authorization: str | None = Header(default=None)):
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with db_connect() as db:
        row = db.execute(
            """SELECT u.* FROM auth_sessions s JOIN users u ON u.id=s.user_id
               WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>? AND u.is_active=1""",
            (token_hash, now().isoformat()),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Session expired or invalid")
    return public_user(row)


def require_roles(*roles):
    def dependency(user=Depends(get_current_user)):
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="Your role does not have permission for this action")
        return user
    return dependency


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response):
    email = payload.email.lower()
    with db_connect() as db:
        row = db.execute("SELECT * FROM users WHERE email=? AND is_active=1", (email,)).fetchone()
        if row is None or not verify_password(payload.password, row["password_salt"], row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        token = secrets.token_urlsafe(48)
        timestamp = now()
        expires = timestamp + timedelta(hours=SESSION_HOURS)
        db.execute("INSERT INTO auth_sessions VALUES (?,?,?,?,NULL)",
                   (hashlib.sha256(token.encode()).hexdigest(), row["id"], expires.isoformat(), timestamp.isoformat()))
    response.set_cookie(COOKIE_NAME, token, httponly=True, secure=os.getenv("ENVIRONMENT","development").lower() in {"production","prod"}, samesite="strict", max_age=SESSION_HOURS*3600, path="/")
    return {"user": public_user(row), "expires_at": expires.isoformat()}


@router.get("/me")
def me(user=Depends(get_current_user)):
    return {"user": user}


@router.post("/logout")
def logout(request: Request, response: Response, authorization: str | None = Header(default=None), user=Depends(get_current_user)):
    token = authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else request.cookies.get(COOKIE_NAME)
    if token:
        with db_connect() as db:
            db.execute("UPDATE auth_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL",
                       (now().isoformat(), hashlib.sha256(token.encode()).hexdigest()))
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")
    return {"status": "logged_out"}


@router.get("/users", dependencies=[Depends(require_roles("admin"))])
def list_users():
    with db_connect() as db:
        rows = db.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()
    return {"items": [public_user(row) for row in rows]}


@router.post("/users", status_code=201, dependencies=[Depends(require_roles("admin"))])
def create_user(payload: UserCreate):
    salt, digest = hash_password(payload.password)
    timestamp = now().isoformat()
    user_id = str(uuid.uuid4())
    try:
        with db_connect() as db:
            db.execute(
                "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES (?,?,?,?,?,?,1,?,?)",
                (user_id, str(payload.email).lower(), payload.display_name, salt, digest, payload.role, timestamp, timestamp),
            )
            row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="A user with this email already exists")
    return public_user(row)


@router.patch("/users/{user_id}", dependencies=[Depends(require_roles("admin"))])
def update_user(user_id: str, payload: UserUpdate, current=Depends(get_current_user)):
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No user fields supplied")
    with db_connect() as db:
        target = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")
        if user_id == current["id"] and changes.get("is_active") is False:
            raise HTTPException(status_code=409, detail="You cannot deactivate your own account")
        if target["role"] == "admin" and target["is_active"] and (changes.get("is_active") is False or changes.get("role") not in (None, "admin")):
            admins = db.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_active=1").fetchone()[0]
            if admins <= 1:
                raise HTTPException(status_code=409, detail="Cannot deactivate or demote the last active administrator")
        changes["updated_at"] = now().isoformat()
        sql = ", ".join(f"{key}=?" for key in changes)
        db.execute(f"UPDATE users SET {sql} WHERE id=?", (*[int(v) if isinstance(v, bool) else v for v in changes.values()], user_id))
        if changes.get("is_active") is False:
            db.execute("UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now().isoformat(), user_id))
        row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return public_user(row)
, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class UserCreate(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=256)
    role: str = Field(pattern="^(admin|senior_analyst|analyst)$")


class UserUpdate(BaseModel):
    role: str | None = Field(default=None, pattern="^(admin|senior_analyst|analyst)$")
    is_active: bool | None = None
    display_name: str | None = Field(default=None, min_length=2, max_length=120)


def public_user(row):
    return {"id": row["id"], "email": row["email"], "display_name": row["display_name"],
            "role": row["role"], "is_active": bool(row["is_active"]), "created_at": row["created_at"]}


def get_current_user(request: Request, authorization: str | None = Header(default=None)):
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with db_connect() as db:
        row = db.execute(
            """SELECT u.* FROM auth_sessions s JOIN users u ON u.id=s.user_id
               WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>? AND u.is_active=1""",
            (token_hash, now().isoformat()),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Session expired or invalid")
    return public_user(row)


def require_roles(*roles):
    def dependency(user=Depends(get_current_user)):
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail="Your role does not have permission for this action")
        return user
    return dependency


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response):
    email = str(payload.email).lower()
    with db_connect() as db:
        row = db.execute("SELECT * FROM users WHERE email=? AND is_active=1", (email,)).fetchone()
        if row is None or not verify_password(payload.password, row["password_salt"], row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        token = secrets.token_urlsafe(48)
        timestamp = now()
        expires = timestamp + timedelta(hours=SESSION_HOURS)
        db.execute("INSERT INTO auth_sessions VALUES (?,?,?,?,NULL)",
                   (hashlib.sha256(token.encode()).hexdigest(), row["id"], expires.isoformat(), timestamp.isoformat()))
    response.set_cookie(COOKIE_NAME, token, httponly=True, secure=os.getenv("ENVIRONMENT","development").lower() in {"production","prod"}, samesite="strict", max_age=SESSION_HOURS*3600, path="/")
    return {"user": public_user(row), "expires_at": expires.isoformat()}


@router.get("/me")
def me(user=Depends(get_current_user)):
    return {"user": user}


@router.post("/logout")
def logout(request: Request, response: Response, authorization: str | None = Header(default=None), user=Depends(get_current_user)):
    token = authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else request.cookies.get(COOKIE_NAME)
    if token:
        with db_connect() as db:
            db.execute("UPDATE auth_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL",
                       (now().isoformat(), hashlib.sha256(token.encode()).hexdigest()))
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")
    return {"status": "logged_out"}


@router.get("/users", dependencies=[Depends(require_roles("admin"))])
def list_users():
    with db_connect() as db:
        rows = db.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()
    return {"items": [public_user(row) for row in rows]}


@router.post("/users", status_code=201, dependencies=[Depends(require_roles("admin"))])
def create_user(payload: UserCreate):
    salt, digest = hash_password(payload.password)
    timestamp = now().isoformat()
    user_id = str(uuid.uuid4())
    try:
        with db_connect() as db:
            db.execute(
                "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES (?,?,?,?,?,?,1,?,?)",
                (user_id, str(payload.email).lower(), payload.display_name, salt, digest, payload.role, timestamp, timestamp),
            )
            row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="A user with this email already exists")
    return public_user(row)


@router.patch("/users/{user_id}", dependencies=[Depends(require_roles("admin"))])
def update_user(user_id: str, payload: UserUpdate, current=Depends(get_current_user)):
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No user fields supplied")
    with db_connect() as db:
        target = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")
        if user_id == current["id"] and changes.get("is_active") is False:
            raise HTTPException(status_code=409, detail="You cannot deactivate your own account")
        if target["role"] == "admin" and target["is_active"] and (changes.get("is_active") is False or changes.get("role") not in (None, "admin")):
            admins = db.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_active=1").fetchone()[0]
            if admins <= 1:
                raise HTTPException(status_code=409, detail="Cannot deactivate or demote the last active administrator")
        changes["updated_at"] = now().isoformat()
        sql = ", ".join(f"{key}=?" for key in changes)
        db.execute(f"UPDATE users SET {sql} WHERE id=?", (*[int(v) if isinstance(v, bool) else v for v in changes.values()], user_id))
        if changes.get("is_active") is False:
            db.execute("UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (now().isoformat(), user_id))
        row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return public_user(row)
