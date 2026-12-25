"""Password + TOTP authentication, sessions, recovery and login-abuse controls."""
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

from app import audit, mfa
from app.crypto_utils import is_production
from app.db import connect as _shared_connect, database_path as _shared_database_path
from app.roles import INVESTIGATOR, ROLE_LABELS, SUPER_ADMIN

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
SESSION_HOURS = int(os.getenv("AMLPRO_SESSION_HOURS", "8"))
ENROLLMENT_SESSION_MINUTES = 30
MFA_CHALLENGE_MINUTES = 5
MFA_CHALLENGE_MAX_ATTEMPTS = 5
PBKDF2_ITERATIONS = 310_000
COOKIE_NAME = "amlpro_session"
CSRF_COOKIE_NAME = "amlpro_csrf"
LOGIN_FAILURE_LIMIT = int(os.getenv("AMLPRO_LOGIN_FAILURE_LIMIT", "5"))
LOGIN_WINDOW_MINUTES = int(os.getenv("AMLPRO_LOGIN_WINDOW_MINUTES", "15"))
LOGIN_LOCK_MINUTES = int(os.getenv("AMLPRO_LOGIN_LOCK_MINUTES", "15"))
RESET_TOKEN_MINUTES = int(os.getenv("AMLPRO_PASSWORD_RESET_MINUTES", "20"))
PASSWORD_RECOVERY_LIMIT = int(os.getenv("AMLPRO_PASSWORD_RECOVERY_LIMIT", "3"))
PASSWORD_RECOVERY_WINDOW_MINUTES = int(os.getenv("AMLPRO_PASSWORD_RECOVERY_WINDOW_MINUTES", "15"))
LAST_SEEN_WRITE_SECONDS = 60


def idle_timeout_minutes() -> int:
    return int(os.getenv("AMLPRO_SESSION_IDLE_MINUTES", "30"))


def step_up_minutes() -> int:
    return int(os.getenv("AMLPRO_STEP_UP_MINUTES", "10"))
SCOPE_FULL = "full"
SCOPE_MFA_ENROLLMENT = "mfa_enrollment"


def now():
    return datetime.now(timezone.utc)


def database_path():
    return _shared_database_path()


def db_connect():
    return _shared_connect()


def hash_password(password: str, salt: bytes | None = None, iterations: int = PBKDF2_ITERATIONS) -> tuple[str, str]:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return salt.hex(), digest.hex()


def verify_password(password: str, salt_hex: str, digest_hex: str) -> bool:
    """Also accepts a digest written as "iterations$hex", so that the count can be raised later without locking anyone out (S1.17.01)."""
    count, _, digest = digest_hex.rpartition("$")
    if count and not (count.isascii() and count.isdigit() and PBKDF2_ITERATIONS <= int(count) <= 5_000_000):
        return False
    _, candidate = hash_password(password, bytes.fromhex(salt_hex), int(count or PBKDF2_ITERATIONS))
    return hmac.compare_digest(candidate, digest)


def validate_new_password(password: str):
    if len(password) < 12 or len(password) > 256:
        raise HTTPException(status_code=422, detail="Password must contain at least 12 characters and no more than 256")
    if not any(c.islower() for c in password) or not any(c.isupper() for c in password) or not any(c.isdigit() for c in password):
        raise HTTPException(status_code=422, detail="Password must include uppercase, lowercase and numeric characters")


USERS_TABLE_SQL = """CREATE TABLE {name} (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            display_name TEXT NOT NULL,
            password_salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('super_admin','investigator')),
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            tenant_id TEXT NOT NULL DEFAULT 'default',
            email_verified_at TEXT
        )"""
SINGLE_SUPER_ADMIN_INDEX = (
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_single_super_admin ON users(role) WHERE role='super_admin'"
)


def _users_table_is_legacy(db: sqlite3.Connection) -> bool:
    row = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
    return bool(row) and "'super_admin'" not in row["sql"]


def migrate_legacy_roles():
    """One-time migration from admin/senior_analyst/analyst to the two roles.

    * The oldest active ``admin`` (or the oldest admin if none is active)
      becomes the single Super Admin.
    * Every other user becomes an Investigator.
    * The users table is rebuilt so the database itself only accepts the two
      roles, and a unique index allows only one Super Admin row.
    Follows SQLite's documented table-rebuild procedure inside one transaction;
    row counts and foreign keys are verified before committing.
    """
    db = db_connect()
    try:
        if not _users_table_is_legacy(db):
            return None
        db.commit()
        db.execute("PRAGMA foreign_keys = OFF")
        db.execute("BEGIN IMMEDIATE")
        if not _users_table_is_legacy(db):  # another process migrated first
            db.rollback()
            return None
        columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
        tenant_expr = "tenant_id" if "tenant_id" in columns else "'default'"
        verification_expr = "email_verified_at" if "email_verified_at" in columns else "NULL"
        keeper = db.execute(
            "SELECT id, email FROM users WHERE role='admin' ORDER BY is_active DESC, created_at ASC, id ASC LIMIT 1"
        ).fetchone()
        before = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        demoted = [dict(r) for r in db.execute(
            "SELECT id, email FROM users WHERE role='admin' AND id<>?", (keeper["id"] if keeper else "",))]
        db.execute("DROP TABLE IF EXISTS users_two_roles")
        db.execute(USERS_TABLE_SQL.format(name="users_two_roles"))
        db.execute(
            f"""INSERT INTO users_two_roles
                (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id,email_verified_at)
                SELECT id,email,display_name,password_salt,password_hash,
                       CASE WHEN id=? THEN 'super_admin' ELSE 'investigator' END,
                       is_active,created_at,updated_at,{tenant_expr},{verification_expr} FROM users""",
            (keeper["id"] if keeper else "",),
        )
        after = db.execute("SELECT COUNT(*) FROM users_two_roles").fetchone()[0]
        if after != before:
            raise RuntimeError(f"Role migration aborted: copied {after} of {before} users")
        db.execute("DROP TABLE users")
        db.execute("ALTER TABLE users_two_roles RENAME TO users")
        db.execute(SINGLE_SUPER_ADMIN_INDEX)
        problems = db.execute("PRAGMA foreign_key_check").fetchall()
        if problems:
            raise RuntimeError(f"Role migration aborted: {len(problems)} foreign key problems")
        audit.ensure_audit_schema(db)
        audit.record(db, "user.roles_migrated", target_type="platform", target_id="users", details={
            "super_admin": keeper["email"] if keeper else None,
            "admins_changed_to_investigator": [d["email"] for d in demoted],
            "users": after,
        })
        db.commit()
        return {"super_admin": keeper["email"] if keeper else None, "demoted": demoted, "users": after}
    except Exception:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.execute("PRAGMA foreign_keys = ON")
        db.close()


