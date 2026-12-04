"""TOTP multi-factor authentication primitives (RFC 6238 / RFC 4226).

Secrets are stored encrypted (Fernet, AES-128-CBC + HMAC-SHA256) and recovery
codes are stored only as SHA-256 hashes. A TOTP time-step can be used only once
per user to prevent replay of an intercepted code.
"""
import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
import struct
import time
from urllib.parse import quote

from app.crypto_utils import b32_secret, decrypt_text, encrypt_text, is_production

TOTP_DIGITS = 6
TOTP_PERIOD = 30
TOTP_WINDOW = 1  # accept one step of clock drift either side
RECOVERY_CODE_COUNT = 10
ISSUER = os.getenv("AMLPRO_MFA_ISSUER", "AMLPro")


def ensure_mfa_schema(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS user_mfa (
        user_id TEXT PRIMARY KEY REFERENCES users(id),
        secret_encrypted TEXT,
        pending_secret_encrypted TEXT,
        pending_created_at TEXT,
        enabled_at TEXT,
        last_used_step INTEGER NOT NULL DEFAULT 0
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS mfa_recovery_codes (
        code_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES users(id),
        created_at TEXT NOT NULL,
        used_at TEXT
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_recovery_user ON mfa_recovery_codes(user_id)")
    db.execute("""CREATE TABLE IF NOT EXISTS mfa_challenges (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES users(id),
        expires_at TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )""")


def required_roles() -> set[str]:
    """Roles that must use MFA. The Super Admin ALWAYS needs MFA (master prompt,
    section 4); AMLPRO_MFA_REQUIRED_ROLES can additionally require it for
    investigators. Legacy names (admin/analyst/senior_analyst) are accepted."""
    from app.roles import SUPER_ADMIN, normalise
    raw = os.getenv("AMLPRO_MFA_REQUIRED_ROLES") or ""
    return {SUPER_ADMIN} | {normalise(role) for role in raw.split(",") if role.strip()}


def _b32decode(secret: str) -> bytes:
    padded = secret.upper() + "=" * (-len(secret) % 8)
    return base64.b32decode(padded)


def hotp(secret: str, counter: int, digits: int = TOTP_DIGITS) -> str:
    digest = hmac.new(_b32decode(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def current_step(at: float | None = None) -> int:
    return int((time.time() if at is None else at) // TOTP_PERIOD)


def totp(secret: str, at: float | None = None) -> str:
    return hotp(secret, current_step(at))


def match_totp_step(secret: str, code: str, last_used_step: int = 0, at: float | None = None) -> int | None:
    """Return the matching time-step for ``code`` or None. Reused steps are rejected."""
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) != TOTP_DIGITS:
        return None
    step = current_step(at)
    for candidate in range(step - TOTP_WINDOW, step + TOTP_WINDOW + 1):
        if candidate > last_used_step and hmac.compare_digest(hotp(secret, candidate), code):
            return candidate
    return None


def new_secret() -> str:
    return b32_secret(20)


def provisioning_uri(secret: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}")
    return (f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}"
            f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_PERIOD}")


def hash_recovery_code(code: str) -> str:
    normalized = code.strip().lower().replace("-", "").replace(" ", "")
    return hashlib.sha256(("amlpro-recovery:" + normalized).encode()).hexdigest()


def generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    codes = []
    for _ in range(count):
        raw = secrets.token_hex(6)
        codes.append(f"{raw[:4]}-{raw[4:8]}-{raw[8:]}")
    return codes


def encrypt_secret(secret: str) -> str:
    return encrypt_text(secret)


def decrypt_secret(value: str) -> str:
    return decrypt_text(value)


def mfa_row(db: sqlite3.Connection, user_id: str):
    ensure_mfa_schema(db)
    return db.execute("SELECT * FROM user_mfa WHERE user_id=?", (user_id,)).fetchone()


def is_enabled(db: sqlite3.Connection, user_id: str) -> bool:
    row = mfa_row(db, user_id)
    return bool(row and row["enabled_at"] and row["secret_encrypted"])


def replace_recovery_codes(db: sqlite3.Connection, user_id: str, timestamp: str) -> list[str]:
    codes = generate_recovery_codes()
    db.execute("DELETE FROM mfa_recovery_codes WHERE user_id=?", (user_id,))
    db.executemany("INSERT INTO mfa_recovery_codes (code_hash,user_id,created_at,used_at) VALUES (?,?,?,NULL)",
                   [(hash_recovery_code(code), user_id, timestamp) for code in codes])
    return codes


def verify_second_factor(db: sqlite3.Connection, user_id: str, code: str, timestamp: str) -> str | None:
    """Verify a TOTP or recovery code for an enrolled user. Returns the method used."""
    row = mfa_row(db, user_id)
    if not row or not row["enabled_at"]:
        return None
    cleaned = (code or "").strip()
    if cleaned.replace(" ", "").isdigit():
        step = match_totp_step(decrypt_secret(row["secret_encrypted"]), cleaned, row["last_used_step"])
        if step is None:
            return None
        db.execute("UPDATE user_mfa SET last_used_step=? WHERE user_id=?", (step, user_id))
        return "totp"
    result = db.execute(
        "UPDATE mfa_recovery_codes SET used_at=? WHERE code_hash=? AND user_id=? AND used_at IS NULL",
        (timestamp, hash_recovery_code(cleaned), user_id),
    )
    return "recovery_code" if result.rowcount == 1 else None


def remaining_recovery_codes(db: sqlite3.Connection, user_id: str) -> int:
    ensure_mfa_schema(db)
    return db.execute("SELECT COUNT(*) FROM mfa_recovery_codes WHERE user_id=? AND used_at IS NULL",
                      (user_id,)).fetchone()[0]
