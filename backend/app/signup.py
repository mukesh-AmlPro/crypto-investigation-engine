"""Self sign-up with email verification and Super Admin approval.

Flow: a visitor submits name, email, organisation and password -> a 6-digit code is emailed -> the visitor enters it
(email verified) -> the account waits as ``pending`` -> the Super Admin approves (account becomes an active
Investigator) or rejects it. The visitor is emailed at each step.

Safety:
- Responses never reveal whether an email already has an account; the owner of an existing address gets a
  "someone tried to sign up" email instead.
- Requests are throttled per email and per client IP in the database.
- Pending, unverified and rejected accounts are inactive: they cannot sign in, and signing in with the right password
  explains the state instead of a generic error.
- Sign-up needs working email (the code must be delivered); it can be turned off with AMLPRO_SELF_SIGNUP=0.
- Every step is audited.
"""
import hashlib
import hmac
import os
import re
import secrets
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app import audit
from app.auth import (INVESTIGATOR, SUPER_ADMIN, _allow_password_recovery, _client_ip, _send_email, db_connect,
                      hash_password, now, public_user, require_recent_authentication, require_roles, smtp_configured,
                      validate_new_password)

router = APIRouter(prefix="/api/v1/auth", tags=["Self sign-up"])

CODE_MINUTES = 15
CODE_MAX_ATTEMPTS = 5
UNVERIFIED = "unverified"
PENDING = "pending"
REJECTED = "rejected"
GENERIC = ("If this email can be used, we have sent a 6-digit verification code to it. "
           "It expires in 15 minutes.")
EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def signup_enabled() -> bool:
    return smtp_configured() and os.getenv("AMLPRO_SELF_SIGNUP", "1").strip().lower() not in ("0", "false", "no", "off")


from app.public_site import TERMS_VERSION  # noqa: E402


def ensure_schema(db):
    columns = {r[1] for r in db.execute("PRAGMA table_info(users)")}
    if "signup_status" not in columns:
        db.execute("ALTER TABLE users ADD COLUMN signup_status TEXT")
    if "organization" not in columns:
        db.execute("ALTER TABLE users ADD COLUMN organization TEXT NOT NULL DEFAULT ''")
    if "terms_accepted_at" not in columns:  # DPDP: keep a record of the consent given at sign-up
        db.execute("ALTER TABLE users ADD COLUMN terms_accepted_at TEXT")
        db.execute("ALTER TABLE users ADD COLUMN terms_version TEXT")
    db.execute("""CREATE TABLE IF NOT EXISTS signup_codes (
        user_id TEXT PRIMARY KEY REFERENCES users(id), code_hash TEXT NOT NULL, expires_at TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)""")


def _code_hash(user_id: str, code: str) -> str:
    return hashlib.sha256(f"signup:{user_id}:{code}".encode()).hexdigest()


def _clean_email(value: str) -> str:
    email = (value or "").strip().lower()
    if not EMAIL_RE.fullmatch(email) or len(email) > 254:
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    return email


def _send_quietly(to: str, subject: str, body: str) -> bool:
    try:
        _send_email(to, subject, body)
        return True
    except Exception:  # logged by _send_email; the response stays generic
        return False


def _issue_code(db, user_id: str, email: str) -> bool:
    code = f"{secrets.randbelow(1_000_000):06d}"
    timestamp = now()
    db.execute("INSERT OR REPLACE INTO signup_codes (user_id, code_hash, expires_at, attempts, created_at) VALUES (?,?,?,0,?)",
               (user_id, _code_hash(user_id, code), (timestamp + timedelta(minutes=CODE_MINUTES)).isoformat(),
                timestamp.isoformat()))
    return _send_quietly(email, "Verify your AMLPro email",
                         f"Your AMLPro verification code is {code}\n\nIt expires in {CODE_MINUTES} minutes. "
                         "After you verify, the AMLPro Super Admin reviews your request and you will get an email.\n"
                         "If you did not sign up, ignore this email.")


def pending_message(row) -> str | None:
    """Explain why a correct password cannot sign in yet (None for normal accounts)."""
    status = row["signup_status"] if "signup_status" in row.keys() else None
    if status == UNVERIFIED:
        return "Verify your email first: enter the 6-digit code we emailed you (Create account → I already have a code)."
    if status == PENDING:
        return "Your account is waiting for approval by the AMLPro Super Admin. You will get an email when it is approved."
    if status == REJECTED:
        return "Your sign-up request was not approved. Contact the AMLPro Super Admin."
    return None