def initialize_auth_store():
    with db_connect() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone():
            db.execute(USERS_TABLE_SQL.format(name="users"))
        db.executescript("""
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
        CREATE TABLE IF NOT EXISTS login_codes (
            user_id TEXT PRIMARY KEY REFERENCES users(id),
            code_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS password_recovery_limits (
            key_hash TEXT PRIMARY KEY,
            request_count INTEGER NOT NULL,
            window_started_at TEXT NOT NULL,
            blocked_until TEXT
        );
        """)
        user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
        if "tenant_id" not in user_columns:
            db.execute("ALTER TABLE users ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default'")
    migrate_legacy_roles()
    with db_connect() as db:
        db.execute("BEGIN IMMEDIATE")
        user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)")}
        if "email_verified_at" not in user_columns:
            db.execute("ALTER TABLE users ADD COLUMN email_verified_at TEXT")
        db.execute(SINGLE_SUPER_ADMIN_INDEX)
        session_columns = {row["name"] for row in db.execute("PRAGMA table_info(auth_sessions)")}
        for name, declaration in {
            "scope": "TEXT NOT NULL DEFAULT 'full'",
            "mfa_method": "TEXT",
            "ip": "TEXT NOT NULL DEFAULT ''",
            "user_agent": "TEXT NOT NULL DEFAULT ''",
            "last_seen_at": "TEXT",
            "stepped_up_at": "TEXT",
        }.items():
            if name not in session_columns:
                db.execute(f"ALTER TABLE auth_sessions ADD COLUMN {name} {declaration}")
        mfa.ensure_mfa_schema(db)
        audit.ensure_audit_schema(db)
        admin_email = os.getenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
        admin_password = os.getenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD", "")
        admin_name = os.getenv("AMLPRO_BOOTSTRAP_ADMIN_NAME", "AMLPro Super Admin").strip()
        if admin_email and admin_password:
            if len(admin_password) < 12:
                raise RuntimeError("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD must contain at least 12 characters")
            validate_new_password(admin_password)
            # Exactly one Super Admin may ever exist; bootstrap only fills an empty seat.
            existing_admin = db.execute("SELECT id FROM users WHERE role=? LIMIT 1", (SUPER_ADMIN,)).fetchone()
            if not existing_admin:
                if db.execute("SELECT 1 FROM users WHERE email=?", (admin_email,)).fetchone():
                    raise RuntimeError("AMLPRO_BOOTSTRAP_ADMIN_EMAIL already belongs to an Investigator account; "
                                       "use a different email for the Super Admin")
                salt, digest = hash_password(admin_password)
                timestamp = now().isoformat()
                admin_id = str(uuid.uuid4())
                db.execute(
                    "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) VALUES (?,?,?,?,?,?,1,?,?)",
                    (admin_id, admin_email, admin_name, salt, digest, SUPER_ADMIN, timestamp, timestamp),
                )
                audit.record(db, "user.bootstrap_admin_created", target_type="user", target_id=admin_id,
                             details={"email": admin_email, "role": SUPER_ADMIN})
        if "must_change_password" not in {r[1] for r in db.execute("PRAGMA table_info(users)")}:
            db.execute("ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0")
        apply_env_super_admin_recovery(db)


SUPER_ADMIN_RECOVERY_ENV = "AMLPRO_SUPER_ADMIN_RECOVERY_PASSWORD"


def apply_env_super_admin_recovery(db) -> str:
    """One-time Super Admin recovery from a deployment variable (for a lost password when email is not set up).

    Whoever can set the server's environment already controls the server, so this proves ownership like the
    console tool `python -m app.recover_super_admin`. Each distinct value is applied once: a salted marker is kept,
    so later restarts with the same value do nothing. Applying it sets the password, resets the Super Admin's MFA,
    clears its sign-in lockout and signs out every session. Remove the variable after signing in."""
    import logging
    value = os.getenv(SUPER_ADMIN_RECOVERY_ENV, "")
    if not value:
        return "not_set"
    db.execute("CREATE TABLE IF NOT EXISTS admin_recovery_applied (salt TEXT NOT NULL, digest TEXT NOT NULL, "
               "applied_at TEXT NOT NULL)")
    log = logging.getLogger("amlpro.auth")
    if any(verify_password(value, r[0], r[1]) for r in db.execute("SELECT salt, digest FROM admin_recovery_applied")):
        log.warning("%s was already applied once; remove it from the deployment variables.", SUPER_ADMIN_RECOVERY_ENV)
        return "already_applied"
    try:
        validate_new_password(value)
    except HTTPException as exc:
        log.warning("%s was not applied: %s", SUPER_ADMIN_RECOVERY_ENV, exc.detail)
        audit.record(db, "user.super_admin_recovered_env", outcome="failure", actor={"email": "deployment", "role": "system"},
                     target_type="user", target_id="super_admin", details={"reason": "password_policy"})
        return "rejected"
    row = db.execute("SELECT * FROM users WHERE role=? LIMIT 1", (SUPER_ADMIN,)).fetchone()
    if row is None:
        # The seat is empty (for example AMLPRO_BOOTSTRAP_ADMIN_PASSWORD was never set): create the Super Admin with
        # the bootstrap email and this password, exactly as bootstrap would.
        email = os.getenv("AMLPRO_BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
        if not email or "@" not in email:
            log.warning("%s was not applied: no Super Admin exists and AMLPRO_BOOTSTRAP_ADMIN_EMAIL is not set.",
                        SUPER_ADMIN_RECOVERY_ENV)
            return "no_super_admin"
        if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            log.warning("%s was not applied: %s already belongs to an Investigator account.", SUPER_ADMIN_RECOVERY_ENV, email)
            return "email_taken"
        timestamp = now().isoformat()
        user_id = str(uuid.uuid4())
        salt, digest = hash_password(value)
        db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                   "VALUES (?,?,?,?,?,?,1,?,?)", (user_id, email, os.getenv("AMLPRO_BOOTSTRAP_ADMIN_NAME", "AMLPro Super Admin").strip()
                                                  or "AMLPro Super Admin", salt, digest, SUPER_ADMIN, timestamp, timestamp))
        marker_salt, marker_digest = hash_password(value)
        db.execute("INSERT INTO admin_recovery_applied (salt, digest, applied_at) VALUES (?,?,?)",
                   (marker_salt, marker_digest, timestamp))
        audit.record(db, "user.bootstrap_admin_created", actor={"email": "deployment", "role": "system"},
                     target_type="user", target_id=user_id, details={"email": email, "role": SUPER_ADMIN,
                                                                     "via": SUPER_ADMIN_RECOVERY_ENV})
        log.warning("No Super Admin existed: created %s from %s. Sign in, set up MFA, then remove the variable.",
                    email, SUPER_ADMIN_RECOVERY_ENV)
        return "created"
    timestamp = now().isoformat()
    salt, digest = hash_password(value)
    db.execute("UPDATE users SET password_salt=?, password_hash=?, is_active=1, must_change_password=0, updated_at=? "
               "WHERE id=?", (salt, digest, timestamp, row["id"]))
    for table in ("user_mfa", "mfa_recovery_codes", "mfa_challenges"):
        db.execute(f"DELETE FROM {table} WHERE user_id=?", (row["id"],))
    db.execute("DELETE FROM auth_rate_limits WHERE key_hash=?",
               (hashlib.sha256(("email:" + row["email"].lower()).encode()).hexdigest(),))
    _revoke_sessions(db, row["id"])
    marker_salt, marker_digest = hash_password(value)
    db.execute("INSERT INTO admin_recovery_applied (salt, digest, applied_at) VALUES (?,?,?)",
               (marker_salt, marker_digest, timestamp))
    audit.record(db, "user.super_admin_recovered_env", actor={"email": "deployment", "role": "system"},
                 target_type="user", target_id=row["id"],
                 details={"email": row["email"], "password_changed": True, "mfa_reset": True, "sessions_revoked": "all"})
    log.warning("Super Admin %s recovered from %s. Sign in, set up MFA, then remove the variable.",
                row["email"], SUPER_ADMIN_RECOVERY_ENV)
    return "applied"


class LoginRequest(BaseModel):
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)
    password: str = Field(min_length=1, max_length=256)


class MfaVerifyRequest(BaseModel):
    mfa_token: str = Field(min_length=32, max_length=256)
    code: str = Field(min_length=6, max_length=32)


class PasswordConfirm(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class MfaCode(BaseModel):
    code: str = Field(min_length=6, max_length=32)


class MfaDisable(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=6, max_length=32)


class UserCreate(BaseModel):
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)
    display_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=256)
    # Only Investigators can be created. The single Super Admin is created at
    # installation (bootstrap) and can never be created through the API.
    role: str = Field(default=INVESTIGATOR, pattern="^investigator$")


class UserUpdate(BaseModel):
    # Roles cannot be changed: there is no promotion to Super Admin and the
    # Super Admin cannot be demoted. Unknown fields (including "role") are rejected.
    model_config = {"extra": "forbid"}
    is_active: bool | None = None
    display_name: str | None = Field(default=None, min_length=2, max_length=120)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class PasswordRecoveryRequest(BaseModel):
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)


class LoginCodeRequest(BaseModel):
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)


class LoginCodeVerify(BaseModel):
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)
    code: str = Field(pattern=r"^\d{6}$")


