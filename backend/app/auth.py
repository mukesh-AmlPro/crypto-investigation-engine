"""Password authentication, sessions, recovery and login-abuse controls."""
import hashlib
import hmac
import os
import secrets
import smtplib
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
SESSION_HOURS = int(os.getenv("AMLPRO_SESSION_HOURS", "8"))
PBKDF2_ITERATIONS = 310_000
COOKIE_NAME = "amlpro_session"
LOGIN_FAILURE_LIMIT = int(os.getenv("AMLPRO_LOGIN_FAILURE_LIMIT", "5"))
LOGIN_WINDOW_MINUTES = int(os.getenv("AMLPRO_LOGIN_WINDOW_MINUTES", "15"))
LOGIN_LOCK_MINUTES = int(os.getenv("AMLPRO_LOGIN_LOCK_MINUTES", "15"))
RESET_TOKEN_MINUTES = int(os.getenv("AMLPRO_PASSWORD_RESET_MINUTES", "20"))


def now():
    return datetime.now(timezone.utc)


def database_path():
    return Path(os.getenv("AMLPRO_CASES_DB_PATH", str(Path(__file__).resolve().parents[2] / "data" / "amlpro_cases.sqlite3")))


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


def validate_new_password(password: str):
    if len(password) < 12 or len(password) > 256:
        raise HTTPException(status_code=422, detail="Password must contain at least 12 characters and no more than 256")
    if not any(c.islower() for c in password) or not any(c.isupper() for c in password) or not any(c.isdigit() for c in password):
        raise HTTPException(status_code=422, detail="Password must include uppercase, lowercase and numeric characters")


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
        CREATE TABLE IF NOT EXISTS auth_rate_limits (
            key_hash TEXT PRIMARY KEY,
            failed_attempts INTEGER NOT NULL,
            window_started_at TEXT NOT NULL,
            locked_until TEXT
        );
        CREATE TABLE IF NOT EXISTS password_reset_tokens (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id),
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            used_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_reset_user ON password_reset_tokens(user_id, expires_at);
        """)
        user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
        if "tenant_id" not in user_columns:
            db.execute("ALTER TABLE users ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'")
        admin_email = os.getenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
        admin_password = os.getenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", "")
        admin_name = os.getenv("AMLPRO_BOOTSTRAP_ADMIN_NAME", "AMLPro Administrator").strip()
        if admin_email and admin_password:
            if len(admin_password) < 12:
                raise RuntimeError("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD must contain at least 12 characters")
            validate_new_password(admin_password)
            existing_admin = db.execute("SELECT id FROM users WHERE role='admin' AND is_active=1 LIMIT 1").fetchone()
            if not existing_admin:
                salt, digest = hash_password(admin_password)
                timestamp = now().isoformat()
                db.execute(
                    "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES (?,?,?,?,?,'admin',1,?,?)",
                    (str(uuid.uuid4()), admin_email, admin_name, salt, digest, timestamp, timestamp),
                )


class LoginRequest(BaseModel):
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)
    password: str = Field(min_length=1, max_length=256)


class UserCreate(BaseModel):
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)
    display_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=256)
    role: str = Field(pattern="^(admin|senior_analyst|analyst)$")


class UserUpdate(BaseModel):
    role: str | None = Field(default=None, pattern="^(admin|senior_analyst|analyst)$")
    is_active: bool | None = None
    display_name: str | None = Field(default=None, min_length=2, max_length=120)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class PasswordRecoveryRequest(BaseModel):
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)


class PasswordRecoveryComplete(BaseModel):
    token: str = Field(min_length=32, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


def public_user(row):
    return {"id": row["id"], "email": row["email"], "display_name": row["display_name"],
            "role": row["role"], "is_active": bool(row["is_active"]),
            "tenant_id": row["tenant_id"] if "tenant_id" in row.keys() else "default",
            "created_at": row["created_at"]}


def _rate_limit_keys(email: str, ip: str) -> list[str]:
    return [
        hashlib.sha256(("email:" + email.lower()).encode()).hexdigest(),
        hashlib.sha256(("ip:" + ip).encode()).hexdigest(),
    ]


def _assert_not_throttled(db: sqlite3.Connection, keys: list[str]):
    timestamp = now().isoformat()
    rows = db.execute(
        f"SELECT locked_until FROM auth_rate_limits WHERE key_hash IN ({','.join('?' for _ in keys)})",
        keys,
    ).fetchall()
    if any(row["locked_until"] and row["locked_until"] > timestamp for row in rows):
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")


def _record_failed_login(db: sqlite3.Connection, keys: list[str]):
    timestamp = now()
    for key in keys:
        row = db.execute("SELECT * FROM auth_rate_limits WHERE key_hash=?", (key,)).fetchone()
        if row is None or timestamp - datetime.fromisoformat(row["window_started_at"]) > timedelta(minutes=LOGIN_WINDOW_MINUTES):
            attempts, window_start = 1, timestamp
        else:
            attempts, window_start = row["failed_attempts"] + 1, datetime.fromisoformat(row["window_started_at"])
        locked_until = (timestamp + timedelta(minutes=LOGIN_LOCK_MINUTES)).isoformat() if attempts >= LOGIN_FAILURE_LIMIT else None
        db.execute("""
            INSERT INTO auth_rate_limits(key_hash,failed_attempts,window_started_at,locked_until)
            VALUES(?,?,?,?)
            ON CONFLICT(key_hash) DO UPDATE SET
              failed_attempts=excluded.failed_attempts,
              window_started_at=excluded.window_started_at,
              locked_until=excluded.locked_until
        """, (key, attempts, window_start.isoformat(), locked_until))


def _clear_login_failures(db: sqlite3.Connection, keys: list[str]):
    db.execute(f"DELETE FROM auth_rate_limits WHERE key_hash IN ({','.join('?' for _ in keys)})", keys)


def send_password_reset_email(email: str, token: str):
    host = os.getenv("AMLPRO_SMTP_HOST", "").strip()
    sender = os.getenv("AMLPRO_SMTP_FROM", "").strip()
    if not host or not sender:
        raise RuntimeError("Password recovery email is not configured")
    port = int(os.getenv("AMLPRO_SMTP_PORT", "587"))
    message = EmailMessage()
    message["Subject"] = "AMLPro password reset"
    message["From"] = sender
    message["To"] = email
    frontend_url = os.getenv("AMLPRO_PASSWORD_RESET_URL", "").strip()
    if not frontend_url:
        raise RuntimeError("AMLPRO_PASSWORD_RESET_URL is not configured")
    message.set_content(
        "A password reset was requested for your AMLPro account. "
        f"Use this one-time link within {RESET_TOKEN_MINUTES} minutes:\n"
        f"{frontend_url}?token={token}\n\n"
        "If you did not request this, you can ignore this email."
    )
    username, password = os.getenv("AMLPRO_SMTP_USERNAME", ""), os.getenv("AMLPRO_SMTP_PASSWORD", "")
    with smtplib.SMTP(host, port, timeout=10) as smtp:
        if os.getenv("AMLPRO_SMTP_STARTTLS", "true").lower() == "true":
            smtp.starttls()
        if username:
            smtp.login(username, password)
        smtp.send_message(message)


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
    ip = request.client.host if request.client else "unknown"
    keys = _rate_limit_keys(email, ip)
    with db_connect() as db:
        _assert_not_throttled(db, keys)
        row = db.execute("SELECT * FROM users WHERE email=? AND is_active=1", (email,)).fetchone()
        valid = row is not None and verify_password(payload.password, row["password_salt"], row["password_hash"])
        if not valid:
            _record_failed_login(db, keys)
            db.commit()
            raise HTTPException(status_code=401, detail="Invalid email or password")
        _clear_login_failures(db, keys)
        token = secrets.token_urlsafe(48)
        timestamp = now()
        expires = timestamp + timedelta(hours=SESSION_HOURS)
        db.execute("INSERT INTO auth_sessions VALUES (?,?,?,?,NULL)",
                   (hashlib.sha256(token.encode()).hexdigest(), row["id"], expires.isoformat(), timestamp.isoformat()))
    response.set_cookie(COOKIE_NAME, token, httponly=True,
                        secure=os.getenv("ENVIRONMENT", "development").lower() in {"production", "prod"},
                        samesite="strict", max_age=SESSION_HOURS * 3600, path="/")
    return {"user": public_user(row), "expires_at": expires.isoformat()}


@router.post("/password/change")
def change_password(payload: PasswordChange, request: Request, response: Response,
                    authorization: str | None = Header(default=None),
                    user=Depends(get_current_user)):
    validate_new_password(payload.new_password)
    token = authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else request.cookies.get(COOKIE_NAME)
    with db_connect() as db:
        row = db.execute("SELECT * FROM users WHERE id=? AND is_active=1", (user["id"],)).fetchone()
        if row is None or not verify_password(payload.current_password, row["password_salt"], row["password_hash"]):
            raise HTTPException(status_code=401, detail="Current password is incorrect")
        if verify_password(payload.new_password, row["password_salt"], row["password_hash"]):
            raise HTTPException(status_code=400, detail="New password must differ from current password")
        salt, digest = hash_password(payload.new_password)
        db.execute("UPDATE users SET password_salt=?,password_hash=?,updated_at=? WHERE id=?",
                   (salt, digest, now().isoformat(), user["id"]))
        db.execute("UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                   (now().isoformat(), user["id"]))
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")
    return {"status": "password_changed", "sessions_revoked": "all"}


@router.post("/password/recovery/request")
def request_password_recovery(payload: PasswordRecoveryRequest):
    email = payload.email.lower()
    with db_connect() as db:
        row = db.execute("SELECT id,email FROM users WHERE email=? AND is_active=1", (email,)).fetchone()
        if row:
            token = secrets.token_urlsafe(48)
            token_hash = hashlib.sha256(token.encode()).hexdigest()
            timestamp = now()
            db.execute("UPDATE password_reset_tokens SET used_at=? WHERE user_id=? AND used_at IS NULL",
                       (timestamp.isoformat(), row["id"]))
            db.execute("INSERT INTO password_reset_tokens VALUES (?,?,?,?,NULL)",
                       (token_hash, row["id"], (timestamp + timedelta(minutes=RESET_TOKEN_MINUTES)).isoformat(), timestamp.isoformat()))
            try:
                send_password_reset_email(row["email"], token)
            except Exception:
                # Do not disclose account existence or token details in the API response.
                # Operators must monitor SMTP delivery failures through host logs/alerts.
                pass
    return {"status": "accepted", "message": "If the account is eligible, password recovery instructions will be sent."}


@router.post("/password/recovery/complete")
def complete_password_recovery(payload: PasswordRecoveryComplete):
    validate_new_password(payload.new_password)
    token_hash = hashlib.sha256(payload.token.encode()).hexdigest()
    timestamp = now()
    with db_connect() as db:
        token_row = db.execute("""
            SELECT t.*,u.password_salt,u.password_hash FROM password_reset_tokens t
            JOIN users u ON u.id=t.user_id
            WHERE t.token_hash=? AND t.used_at IS NULL AND t.expires_at>? AND u.is_active=1
        """, (token_hash, timestamp.isoformat())).fetchone()
        if token_row is None:
            raise HTTPException(status_code=400, detail="Reset token is invalid or expired")
        if verify_password(payload.new_password, token_row["password_salt"], token_row["password_hash"]):
            raise HTTPException(status_code=400, detail="New password must differ from current password")
        salt, digest = hash_password(payload.new_password)
        db.execute("UPDATE users SET password_salt=?,password_hash=?,updated_at=? WHERE id=?",
                   (salt, digest, timestamp.isoformat(), token_row["user_id"]))
        db.execute("UPDATE password_reset_tokens SET used_at=? WHERE user_id=? AND used_at IS NULL",
                   (timestamp.isoformat(), token_row["user_id"]))
        db.execute("UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                   (timestamp.isoformat(), token_row["user_id"]))
    return {"status": "password_reset", "sessions_revoked": "all"}


@router.get("/me")
def me(user=Depends(get_current_user)):
    return {"user": user}


@router.post("/logout")
def logout(request: Request, response: Response, authorization: str | None = Header(default=None),
           user=Depends(get_current_user)):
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
def create_user(payload: UserCreate, current=Depends(get_current_user)):
    validate_new_password(payload.password)
    salt, digest = hash_password(payload.password)
    timestamp = now().isoformat()
    user_id = str(uuid.uuid4())
    try:
        with db_connect() as db:
            db.execute(
                "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) VALUES (?,?,?,?,?,?,1,?,?,?)",
                (user_id, payload.email.lower(), payload.display_name, salt, digest, payload.role, timestamp, timestamp, current.get("tenant_id", "default")),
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
        target = db.execute("SELECT * FROM users WHERE id=? AND tenant_id=?", (user_id, current.get("tenant_id", "default"))).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")
        if user_id == current["id"] and changes.get("is_active") is False:
            raise HTTPException(status_code=409, detail="You cannot deactivate your own account")
        if target["role"] == "admin" and target["is_active"] and (changes.get("is_active") is False or changes.get("role") not in (None, "admin")):
            admins = db.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_active=1 AND tenant_id=?", (current.get("tenant_id", "default"),)).fetchone()[0]
            if admins <= 1:
                raise HTTPException(status_code=409, detail="Cannot deactivate or demote the last active administrator")
        changes["updated_at"] = now().isoformat()
        assignments = ", ".join(f"{key}=?" for key in changes)
        values = [int(value) if isinstance(value, bool) else value for value in changes.values()]
        db.execute(f"UPDATE users SET {assignments} WHERE id=?", (*values, user_id))
        if changes.get("is_active") is False:
            db.execute("UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                       (now().isoformat(), user_id))
        row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return public_user(row)