class SignupIn(BaseModel):
    model_config = {"extra": "forbid"}
    display_name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=3, max_length=254)
    organization: str = Field(default="", max_length=120)
    password: str = Field(min_length=12, max_length=256)
    accept_terms: bool = False  # "I agree to the Terms and Privacy Policy" (required)


class VerifyIn(BaseModel):
    model_config = {"extra": "forbid"}
    email: str = Field(min_length=3, max_length=254)
    code: str = Field(min_length=6, max_length=12)


class ResendIn(BaseModel):
    model_config = {"extra": "forbid"}
    email: str = Field(min_length=3, max_length=254)


class RejectIn(BaseModel):
    model_config = {"extra": "forbid"}
    reason: str = Field(default="", max_length=500)


def _require_enabled():
    if not signup_enabled():
        raise HTTPException(status_code=503, detail="Sign-up is not available on this server. Ask the AMLPro Super Admin for an account.")


@router.post("/signup", status_code=202)
def signup(payload: SignupIn, request: Request):
    _require_enabled()
    email = _clean_email(payload.email)
    name = " ".join(payload.display_name.split())
    org = " ".join(payload.organization.split())
    if any(not ch.isprintable() for ch in name + org):
        raise HTTPException(status_code=422, detail="Name and organisation must be plain text")
    if payload.accept_terms is not True:
        raise HTTPException(status_code=422, detail="Please accept the Terms and Privacy Policy")
    validate_new_password(payload.password)
    with db_connect() as db:
        ensure_schema(db)
        if not _allow_password_recovery(db, "signup:" + email, _client_ip(request)):
            raise HTTPException(status_code=429, detail="Too many sign-up attempts. Try again later.")
        existing = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        timestamp = now().isoformat()
        salt, digest = hash_password(payload.password)
        if existing is not None and existing["signup_status"] != UNVERIFIED:
            audit.record(db, "auth.signup_requested", actor={"email": email}, outcome="denied",
                         target_type="user", target_id=existing["id"], details={"reason": "email_in_use"})
            db.commit()
            _send_quietly(email, "AMLPro sign-up attempt",
                          "Someone tried to create an AMLPro account with this email, which already has one. "
                          "If it was you, sign in or use Forgot password. Otherwise you can ignore this email.")
            return {"status": "accepted", "message": GENERIC}
        if existing is not None:  # an earlier unverified attempt: start again with the new details
            user_id = existing["id"]
            db.execute("UPDATE users SET display_name=?, organization=?, password_salt=?, password_hash=?, updated_at=? WHERE id=?",
                       (name, org, salt, digest, timestamp, user_id))
        else:
            user_id = str(uuid.uuid4())
            db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,"
                       "tenant_id,signup_status,organization) VALUES (?,?,?,?,?,?,0,?,?,?,?,?)",
                       (user_id, email, name, salt, digest, INVESTIGATOR, timestamp, timestamp, "default", UNVERIFIED, org))
        db.execute("UPDATE users SET terms_accepted_at=?, terms_version=? WHERE id=?", (timestamp, TERMS_VERSION, user_id))
        sent = _issue_code(db, user_id, email)
        audit.record(db, "auth.signup_requested", actor={"email": email}, outcome="success" if sent else "failure",
                     target_type="user", target_id=user_id, details={"code_emailed": sent, "terms_version": TERMS_VERSION})
    return {"status": "accepted", "message": GENERIC}


@router.post("/signup/resend", status_code=202)
def resend(payload: ResendIn, request: Request):
    _require_enabled()
    email = _clean_email(payload.email)
    with db_connect() as db:
        ensure_schema(db)
        if not _allow_password_recovery(db, "signup:" + email, _client_ip(request)):
            raise HTTPException(status_code=429, detail="Too many requests. Try again later.")
        row = db.execute("SELECT * FROM users WHERE email=? AND signup_status=?", (email, UNVERIFIED)).fetchone()
        if row is not None:
            _issue_code(db, row["id"], email)
    return {"status": "accepted", "message": GENERIC}