class PasswordRecoveryComplete(BaseModel):
    token: str = Field(min_length=32, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


def public_user(row, mfa_enabled: bool | None = None):
    data = {"id": row["id"], "email": row["email"], "display_name": row["display_name"],
            "role": row["role"], "role_label": ROLE_LABELS.get(row["role"], row["role"]),
            "is_active": bool(row["is_active"]),
            "tenant_id": row["tenant_id"] if "tenant_id" in row.keys() else "default",
            "created_at": row["created_at"],
            "email_verified_at": row["email_verified_at"] if "email_verified_at" in row.keys() else None,
            "must_change_password": bool(row["must_change_password"]) if "must_change_password" in row.keys() else False}
    if mfa_enabled is not None:
        data["mfa_enabled"] = mfa_enabled
    return data


def _record_email_verification(db, user_id: str, timestamp: str, method: str):
    changed = db.execute("UPDATE users SET email_verified_at=? WHERE id=? AND email_verified_at IS NULL",
                         (timestamp, user_id)).rowcount
    row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if changed:
        audit.record(db, "auth.email_verified", actor=public_user(row), target_type="user", target_id=user_id,
                     details={"method": method})
    return row


def _client_ip(request: Request) -> str:
    from app.request_context import client_ip
    return client_ip(request)


def _rate_limit_keys(email: str, ip: str) -> list[str]:
    return [
        hashlib.sha256(("email:" + email.lower()).encode()).hexdigest(),
        hashlib.sha256(("ip:" + ip).encode()).hexdigest(),
    ]


def _is_throttled(db: sqlite3.Connection, keys: list[str]) -> bool:
    timestamp = now().isoformat()
    rows = db.execute(
        f"SELECT locked_until FROM auth_rate_limits WHERE key_hash IN ({','.join('?' for _ in keys)})",
        keys,
    ).fetchall()
    return any(row["locked_until"] and row["locked_until"] > timestamp for row in rows)


def _lock_detail(db: sqlite3.Connection, keys: list[str]) -> str:
    """Tell the user how long to wait, so they stop retrying (each failure would extend nothing, but
    repeated tries while locked are the usual reason people think sign-in is broken)."""
    rows = db.execute(
        f"SELECT locked_until FROM auth_rate_limits WHERE key_hash IN ({','.join('?' for _ in keys)})", keys,
    ).fetchall()
    until = max((r["locked_until"] for r in rows if r["locked_until"]), default=None)
    try:
        seconds = (datetime.fromisoformat(until) - now()).total_seconds() if until else 0
    except ValueError:
        seconds = 0
    if seconds <= 0:
        return "Too many sign-in attempts. Try again later."
    minutes = max(1, int((seconds + 59) // 60))
    return f"Too many sign-in attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}."


def _assert_not_throttled(db: sqlite3.Connection, keys: list[str]):
    if _is_throttled(db, keys):
        raise HTTPException(status_code=429, detail=_lock_detail(db, keys))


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


def _allow_password_recovery(db: sqlite3.Connection, email: str, ip: str) -> bool:
    """Rate-limit recovery by hashed account and client IP without revealing account existence."""
    timestamp = now()
    cutoff = (timestamp - timedelta(minutes=PASSWORD_RECOVERY_WINDOW_MINUTES * 2)).isoformat()
    db.execute("DELETE FROM password_recovery_limits WHERE window_started_at < ?", (cutoff,))
    keys = [
        hashlib.sha256(("recovery-email:" + email.lower()).encode()).hexdigest(),
        hashlib.sha256(("recovery-ip:" + ip).encode()).hexdigest(),
    ]
    for key in keys:
        row = db.execute("SELECT blocked_until FROM password_recovery_limits WHERE key_hash=?", (key,)).fetchone()
        if row and row["blocked_until"] and row["blocked_until"] > timestamp.isoformat():
            return False
    allowed = True
    for key in keys:
        row = db.execute("SELECT * FROM password_recovery_limits WHERE key_hash=?", (key,)).fetchone()
        if row is None or timestamp - datetime.fromisoformat(row["window_started_at"]) > timedelta(minutes=PASSWORD_RECOVERY_WINDOW_MINUTES):
            count, started = 1, timestamp
        else:
            count, started = row["request_count"] + 1, datetime.fromisoformat(row["window_started_at"])
        blocked_until = None
        if count > PASSWORD_RECOVERY_LIMIT:
            blocked_until = (timestamp + timedelta(minutes=PASSWORD_RECOVERY_WINDOW_MINUTES)).isoformat()
            allowed = False
        db.execute(
            """INSERT INTO password_recovery_limits(key_hash,request_count,window_started_at,blocked_until)
               VALUES(?,?,?,?) ON CONFLICT(key_hash) DO UPDATE SET
               request_count=excluded.request_count,window_started_at=excluded.window_started_at,
               blocked_until=excluded.blocked_until""",
            (key, count, started.isoformat(), blocked_until),
        )
    return allowed


BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


def email_provider() -> str | None:
    """Which email delivery this deployment uses: "brevo" (HTTPS API, works on hosts that block SMTP ports, such as
    Railway's Free/Trial/Hobby plans), "smtp", or None when email is not set up."""
    if not os.getenv("AMLPRO_SMTP_FROM", "").strip():
        return None
    if os.getenv("AMLPRO_BREVO_API_KEY", "").strip():
        return "brevo"
    if os.getenv("AMLPRO_SMTP_HOST", "").strip():
        return "smtp"
    return None


def smtp_configured() -> bool:
    """Can this deployment send email at all (any provider)? Name kept for existing callers."""
    return email_provider() is not None


def _send_via_brevo(sender: str, to: str, subject: str, body: str) -> None:
    import httpx
    response = httpx.post(
        BREVO_API_URL, timeout=15,
        headers={"api-key": os.getenv("AMLPRO_BREVO_API_KEY", "").strip(), "accept": "application/json",
                 "content-type": "application/json"},
        json={"sender": {"email": sender, "name": os.getenv("AMLPRO_EMAIL_SENDER_NAME", "AMLPro").strip() or "AMLPro"},
              "to": [{"email": to}], "subject": subject, "textContent": body},
    )
    if response.status_code >= 300:
        # The provider's message explains the cause (for example an unverified sender); it never contains the key.
        try:
            reason = str(response.json().get("message") or response.json().get("code") or "")[:200]
        except ValueError:
            reason = ""
        raise RuntimeError(f"Brevo answered HTTP {response.status_code}" + (f": {reason}" if reason else ""))


def _send_via_smtp(sender: str, to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, sender, to
    message.set_content(body)
    username, password = os.getenv("AMLPRO_SMTP_USERNAME", ""), os.getenv("AMLPRO_SMTP_PASSWORD", "")
    with smtplib.SMTP(os.getenv("AMLPRO_SMTP_HOST").strip(), int(os.getenv("AMLPRO_SMTP_PORT", "587")), timeout=10) as smtp:
        if os.getenv("AMLPRO_SMTP_STARTTLS", "true").lower() == "true":
            smtp.starttls()
        if username:
            smtp.login(username, password)
        smtp.send_message(message)


def _send_email(to: str, subject: str, body: str) -> None:
    import logging
    provider = email_provider()
    if provider is None:
        raise RuntimeError("Email delivery is not configured")
    sender = os.getenv("AMLPRO_SMTP_FROM").strip()
    try:
        (_send_via_brevo if provider == "brevo" else _send_via_smtp)(sender, to, subject, body)
    except Exception as exc:
        # Operators need the cause in the logs; the recipient and credentials are not logged.
        logging.getLogger("amlpro.auth").warning("Email delivery via %s failed: %s: %s", provider,
                                                 type(exc).__name__, str(exc)[:240])
        raise


LOGIN_CODE_MINUTES = 10
LOGIN_CODE_MAX_ATTEMPTS = 5


def send_login_code_email(email: str, code: str):
    _send_email(email, "Your AMLPro sign-in code",
                f"Your AMLPro sign-in code is {code}\n\nIt expires in {LOGIN_CODE_MINUTES} minutes and works once. "
                "If you did not try to sign in, ignore this email; your password is unchanged.")


def _code_hash(user_id: str, code: str) -> str:
    return hashlib.sha256(f"{user_id}:{code}".encode()).hexdigest()


def email_delivery_configured() -> bool:
    """Server-wide setting (says nothing about any account): can this deployment send reset emails?"""
    return smtp_configured() and bool(os.getenv("AMLPRO_PASSWORD_RESET_URL", "").strip())


EMAIL_NOT_CONFIGURED = ("Password reset by email is not set up on this AMLPro server. "
                        "Ask your AMLPro Super Admin to reset your password.")


def send_password_reset_email(email: str, token: str):
    frontend_url = os.getenv("AMLPRO_PASSWORD_RESET_URL", "").strip()
    if not frontend_url:
        raise RuntimeError("AMLPRO_PASSWORD_RESET_URL is not configured")
    _send_email(email, "AMLPro password reset",
                "A password reset was requested for your AMLPro account. "
                f"Use this one-time link within {RESET_TOKEN_MINUTES} minutes:\n"
                f"{frontend_url}?token={token}\n\n"
                "If you did not request this, you can ignore this email.")


# ---------------------------------------------------------------- sessions

def _request_token(request: Request, authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            return token
    return request.cookies.get(COOKIE_NAME)


def _load_session(request: Request, authorization: str | None):
    token = _request_token(request, authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    timestamp = now()
    with db_connect() as db:
        row = db.execute(
            """SELECT u.*, s.scope AS session_scope, s.token_hash AS session_hash,
                      s.created_at AS session_created_at, s.last_seen_at AS session_last_seen_at,
                      s.stepped_up_at AS session_stepped_up_at
               FROM auth_sessions s JOIN users u ON u.id=s.user_id
               WHERE s.token_hash=? AND s.revoked_at IS NULL AND s.expires_at>? AND u.is_active=1""",
            (token_hash, timestamp.isoformat()),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=401, detail="Session expired or invalid")
        last_seen = datetime.fromisoformat(row["session_last_seen_at"] or row["session_created_at"])
        idle = idle_timeout_minutes()
        if idle > 0 and timestamp - last_seen > timedelta(minutes=idle):
            db.execute("UPDATE auth_sessions SET revoked_at=? WHERE token_hash=?", (timestamp.isoformat(), token_hash))
            audit.record(db, "auth.session_idle_timeout", actor=public_user(row), target_type="session",
                         target_id=token_hash[:16], details={"idle_minutes": idle})
            db.commit()
            raise HTTPException(status_code=401, detail="Session expired due to inactivity")
        if (timestamp - last_seen).total_seconds() >= LAST_SEEN_WRITE_SECONDS:
            db.execute("UPDATE auth_sessions SET last_seen_at=? WHERE token_hash=?", (timestamp.isoformat(), token_hash))
    return row


def get_session_user(request: Request, authorization: str | None = Header(default=None)):
    """Any valid session, including restricted MFA-enrollment sessions."""
    row = _load_session(request, authorization)
    user = public_user(row)
    user["session_scope"] = row["session_scope"]
    user["_session_hash"] = row["session_hash"]
    user["_stepped_up_at"] = row["session_stepped_up_at"]
    return user


def get_current_user(request: Request, authorization: str | None = Header(default=None)):
    """A fully authenticated session. Enrollment-only sessions are rejected."""
    row = _load_session(request, authorization)
    if row["session_scope"] != SCOPE_FULL:
        raise HTTPException(status_code=403, detail="MFA enrollment is required before accessing AMLPro")
    return public_user(row)


def require_recent_authentication(request: Request, authorization: str | None = Header(default=None)):
    """Step-up gate for sensitive actions: the session must have re-verified
    the user's second factor (or password when MFA is not enrolled) recently."""
    row = _load_session(request, authorization)
    if row["session_scope"] != SCOPE_FULL:
        raise HTTPException(status_code=403, detail="MFA enrollment is required before accessing AMLPro")
    window = step_up_minutes()
    stepped = row["session_stepped_up_at"]
    if window > 0 and (not stepped or now() - datetime.fromisoformat(stepped) > timedelta(minutes=window)):
        raise HTTPException(status_code=403, detail={
            "code": "step_up_required",
            "message": "Confirm your identity to continue with this sensitive action.",
            "valid_for_minutes": window,
        })
    return True


def require_roles(*roles):
    def dependency(user=Depends(get_current_user)):
        if user["role"] not in roles:
            audit.record_standalone("authz.denied", actor=user, outcome="denied",
                                    details={"required_roles": list(roles)})
            raise HTTPException(status_code=403, detail="Your role does not have permission for this action")
        return user
    return dependency


def _create_session(db: sqlite3.Connection, user_row, request: Request, scope: str, mfa_method: str | None = None):
    token = secrets.token_urlsafe(48)
    timestamp = now()
    lifetime = timedelta(hours=SESSION_HOURS) if scope == SCOPE_FULL else timedelta(minutes=ENROLLMENT_SESSION_MINUTES)
    expires = timestamp + lifetime
    ip, user_agent = _client_ip(request), (request.headers.get("user-agent") or "")[:300]
    signals = []
    if scope == SCOPE_FULL:
        from app import account_signals
        signals = account_signals.assess(db, user_row, ip, user_agent, timestamp)
    db.execute(
        "INSERT INTO auth_sessions (token_hash,user_id,expires_at,created_at,revoked_at,scope,mfa_method,ip,user_agent,last_seen_at,stepped_up_at) VALUES (?,?,?,?,NULL,?,?,?,?,?,?)",
        (hashlib.sha256(token.encode()).hexdigest(), user_row["id"], expires.isoformat(), timestamp.isoformat(),
         scope, mfa_method, _client_ip(request), (request.headers.get("user-agent") or "")[:300],
         timestamp.isoformat(), timestamp.isoformat() if scope == SCOPE_FULL else None),
    )
    if signals:
        from app import account_signals
        event = account_signals.record(db, user_row, ip, user_agent, signals)
        request.state.amlpro_sign_in_alert = [account_signals.SIGNAL_TEXT[s] for s in event["signals"]]
    return token, expires


def _set_session_cookies(response: Response, token: str, expires: datetime) -> str:
    max_age = max(60, int((expires - now()).total_seconds()))
    csrf_token = secrets.token_urlsafe(32)
    response.set_cookie(COOKIE_NAME, token, httponly=True, secure=is_production(),
                        samesite="strict", max_age=max_age, path="/")
    # Readable by first-party JavaScript so it can be echoed in X-CSRF-Token.
    response.set_cookie(CSRF_COOKIE_NAME, csrf_token, httponly=False, secure=is_production(),
                        samesite="strict", max_age=max_age, path="/")
    return csrf_token


def _clear_session_cookies(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/", samesite="strict")


def _revoke_sessions(db: sqlite3.Connection, user_id: str, except_hash: str | None = None):
    if except_hash:
        db.execute("UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL AND token_hash<>?",
                   (now().isoformat(), user_id, except_hash))
    else:
        db.execute("UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                   (now().isoformat(), user_id))


def _revoke_api_tokens(db: sqlite3.Connection, user_id: str) -> int:
    """Revoke every active API token of a user (S1.13): used when the account's credentials are reset or an
    administrator ends all access, so a token minted by someone who took over the account stops working too."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='api_tokens'").fetchone() is None:
        return 0
    return db.execute("UPDATE api_tokens SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                      (now().isoformat(), user_id)).rowcount


def _session_response(db, user_row, request: Request, response: Response, scope: str, mfa_method: str | None = None):
    token, expires = _create_session(db, user_row, request, scope, mfa_method)
    csrf_token = _set_session_cookies(response, token, expires)
    return {
        "user": public_user(user_row, mfa.is_enabled(db, user_row["id"])),
        "expires_at": expires.isoformat(),
        "csrf_token": csrf_token,
        "mfa_enrollment_required": scope == SCOPE_MFA_ENROLLMENT,
        # S1.13.01: shown to the person signing in; also listed under /auth/security-events.
        "sign_in_alert": getattr(request.state, "amlpro_sign_in_alert", None),
    }


# ---------------------------------------------------------------- login + MFA

@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response):
    email = payload.email.lower()
    keys = _rate_limit_keys(email, _client_ip(request))
    with db_connect() as db:
        if _is_throttled(db, keys):
            audit.record(db, "auth.login", outcome="denied", target_type="account", target_id=email,
                         details={"reason": "temporarily_locked"})
            db.commit()
            raise HTTPException(status_code=429, detail=_lock_detail(db, keys))
        row = db.execute("SELECT * FROM users WHERE email=? AND is_active=1", (email,)).fetchone()
        valid = row is not None and verify_password(payload.password, row["password_salt"], row["password_hash"])
        if row is None:
            # A self sign-up that is not active yet: with the right password, say why instead of "invalid".
            waiting = db.execute("SELECT * FROM users WHERE email=? AND is_active=0", (email,)).fetchone()
            if waiting is not None and verify_password(payload.password, waiting["password_salt"], waiting["password_hash"]):
                from app.signup import pending_message
                message = pending_message(waiting)
                if message:
                    audit.record(db, "auth.login", outcome="denied", target_type="account", target_id=email,
                                 details={"reason": "signup_" + str(waiting["signup_status"])})
                    db.commit()
                    raise HTTPException(status_code=403, detail=message)
        if not valid:
            _record_failed_login(db, keys)
            audit.record(db, "auth.login", outcome="failure", target_type="account", target_id=email,
                         tenant_id=row["tenant_id"] if row else None, details={"reason": "invalid_credentials"})
            db.commit()
            raise HTTPException(status_code=401, detail="Invalid email or password")
        return _after_first_factor(db, row, keys, request, response, "password")


def _after_first_factor(db, row, keys, request: Request, response: Response, method: str):
    """Shared by password and email-code sign-in: MFA, when enrolled, is still required afterwards."""
    actor = public_user(row)
    if mfa.is_enabled(db, row["id"]):
        challenge = secrets.token_urlsafe(48)
        timestamp = now()
        db.execute("DELETE FROM mfa_challenges WHERE user_id=? OR expires_at<?", (row["id"], timestamp.isoformat()))
        db.execute("INSERT INTO mfa_challenges (token_hash,user_id,expires_at,attempts,created_at) VALUES (?,?,?,0,?)",
                   (hashlib.sha256(challenge.encode()).hexdigest(), row["id"],
                    (timestamp + timedelta(minutes=MFA_CHALLENGE_MINUTES)).isoformat(), timestamp.isoformat()))
        audit.record(db, "auth.password_verified" if method == "password" else "auth.email_code_verified",
                     actor=actor, target_type="user", target_id=row["id"], details={"next_step": "mfa_challenge"})
        return {"mfa_required": True, "mfa_token": challenge,
                "methods": ["totp", "recovery_code"], "expires_in_seconds": MFA_CHALLENGE_MINUTES * 60}
    _clear_login_failures(db, keys)
    scope = SCOPE_MFA_ENROLLMENT if row["role"] in mfa.required_roles() else SCOPE_FULL
    audit.record(db, "auth.login", actor=actor, target_type="user", target_id=row["id"],
                 details={"session_scope": scope, "mfa": "not_enrolled", "first_factor": method})
    return _session_response(db, row, request, response, scope)


GENERIC_CODE_MESSAGE = "If the account exists, a sign-in code has been emailed. It expires in 10 minutes."


@router.post("/email/test")
def send_test_email(current=Depends(require_roles(SUPER_ADMIN))):
    """Super Admin: send a test email to their own address, to check sign-in codes and reset links will arrive.
    Returns the provider's reason on failure (never credentials)."""
    provider = email_provider()
    if provider is None:
        raise HTTPException(status_code=409, detail="Email is not set up on this server (no sender or provider)")
    try:
        _send_email(current["email"], "AMLPro test email",
                    "This is a test from AMLPro. Sign-in codes and password reset links from this server will arrive "
                    "like this message. If it went to spam, mark it as not spam.")
    except Exception as exc:
        with db_connect() as db:
            audit.record(db, "auth.email_test", actor=current, outcome="failure", target_type="email", target_id=provider)
        raise HTTPException(status_code=502, detail=f"Email via {provider} failed: {str(exc)[:240]}")
    with db_connect() as db:
        audit.record(db, "auth.email_test", actor=current, target_type="email", target_id=provider)
    return {"status": "sent", "provider": provider, "to": current["email"]}


@router.get("/options")
def sign_in_options():
    """Public: which sign-in methods this deployment offers (server settings only, nothing about accounts)."""
    from app.signup import signup_enabled
    return {"password": True, "email_code": smtp_configured(), "password_reset_email": email_delivery_configured(),
            "signup": signup_enabled()}


@router.post("/login/code/request")
def request_login_code(payload: LoginCodeRequest, request: Request):
    if not smtp_configured():
        return {"status": "unavailable", "message": "Sign-in by email code is not set up on this AMLPro server. Use your password."}
    email = payload.email.lower()
    with db_connect() as db:
        if not _allow_password_recovery(db, "code:" + email, _client_ip(request)):
            return {"status": "accepted", "message": GENERIC_CODE_MESSAGE}
        row = db.execute("SELECT * FROM users WHERE email=? AND is_active=1", (email,)).fetchone()
        if row:
            code = f"{secrets.randbelow(1_000_000):06d}"
            timestamp = now()
            db.execute("""INSERT INTO login_codes (user_id,code_hash,expires_at,attempts,created_at) VALUES (?,?,?,0,?)
                          ON CONFLICT(user_id) DO UPDATE SET code_hash=excluded.code_hash, expires_at=excluded.expires_at,
                          attempts=0, created_at=excluded.created_at""",
                       (row["id"], _code_hash(row["id"], code),
                        (timestamp + timedelta(minutes=LOGIN_CODE_MINUTES)).isoformat(), timestamp.isoformat()))
            delivered = True
            try:
                send_login_code_email(row["email"], code)
            except Exception:
                delivered = False
            audit.record(db, "auth.email_code_requested", actor=public_user(row), outcome="success" if delivered else "failure",
                         target_type="user", target_id=row["id"], details={"email_delivered": delivered})
    return {"status": "accepted", "message": GENERIC_CODE_MESSAGE}


@router.post("/login/code/verify")
def verify_login_code(payload: LoginCodeVerify, request: Request, response: Response):
    email = payload.email.lower()
    keys = _rate_limit_keys(email, _client_ip(request))
    with db_connect() as db:
        db.execute("BEGIN IMMEDIATE")
        _assert_not_throttled(db, keys)
        row = db.execute("SELECT * FROM users WHERE email=? AND is_active=1", (email,)).fetchone()
        stored = db.execute("SELECT * FROM login_codes WHERE user_id=?", (row["id"],)).fetchone() if row else None
        valid = (stored is not None and stored["expires_at"] > now().isoformat()
                 and stored["attempts"] < LOGIN_CODE_MAX_ATTEMPTS
                 and hmac.compare_digest(stored["code_hash"], _code_hash(row["id"], payload.code)))
        if not valid:
            if stored is not None:
                db.execute("UPDATE login_codes SET attempts=attempts+1 WHERE user_id=?", (row["id"],))
            _record_failed_login(db, keys)
            audit.record(db, "auth.login", outcome="failure", target_type="account", target_id=email,
                         tenant_id=row["tenant_id"] if row else None, details={"reason": "invalid_email_code"})
            db.commit()
            raise HTTPException(status_code=401, detail="Invalid or expired code")
        db.execute("DELETE FROM login_codes WHERE user_id=?", (row["id"],))
        row = _record_email_verification(db, row["id"], now().isoformat(), "email_code")
        return _after_first_factor(db, row, keys, request, response, "email_code")


@router.post("/mfa/verify")
def verify_mfa(payload: MfaVerifyRequest, request: Request, response: Response):
    token_hash = hashlib.sha256(payload.mfa_token.encode()).hexdigest()
    timestamp = now()
    with db_connect() as db:
        mfa.ensure_mfa_schema(db)
        challenge = db.execute("""
            SELECT c.*, u.email FROM mfa_challenges c JOIN users u ON u.id=c.user_id
            WHERE c.token_hash=? AND c.expires_at>? AND u.is_active=1
        """, (token_hash, timestamp.isoformat())).fetchone()
        if challenge is None:
            raise HTTPException(status_code=401, detail="MFA challenge is invalid or expired. Sign in again.")
        keys = _rate_limit_keys(challenge["email"], _client_ip(request))
        row = db.execute("SELECT * FROM users WHERE id=?", (challenge["user_id"],)).fetchone()
        actor = public_user(row)
        if _is_throttled(db, keys) or challenge["attempts"] >= MFA_CHALLENGE_MAX_ATTEMPTS:
            db.execute("DELETE FROM mfa_challenges WHERE token_hash=?", (token_hash,))
            audit.record(db, "auth.mfa_verify", actor=actor, outcome="denied", target_type="user",
                         target_id=row["id"], details={"reason": "too_many_attempts"})
            db.commit()
            raise HTTPException(status_code=429, detail=_lock_detail(db, keys))
        method = mfa.verify_second_factor(db, row["id"], payload.code, timestamp.isoformat())
        if method is None:
            db.execute("UPDATE mfa_challenges SET attempts=attempts+1 WHERE token_hash=?", (token_hash,))
            _record_failed_login(db, keys)
            audit.record(db, "auth.mfa_verify", actor=actor, outcome="failure", target_type="user",
                         target_id=row["id"], details={"reason": "invalid_code"})
            db.commit()
            raise HTTPException(status_code=401, detail="Invalid authentication code")
        db.execute("DELETE FROM mfa_challenges WHERE token_hash=?", (token_hash,))
        _clear_login_failures(db, keys)
        result = _session_response(db, row, request, response, SCOPE_FULL, method)
        result["recovery_codes_remaining"] = mfa.remaining_recovery_codes(db, row["id"])
        audit.record(db, "auth.login", actor=actor, target_type="user", target_id=row["id"],
                     details={"session_scope": SCOPE_FULL, "mfa": method})
        return result


@router.get("/mfa/status")
def mfa_status(user=Depends(get_session_user)):
    with db_connect() as db:
        row = mfa.mfa_row(db, user["id"])
        enabled = bool(row and row["enabled_at"])
        return {
            "enabled": enabled,
            "enabled_at": row["enabled_at"] if row else None,
            "required_for_role": user["role"] in mfa.required_roles(),
            "recovery_codes_remaining": mfa.remaining_recovery_codes(db, user["id"]) if enabled else 0,
            "session_scope": user["session_scope"],
        }


@router.post("/mfa/enroll/start")
def start_mfa_enrollment(payload: PasswordConfirm, user=Depends(get_session_user)):
    with db_connect() as db:
        row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        if not verify_password(payload.password, row["password_salt"], row["password_hash"]):
            audit.record(db, "mfa.enroll_start", actor=user, outcome="failure", target_type="user",
                         target_id=user["id"], details={"reason": "password_incorrect"})
            db.commit()
            raise HTTPException(status_code=401, detail="Password is incorrect")
        if mfa.is_enabled(db, user["id"]):
            raise HTTPException(status_code=409, detail="MFA is already enabled for this account")
        secret = mfa.new_secret()
        timestamp = now().isoformat()
        db.execute("""INSERT INTO user_mfa (user_id,pending_secret_encrypted,pending_created_at,last_used_step)
                      VALUES (?,?,?,0)
                      ON CONFLICT(user_id) DO UPDATE SET pending_secret_encrypted=excluded.pending_secret_encrypted,
                      pending_created_at=excluded.pending_created_at""",
                   (user["id"], mfa.encrypt_secret(secret), timestamp))
        audit.record(db, "mfa.enroll_start", actor=user, target_type="user", target_id=user["id"])
    return {"secret": secret, "otpauth_uri": mfa.provisioning_uri(secret, user["email"]),
            "issuer": mfa.ISSUER, "digits": mfa.TOTP_DIGITS, "period": mfa.TOTP_PERIOD}


@router.post("/mfa/enroll/confirm")
def confirm_mfa_enrollment(payload: MfaCode, user=Depends(get_session_user)):
    timestamp = now()
    with db_connect() as db:
        row = mfa.mfa_row(db, user["id"])
        if row is None or not row["pending_secret_encrypted"]:
            raise HTTPException(status_code=400, detail="Start MFA enrollment first")
        if row["enabled_at"]:
            raise HTTPException(status_code=409, detail="MFA is already enabled for this account")
        if datetime.fromisoformat(row["pending_created_at"]) < timestamp - timedelta(minutes=15):
            raise HTTPException(status_code=400, detail="Enrollment expired. Start MFA enrollment again.")
        secret = mfa.decrypt_secret(row["pending_secret_encrypted"])
        step = mfa.match_totp_step(secret, payload.code, 0)
        if step is None:
            audit.record(db, "mfa.enroll_confirm", actor=user, outcome="failure", target_type="user",
                         target_id=user["id"], details={"reason": "invalid_code"})
            db.commit()
            raise HTTPException(status_code=400, detail="Invalid authentication code. Check your authenticator app's time.")
        db.execute("""UPDATE user_mfa SET secret_encrypted=pending_secret_encrypted, pending_secret_encrypted=NULL,
                      pending_created_at=NULL, enabled_at=?, last_used_step=? WHERE user_id=?""",
                   (timestamp.isoformat(), step, user["id"]))
        codes = mfa.replace_recovery_codes(db, user["id"], timestamp.isoformat())
        # Upgrade this session; revoke every other session so pre-MFA sessions cannot linger.
        db.execute("UPDATE auth_sessions SET scope=?, mfa_method='totp', stepped_up_at=? WHERE token_hash=?",
                   (SCOPE_FULL, timestamp.isoformat(), user["_session_hash"]))
        if user["session_scope"] != SCOPE_FULL:
            db.execute("UPDATE auth_sessions SET expires_at=? WHERE token_hash=?",
                       ((timestamp + timedelta(hours=SESSION_HOURS)).isoformat(), user["_session_hash"]))
        _revoke_sessions(db, user["id"], except_hash=user["_session_hash"])
        audit.record(db, "mfa.enabled", actor=user, target_type="user", target_id=user["id"])
    return {"status": "mfa_enabled", "recovery_codes": codes,
            "notice": "Store these recovery codes offline. Each code works once and they will not be shown again."}


@router.post("/mfa/recovery-codes")
def regenerate_recovery_codes(payload: MfaCode, user=Depends(get_current_user)):
    timestamp = now().isoformat()
    with db_connect() as db:
        if not mfa.is_enabled(db, user["id"]):
            raise HTTPException(status_code=400, detail="MFA is not enabled")
        if mfa.verify_second_factor(db, user["id"], payload.code, timestamp) != "totp":
            audit.record(db, "mfa.recovery_codes_regenerated", actor=user, outcome="failure",
                         target_type="user", target_id=user["id"])
            db.commit()
            raise HTTPException(status_code=401, detail="Invalid authentication code")
        codes = mfa.replace_recovery_codes(db, user["id"], timestamp)
        audit.record(db, "mfa.recovery_codes_regenerated", actor=user, target_type="user", target_id=user["id"])
    return {"recovery_codes": codes}


@router.post("/mfa/disable")
def disable_mfa(payload: MfaDisable, request: Request, authorization: str | None = Header(default=None),
                user=Depends(get_current_user)):
    if user["role"] in mfa.required_roles():
        raise HTTPException(status_code=403, detail="MFA is mandatory for your role and cannot be disabled")
    timestamp = now().isoformat()
    with db_connect() as db:
        row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        if not mfa.is_enabled(db, user["id"]):
            raise HTTPException(status_code=400, detail="MFA is not enabled")
        if not verify_password(payload.password, row["password_salt"], row["password_hash"]) or \
                mfa.verify_second_factor(db, user["id"], payload.code, timestamp) is None:
            audit.record(db, "mfa.disabled", actor=user, outcome="failure", target_type="user", target_id=user["id"])
            db.commit()
            raise HTTPException(status_code=401, detail="Password or authentication code is incorrect")
        db.execute("DELETE FROM user_mfa WHERE user_id=?", (user["id"],))
        db.execute("DELETE FROM mfa_recovery_codes WHERE user_id=?", (user["id"],))
        token = _request_token(request, authorization)
        _revoke_sessions(db, user["id"], hashlib.sha256(token.encode()).hexdigest() if token else None)
        audit.record(db, "mfa.disabled", actor=user, target_type="user", target_id=user["id"])
    return {"status": "mfa_disabled"}


# ---------------------------------------------------------------- password lifecycle

@router.post("/password/change")
def change_password(payload: PasswordChange, request: Request, response: Response,
                    authorization: str | None = Header(default=None),
                    user=Depends(get_current_user)):
    validate_new_password(payload.new_password)
    with db_connect() as db:
        row = db.execute("SELECT * FROM users WHERE id=? AND is_active=1", (user["id"],)).fetchone()
        if row is None or not verify_password(payload.current_password, row["password_salt"], row["password_hash"]):
            audit.record(db, "auth.password_change", actor=user, outcome="failure", target_type="user",
                         target_id=user["id"], details={"reason": "current_password_incorrect"})
            db.commit()
            raise HTTPException(status_code=401, detail="Current password is incorrect")
        if verify_password(payload.new_password, row["password_salt"], row["password_hash"]):
            raise HTTPException(status_code=400, detail="New password must differ from current password")
        salt, digest = hash_password(payload.new_password)
        db.execute("UPDATE users SET password_salt=?,password_hash=?,must_change_password=0,updated_at=? WHERE id=?",
                   (salt, digest, now().isoformat(), user["id"]))
        _revoke_sessions(db, user["id"])
        audit.record(db, "auth.password_change", actor=user, target_type="user", target_id=user["id"],
                     details={"sessions_revoked": "all"})
    _clear_session_cookies(response)
    return {"status": "password_changed", "sessions_revoked": "all"}


@router.post("/password/recovery/request")
def request_password_recovery(payload: PasswordRecoveryRequest, request: Request):
    if not email_delivery_configured():
        # The same answer for every address, so it discloses nothing about accounts.
        return {"status": "unavailable", "message": EMAIL_NOT_CONFIGURED}
    email = payload.email.lower()
    with db_connect() as db:
        if not _allow_password_recovery(db, email, _client_ip(request)):
            audit.record(
                db, "auth.password_recovery_throttled", actor={"email": "system"}, outcome="denied",
                target_type="account", target_id=hashlib.sha256(email.encode()).hexdigest()[:16],
                details={"limit": PASSWORD_RECOVERY_LIMIT, "window_minutes": PASSWORD_RECOVERY_WINDOW_MINUTES},
            )
            return {"status": "accepted", "message": "If the account is eligible, password recovery instructions will be sent."}
        row = db.execute("SELECT * FROM users WHERE email=? AND is_active=1", (email,)).fetchone()
        if row:
            token = secrets.token_urlsafe(48)
            token_hash = hashlib.sha256(token.encode()).hexdigest()
            timestamp = now()
            db.execute("UPDATE password_reset_tokens SET used_at=? WHERE user_id=? AND used_at IS NULL",
                       (timestamp.isoformat(), row["id"]))
            db.execute("INSERT INTO password_reset_tokens VALUES (?,?,?,?,NULL)",
                       (token_hash, row["id"], (timestamp + timedelta(minutes=RESET_TOKEN_MINUTES)).isoformat(), timestamp.isoformat()))
            delivered = True
            try:
                send_password_reset_email(row["email"], token)
            except Exception:
                # Do not disclose account existence or token details in the API response.
                delivered = False
            audit.record(db, "auth.password_recovery_requested", actor=public_user(row),
                         outcome="success" if delivered else "failure", target_type="user",
                         target_id=row["id"], details={"email_delivered": delivered})
    return {"status": "accepted", "message": "If the account is eligible, password recovery instructions will be sent."}


@router.post("/password/recovery/complete")
def complete_password_recovery(payload: PasswordRecoveryComplete):
    validate_new_password(payload.new_password)
    token_hash = hashlib.sha256(payload.token.encode()).hexdigest()
    timestamp = now()
    with db_connect() as db:
        db.execute("BEGIN IMMEDIATE")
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
        _revoke_sessions(db, token_row["user_id"])
        tokens_revoked = _revoke_api_tokens(db, token_row["user_id"])
        user_row = _record_email_verification(db, token_row["user_id"], timestamp.isoformat(), "password_recovery")
        audit.record(db, "auth.password_reset_completed", actor=public_user(user_row), target_type="user",
                     target_id=token_row["user_id"], details={"sessions_revoked": "all", "mfa_still_required": True,
                                                              "api_tokens_revoked": tokens_revoked})
    return {"status": "password_reset", "sessions_revoked": "all", "api_tokens_revoked": tokens_revoked}


@router.get("/me")
def me(user=Depends(get_session_user)):
    with db_connect() as db:
        enabled = mfa.is_enabled(db, user["id"])
    clean = {k: v for k, v in user.items() if not k.startswith("_")}
    clean["mfa_enabled"] = enabled
    return {"user": clean, "mfa_enrollment_required": user["session_scope"] != SCOPE_FULL}


@router.post("/logout")
def logout(request: Request, response: Response, authorization: str | None = Header(default=None),
           user=Depends(get_session_user)):
    with db_connect() as db:
        db.execute("UPDATE auth_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL",
                   (now().isoformat(), user["_session_hash"]))
        audit.record(db, "auth.logout", actor=user, target_type="user", target_id=user["id"])
    _clear_session_cookies(response)
    return {"status": "logged_out"}


# ---------------------------------------------------------------- user administration

@router.get("/users")
def list_users(current=Depends(require_roles(SUPER_ADMIN))):
    with db_connect() as db:
        mfa.ensure_mfa_schema(db)
        rows = db.execute("""SELECT u.*, (m.enabled_at IS NOT NULL) AS mfa_on FROM users u
                             LEFT JOIN user_mfa m ON m.user_id=u.id
                             WHERE u.tenant_id=? ORDER BY u.created_at DESC""",
                          (current.get("tenant_id", "default"),)).fetchall()
    return {"items": [public_user(row, bool(row["mfa_on"])) for row in rows]}


@router.post("/users", status_code=201)
def create_user(payload: UserCreate, current=Depends(require_roles(SUPER_ADMIN)),
                _step_up=Depends(require_recent_authentication)):
    validate_new_password(payload.password)
    salt, digest = hash_password(payload.password)
    timestamp = now().isoformat()
    user_id = str(uuid.uuid4())
    try:
        from app import seats
        with db_connect() as db:
            seats.take(db, current.get("tenant_id", "default"))
            db.execute(
                "INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) VALUES (?,?,?,?,?,?,1,?,?,?)",
                (user_id, payload.email.lower(), payload.display_name, salt, digest, INVESTIGATOR, timestamp, timestamp, current.get("tenant_id", "default")),
            )
            audit.record(db, "user.created", actor=current, target_type="user", target_id=user_id,
                         details={"email": payload.email.lower(), "role": INVESTIGATOR})
            row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="A user with this email already exists")
    return public_user(row, False)


@router.patch("/users/{user_id}")
def update_user(user_id: str, payload: UserUpdate, current=Depends(require_roles(SUPER_ADMIN)),
                _step_up=Depends(require_recent_authentication)):
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No user fields supplied")
    with db_connect() as db:
        target = db.execute("SELECT * FROM users WHERE id=? AND tenant_id=?", (user_id, current.get("tenant_id", "default"))).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")
        if target["role"] == SUPER_ADMIN and changes.get("is_active") is False:
            raise HTTPException(status_code=409, detail="The Super Admin account cannot be deactivated")
        if changes.get("is_active") and not target["is_active"] and target["role"] == INVESTIGATOR:
            from app import seats
            seats.take(db, target["tenant_id"])
        changes["updated_at"] = now().isoformat()
        assignments = ", ".join(f"{key}=?" for key in changes)
        values = [int(value) if isinstance(value, bool) else value for value in changes.values()]
        db.execute(f"UPDATE users SET {assignments} WHERE id=?", (*values, user_id))
        if changes.get("is_active") is False:
            _revoke_sessions(db, user_id)
        audit.record(db, "user.updated", actor=current, target_type="user", target_id=user_id,
                     details={"changes": {k: v for k, v in changes.items() if k != "updated_at"},
                              "previous_role": target["role"]})
        row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        return public_user(row, mfa.is_enabled(db, user_id))


class TemporaryPassword(BaseModel):
    model_config = {"extra": "forbid"}
    temporary_password: str = Field(min_length=12, max_length=256)


@router.post("/users/{user_id}/password/reset")
def admin_set_temporary_password(user_id: str, payload: TemporaryPassword,
                                 current=Depends(require_roles(SUPER_ADMIN)),
                                 _step_up=Depends(require_recent_authentication)):
    """Super Admin gives an Investigator a temporary password (for a forgotten password when email is not set up).
    The Investigator's sessions are signed out and the account is flagged to choose a new password."""
    if user_id == current["id"]:
        raise HTTPException(status_code=400, detail="Use Change password for your own account")
    validate_new_password(payload.temporary_password)
    with db_connect() as db:
        row = db.execute("SELECT * FROM users WHERE id=? AND tenant_id=?",
                         (user_id, current.get("tenant_id", "default"))).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="User not found")
        if row["role"] == SUPER_ADMIN:
            raise HTTPException(status_code=403, detail="The Super Admin password cannot be reset here")
        salt, digest = hash_password(payload.temporary_password)
        db.execute("UPDATE users SET password_salt=?, password_hash=?, must_change_password=1, updated_at=? WHERE id=?",
                   (salt, digest, now().isoformat(), user_id))
        db.execute("DELETE FROM auth_rate_limits WHERE key_hash=?",
                   (hashlib.sha256(("email:" + row["email"].lower()).encode()).hexdigest(),))
        _revoke_sessions(db, user_id)
        audit.record(db, "user.temporary_password_set", actor=current, target_type="user", target_id=user_id,
                     details={"email": row["email"], "sessions_revoked": "all", "must_change_password": True})
    return {"status": "temporary_password_set", "must_change_password": True, "sessions_revoked": "all"}


@router.post("/users/{user_id}/mfa/reset")
def admin_reset_mfa(user_id: str, current=Depends(require_roles(SUPER_ADMIN)),
                    _step_up=Depends(require_recent_authentication)):
    if user_id == current["id"]:
        raise HTTPException(status_code=409, detail="The Super Admin's MFA can only be reset offline on the server "
                            "with the recovery command (see docs/AUTHENTICATION_RBAC.md)")
    with db_connect() as db:
        target = db.execute("SELECT * FROM users WHERE id=? AND tenant_id=?",
                            (user_id, current.get("tenant_id", "default"))).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")
        mfa.ensure_mfa_schema(db)
        db.execute("DELETE FROM user_mfa WHERE user_id=?", (user_id,))
        db.execute("DELETE FROM mfa_recovery_codes WHERE user_id=?", (user_id,))
        db.execute("DELETE FROM mfa_challenges WHERE user_id=?", (user_id,))
        _revoke_sessions(db, user_id)
        tokens_revoked = _revoke_api_tokens(db, user_id)
        audit.record(db, "mfa.reset_by_admin", actor=current, target_type="user", target_id=user_id,
                     details={"target_email": target["email"], "api_tokens_revoked": tokens_revoked})
    return {"status": "mfa_reset", "sessions_revoked": "all", "api_tokens_revoked": tokens_revoked,
            "notice": "The user must enroll MFA again at next sign-in if MFA is required for their role."}


# ---------------------------------------------------------------- step-up + session management

class StepUpRequest(BaseModel):
    code: str | None = Field(default=None, min_length=6, max_length=32)
    password: str | None = Field(default=None, min_length=1, max_length=256)


@router.post("/step-up")
def step_up(payload: StepUpRequest, request: Request, user=Depends(get_session_user)):
    if user["session_scope"] != SCOPE_FULL:
        raise HTTPException(status_code=403, detail="MFA enrollment is required before accessing AMLPro")
    timestamp = now()
    keys = _rate_limit_keys(user["email"], _client_ip(request))
    with db_connect() as db:
        if _is_throttled(db, keys):
            raise HTTPException(status_code=429, detail="Too many attempts. Try again later.")
        if mfa.is_enabled(db, user["id"]):
            method = mfa.verify_second_factor(db, user["id"], payload.code or "", timestamp.isoformat()) if payload.code else None
        else:
            row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
            method = "password" if payload.password and verify_password(
                payload.password, row["password_salt"], row["password_hash"]) else None
        if method is None:
            _record_failed_login(db, keys)
            audit.record(db, "auth.step_up", actor=user, outcome="failure", target_type="session",
                         target_id=user["_session_hash"][:16])
            db.commit()
            raise HTTPException(status_code=401, detail="Verification failed")
        db.execute("UPDATE auth_sessions SET stepped_up_at=? WHERE token_hash=?",
                   (timestamp.isoformat(), user["_session_hash"]))
        audit.record(db, "auth.step_up", actor=user, target_type="session",
                     target_id=user["_session_hash"][:16], details={"method": method})
    return {"status": "verified", "method": method,
            "valid_until": (timestamp + timedelta(minutes=step_up_minutes())).isoformat()}


def _public_session(row, current_hash: str) -> dict:
    return {"id": row["token_hash"][:16], "created_at": row["created_at"], "expires_at": row["expires_at"],
            "last_seen_at": row["last_seen_at"], "ip": row["ip"], "user_agent": row["user_agent"],
            "scope": row["scope"], "mfa_method": row["mfa_method"],
            "current": row["token_hash"] == current_hash}


@router.get("/sessions")
def list_my_sessions(user=Depends(get_session_user)):
    with db_connect() as db:
        rows = db.execute("""SELECT * FROM auth_sessions WHERE user_id=? AND revoked_at IS NULL AND expires_at>?
                             ORDER BY created_at DESC""", (user["id"], now().isoformat())).fetchall()
    return {"items": [_public_session(r, user["_session_hash"]) for r in rows],
            "idle_timeout_minutes": idle_timeout_minutes()}


@router.get("/security-events")
def my_security_events(user=Depends(get_session_user)):
    """Unusual sign-ins on the caller's account (S1.13.01), newest first."""
    from app import account_signals
    with db_connect() as db:
        account_signals.ensure_schema(db)
        rows = db.execute("SELECT * FROM account_security_events WHERE user_id=? ORDER BY created_at DESC LIMIT 50",
                          (user["id"],)).fetchall()
    return {"items": [account_signals.public_event(r) for r in rows],
            "note": "Signals describe a sign-in; they are not proof of misuse. If you do not recognise one, revoke your "
                    "other sessions and change your password."}


@router.post("/security-events/{event_id}/acknowledge")
def acknowledge_security_event(event_id: str, user=Depends(get_session_user)):
    from app import account_signals
    with db_connect() as db:
        account_signals.ensure_schema(db)
        result = db.execute("UPDATE account_security_events SET acknowledged_at=?, acknowledged_by=? "
                            "WHERE id=? AND user_id=? AND acknowledged_at IS NULL",
                            (now().isoformat(), user["email"], event_id, user["id"]))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Security event not found or already acknowledged")
        audit.record(db, "auth.security_event_acknowledged", actor=user, target_type="security_event", target_id=event_id)
    return {"id": event_id, "status": "acknowledged"}


@router.get("/admin/security-events")
def organisation_security_events(current=Depends(require_roles(SUPER_ADMIN))):
    """Unacknowledged unusual sign-ins across the Super Admin's organisation."""
    from app import account_signals
    with db_connect() as db:
        account_signals.ensure_schema(db)
        rows = db.execute("""SELECT e.*, u.email FROM account_security_events e JOIN users u ON u.id=e.user_id
                             WHERE e.tenant_id=? AND e.acknowledged_at IS NULL ORDER BY e.created_at DESC LIMIT 200""",
                          (current.get("tenant_id", "default"),)).fetchall()
    return {"items": [account_signals.public_event(r) | {"email": r["email"]} for r in rows]}


@router.delete("/sessions/{session_id}")
def revoke_my_session(session_id: str, user=Depends(get_session_user)):
    if len(session_id) != 16:
        raise HTTPException(status_code=404, detail="Session not found")
    with db_connect() as db:
        result = db.execute("""UPDATE auth_sessions SET revoked_at=? WHERE user_id=? AND substr(token_hash,1,16)=?
                               AND revoked_at IS NULL""", (now().isoformat(), user["id"], session_id))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Session not found")
        audit.record(db, "auth.session_revoked", actor=user, target_type="session", target_id=session_id)
    return {"status": "revoked", "id": session_id}


@router.post("/sessions/revoke-others")
def revoke_other_sessions(user=Depends(get_session_user)):
    with db_connect() as db:
        _revoke_sessions(db, user["id"], except_hash=user["_session_hash"])
        audit.record(db, "auth.sessions_revoked", actor=user, target_type="user", target_id=user["id"],
                     details={"scope": "other_sessions"})
    return {"status": "revoked_other_sessions"}


@router.post("/users/{user_id}/sessions/revoke")
def admin_revoke_user_sessions(user_id: str, current=Depends(require_roles(SUPER_ADMIN)),
                               _step_up=Depends(require_recent_authentication)):
    with db_connect() as db:
        target = db.execute("SELECT * FROM users WHERE id=? AND tenant_id=?",
                            (user_id, current.get("tenant_id", "default"))).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")
        _revoke_sessions(db, user_id)
        tokens_revoked = _revoke_api_tokens(db, user_id)
        audit.record(db, "auth.sessions_revoked_by_admin", actor=current, target_type="user", target_id=user_id,
                     details={"target_email": target["email"], "api_tokens_revoked": tokens_revoked})
    return {"status": "sessions_revoked", "user_id": user_id, "api_tokens_revoked": tokens_revoked}