@router.post("/signup/verify")
def verify(payload: VerifyIn, request: Request):
    _require_enabled()
    email = _clean_email(payload.email)
    code = re.sub(r"\D", "", payload.code)
    invalid = HTTPException(status_code=400, detail="The code is wrong or has expired. Request a new one.")
    with db_connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM users WHERE email=? AND signup_status=?", (email, UNVERIFIED)).fetchone()
        stored = db.execute("SELECT * FROM signup_codes WHERE user_id=?", (row["id"],)).fetchone() if row else None
        if stored is None or stored["expires_at"] < now().isoformat() or stored["attempts"] >= CODE_MAX_ATTEMPTS:
            raise invalid
        if len(code) != 6 or not hmac.compare_digest(stored["code_hash"], _code_hash(row["id"], code)):
            db.execute("UPDATE signup_codes SET attempts=attempts+1 WHERE user_id=?", (row["id"],))
            audit.record(db, "auth.signup_verified", actor={"email": email}, outcome="failure", target_type="user",
                         target_id=row["id"], details={"reason": "code_incorrect"})
            db.commit()
            raise invalid
        timestamp = now().isoformat()
        db.execute("DELETE FROM signup_codes WHERE user_id=?", (row["id"],))
        db.execute("UPDATE users SET signup_status=?, email_verified_at=?, updated_at=? WHERE id=?",
                   (PENDING, timestamp, timestamp, row["id"]))
        audit.record(db, "auth.signup_verified", actor={"email": email}, target_type="user", target_id=row["id"])
        admins = [r["email"] for r in db.execute("SELECT email FROM users WHERE role=? AND is_active=1", (SUPER_ADMIN,))]
    for admin in admins:
        _send_quietly(admin, "AMLPro: new account waiting for approval",
                      f"{row['display_name']} <{email}>" + (f" from {row['organization']}" if row["organization"] else "")
                      + " verified their email and is waiting for approval.\nOpen AMLPro → Users to approve or reject.")
    return {"status": PENDING, "message": "Email verified. The AMLPro Super Admin will review your request; "
                                          "you will get an email when your account is approved."}


def _target(db, user_id: str, current: dict):
    ensure_schema(db)
    row = db.execute("SELECT * FROM users WHERE id=? AND tenant_id=?", (user_id, current.get("tenant_id", "default"))).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")
    return row


@router.get("/signups")
def list_signups(current=Depends(require_roles(SUPER_ADMIN))):
    with db_connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT * FROM users WHERE tenant_id=? AND signup_status IN (?,?,?) ORDER BY created_at DESC",
                          (current.get("tenant_id", "default"), PENDING, UNVERIFIED, REJECTED)).fetchall()
    return {"items": [{**public_user(r), "signup_status": r["signup_status"], "organization": r["organization"]} for r in rows]}


@router.post("/signups/{user_id}/approve")
def approve(user_id: str, current=Depends(require_roles(SUPER_ADMIN)), _step_up=Depends(require_recent_authentication)):
    with db_connect() as db:
        row = _target(db, user_id, current)
        if row["signup_status"] not in (PENDING, REJECTED):
            raise HTTPException(status_code=409, detail="Only verified sign-up requests can be approved")
        from app import seats
        seats.take(db, row["tenant_id"])
        db.execute("UPDATE users SET is_active=1, signup_status=NULL, role=?, updated_at=? WHERE id=?",
                   (INVESTIGATOR, now().isoformat(), user_id))
        audit.record(db, "user.signup_approved", actor=current, target_type="user", target_id=user_id,
                     details={"email": row["email"]})
        updated = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    _send_quietly(row["email"], "Your AMLPro account is approved",
                  "Your AMLPro account has been approved. Sign in with your email and password at "
                  + (os.getenv("AMLPRO_PASSWORD_RESET_URL", "").strip() or "the AMLPro dashboard") + ".")
    return public_user(updated)


@router.post("/signups/{user_id}/reject")
def reject(user_id: str, payload: RejectIn, current=Depends(require_roles(SUPER_ADMIN)),
           _step_up=Depends(require_recent_authentication)):
    with db_connect() as db:
        row = _target(db, user_id, current)
        if row["signup_status"] not in (PENDING, UNVERIFIED):
            raise HTTPException(status_code=409, detail="Only open sign-up requests can be rejected")
        db.execute("UPDATE users SET is_active=0, signup_status=?, updated_at=? WHERE id=?", (REJECTED, now().isoformat(), user_id))
        audit.record(db, "user.signup_rejected", actor=current, target_type="user", target_id=user_id,
                     details={"email": row["email"], "reason": payload.reason.strip()[:500]})
    if row["signup_status"] == PENDING:
        _send_quietly(row["email"], "Your AMLPro sign-up request",
                      "Your AMLPro sign-up request was not approved." + (f"\nReason: {payload.reason.strip()}" if payload.reason.strip() else ""))
    return {"status": REJECTED}
