"""Session-bound WebAuthn passkey enrollment and step-up authentication.

This module deliberately does not implement passwordless login. Origins and RP ID
must be configured by the deployment; request headers are never trusted for them.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app import audit
from app.auth import db_connect, get_session_user, require_recent_authentication
from app.crypto_utils import is_production

router = APIRouter(prefix="/api/v1/auth/passkeys", tags=["Passkeys"])
CHALLENGE_MINUTES = 5
MAX_CREDENTIALS = 10
NAME_PATTERN = re.compile(r"^[^\x00-\x1f\x7f]{1,80}$")


def _configuration() -> tuple[str, list[str]]:
    rp_id = os.getenv("AMLPRO_WEBAUTHN_RP_ID", "").strip().lower()
    raw = os.getenv("AMLPRO_WEBAUTHN_ORIGINS", "")
    try:
        origins = json.loads(raw)
    except (TypeError, ValueError):
        origins = None
    if not rp_id or not isinstance(origins, list) or not origins or not all(isinstance(x, str) for x in origins):
        raise HTTPException(status_code=503, detail="Passkeys are not configured on this server")
    normalized = []
    for origin in origins:
        parsed = urlsplit(origin)
        host = (parsed.hostname or "").lower()
        if (parsed.scheme not in ("https", "http") or not host or parsed.username or parsed.password
                or parsed.path or parsed.query or parsed.fragment or origin != f"{parsed.scheme}://{parsed.netloc}"):
            raise HTTPException(status_code=503, detail="Passkeys are not configured on this server")
        if host != rp_id and not host.endswith("." + rp_id):
            raise HTTPException(status_code=503, detail="Passkeys are not configured on this server")
        if parsed.scheme != "https" and not (not is_production() and host in ("localhost", "127.0.0.1", "::1")):
            raise HTTPException(status_code=503, detail="Passkeys are not configured on this server")
        normalized.append(origin)
    if len(set(normalized)) != len(normalized):
        raise HTTPException(status_code=503, detail="Passkeys are not configured on this server")
    return rp_id, normalized


def _schema(db: sqlite3.Connection) -> None:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS webauthn_credentials (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        tenant_id TEXT NOT NULL,
        name TEXT NOT NULL,
        credential_id TEXT NOT NULL UNIQUE,
        public_key TEXT NOT NULL,
        sign_count INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        last_used_at TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_webauthn_user ON webauthn_credentials(tenant_id,user_id,created_at);
    CREATE TABLE IF NOT EXISTS webauthn_challenges (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        session_hash TEXT NOT NULL,
        purpose TEXT NOT NULL CHECK(purpose IN ('registration','assertion')),
        challenge TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        used_at TEXT,
        created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_webauthn_challenge ON webauthn_challenges(user_id,session_hash,purpose,expires_at);
    """)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _require_full_session(user: dict) -> None:
    if user.get("session_scope") != "full" or not user.get("_session_hash"):
        raise HTTPException(status_code=403, detail="A full authenticated session is required")


def _create_challenge(db, user, purpose: str, challenge: str) -> str:
    _schema(db)
    timestamp = _now()
    db.execute(
        "UPDATE webauthn_challenges SET used_at=? WHERE user_id=? AND session_hash=? AND purpose=? AND used_at IS NULL",
        (timestamp.isoformat(), user["id"], user["_session_hash"], purpose),
    )
    challenge_id = str(uuid.uuid4())
    db.execute(
        "INSERT INTO webauthn_challenges(id,user_id,session_hash,purpose,challenge,expires_at,created_at) VALUES(?,?,?,?,?,?,?)",
        (challenge_id, user["id"], user["_session_hash"], purpose, challenge,
         (timestamp + timedelta(minutes=CHALLENGE_MINUTES)).isoformat(), timestamp.isoformat()),
    )
    return challenge_id


def _consume_challenge(db, challenge_id: str, user: dict, purpose: str) -> bytes:
    _schema(db)
    timestamp = _now().isoformat()
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        """SELECT challenge FROM webauthn_challenges WHERE id=? AND user_id=? AND session_hash=?
           AND purpose=? AND used_at IS NULL AND expires_at>?""",
        (challenge_id, user["id"], user["_session_hash"], purpose, timestamp),
    ).fetchone()
    if not row:
        db.rollback()
        raise HTTPException(status_code=400, detail="Passkey challenge is invalid or expired")
    db.execute("UPDATE webauthn_challenges SET used_at=? WHERE id=? AND used_at IS NULL",
               (timestamp, challenge_id))
    db.commit()  # Burn the one-use challenge before parsing attacker-controlled credential data.
    return base64url_to_bytes(row["challenge"])


class RegistrationStart(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class RegistrationFinish(BaseModel):
    challenge_id: str
    name: str = Field(min_length=1, max_length=80)
    credential: dict


class AssertionFinish(BaseModel):
    challenge_id: str
    credential: dict


@router.get("")
def list_passkeys(user=Depends(get_session_user)):
    _require_full_session(user)
    with db_connect() as db:
        _schema(db)
        rows = db.execute(
            "SELECT id,name,created_at,last_used_at FROM webauthn_credentials WHERE user_id=? AND tenant_id=? ORDER BY created_at",
            (user["id"], user["tenant_id"]),
        ).fetchall()
    return {"passkeys": [dict(r) for r in rows]}


@router.post("/registration/options")
def registration_options(payload: RegistrationStart, user=Depends(get_session_user),
                         _recent=Depends(require_recent_authentication)):
    _require_full_session(user)
    name = payload.name.strip()
    if not NAME_PATTERN.fullmatch(name):
        raise HTTPException(status_code=422, detail="Passkey name is invalid")
    rp_id, _origins = _configuration()
    with db_connect() as db:
        _schema(db)
        count = db.execute("SELECT COUNT(*) FROM webauthn_credentials WHERE user_id=? AND tenant_id=?",
                           (user["id"], user["tenant_id"])).fetchone()[0]
        if count >= MAX_CREDENTIALS:
            raise HTTPException(status_code=409, detail="Passkey limit reached")
        existing = db.execute("SELECT credential_id FROM webauthn_credentials WHERE user_id=? AND tenant_id=?",
                              (user["id"], user["tenant_id"])).fetchall()
        options = generate_registration_options(
            rp_id=rp_id, rp_name="AMLPro",
            user_id=user["id"].encode("utf-8"),
            user_name=user["email"], user_display_name=user.get("display_name") or user["email"],
            exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(r["credential_id"])) for r in existing],
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.REQUIRED),
        )
        serialized = json.loads(options_to_json(options))
        challenge_id = _create_challenge(db, user, "registration", serialized["challenge"])
        audit.record(db, "auth.passkey_registration_started", actor=user, target_type="user", target_id=user["id"])
    return {"challenge_id": challenge_id, "options": serialized}


@router.post("/registration/verify")
def registration_verify(payload: RegistrationFinish, user=Depends(get_session_user),
                        _recent=Depends(require_recent_authentication)):
    _require_full_session(user)
    rp_id, origins = _configuration()
    try:
        credential = payload.credential
        challenge = _consume_challenge_id(payload.challenge_id, user, "registration")
        verified = verify_registration_response(
            credential=credential, expected_challenge=challenge,
            expected_rp_id=rp_id, expected_origin=origins, require_user_verification=True)
    except HTTPException:
        raise
    except Exception:
        audit.record_standalone("auth.passkey_registration", actor=user, outcome="failure",
                                details={"reason": "verification_failed"})
        raise HTTPException(status_code=400, detail="Passkey registration could not be verified")
    name = payload.name.strip()
    if not NAME_PATTERN.fullmatch(name):
        raise HTTPException(status_code=422, detail="Passkey name is invalid")
    with db_connect() as db:
        _schema(db)
        if db.execute("SELECT COUNT(*) FROM webauthn_credentials WHERE user_id=? AND tenant_id=?",
                      (user["id"], user["tenant_id"])).fetchone()[0] >= MAX_CREDENTIALS:
            raise HTTPException(status_code=409, detail="Passkey limit reached")
        credential_id = base64.urlsafe_b64encode(verified.credential_id).rstrip(b"=").decode()
        public_key = base64.urlsafe_b64encode(verified.credential_public_key).rstrip(b"=").decode()
        record_id = str(uuid.uuid4())
        db.execute(
            """INSERT INTO webauthn_credentials(id,user_id,tenant_id,name,credential_id,public_key,sign_count,created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (record_id, user["id"], user["tenant_id"], name, credential_id, public_key,
             verified.sign_count, _now().isoformat()),
        )
        audit.record(db, "auth.passkey_registered", actor=user, target_type="passkey", target_id=record_id,
                     details={"name": name})
    return {"status": "registered", "id": record_id, "name": name}


def _consume_challenge_id(challenge_id: str, user: dict, purpose: str) -> bytes:
    with db_connect() as db:
        return _consume_challenge(db, challenge_id, user, purpose)


@router.delete("/{passkey_id}", status_code=204)
def delete_passkey(passkey_id: str, user=Depends(get_session_user),
                   _recent=Depends(require_recent_authentication)):
    _require_full_session(user)
    with db_connect() as db:
        _schema(db)
        row = db.execute("SELECT id,name FROM webauthn_credentials WHERE id=? AND user_id=? AND tenant_id=?",
                         (passkey_id, user["id"], user["tenant_id"])).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Passkey not found")
        db.execute("DELETE FROM webauthn_credentials WHERE id=?", (passkey_id,))
        audit.record(db, "auth.passkey_revoked", actor=user, target_type="passkey", target_id=passkey_id,
                     details={"name": row["name"]})


@router.post("/assertion/options")
def assertion_options(user=Depends(get_session_user)):
    _require_full_session(user)
    rp_id, _origins = _configuration()
    with db_connect() as db:
        _schema(db)
        rows = db.execute("SELECT credential_id FROM webauthn_credentials WHERE user_id=? AND tenant_id=?",
                          (user["id"], user["tenant_id"])).fetchall()
        if not rows:
            raise HTTPException(status_code=404, detail="No passkeys are enrolled")
        options = generate_authentication_options(
            rp_id=rp_id,
            allow_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(r["credential_id"])) for r in rows],
            user_verification=UserVerificationRequirement.REQUIRED)
        serialized = json.loads(options_to_json(options))
        challenge_id = _create_challenge(db, user, "assertion", serialized["challenge"])
        audit.record(db, "auth.passkey_assertion_started", actor=user, target_type="user", target_id=user["id"])
    return {"challenge_id": challenge_id, "options": serialized}


@router.post("/assertion/verify")
def assertion_verify(payload: AssertionFinish, user=Depends(get_session_user)):
    _require_full_session(user)
    rp_id, origins = _configuration()
    try:
        credential = payload.credential
        challenge = _consume_challenge_id(payload.challenge_id, user, "assertion")
        raw_id = credential.get("rawId") or credential.get("id")
        with db_connect() as db:
            _schema(db)
            row = db.execute(
                "SELECT * FROM webauthn_credentials WHERE credential_id=? AND user_id=? AND tenant_id=?",
                (raw_id, user["id"], user["tenant_id"]),
            ).fetchone()
        if row is None:
            raise ValueError("unknown credential")
        verified = verify_authentication_response(
            credential=credential, expected_challenge=challenge,
            expected_rp_id=rp_id, expected_origin=origins,
            credential_public_key=base64url_to_bytes(row["public_key"]),
            credential_current_sign_count=row["sign_count"], require_user_verification=True)
    except HTTPException:
        raise
    except Exception:
        audit.record_standalone("auth.passkey_assertion", actor=user, outcome="failure",
                                details={"reason": "verification_failed"})
        raise HTTPException(status_code=401, detail="Passkey verification failed")
    timestamp = _now().isoformat()
    with db_connect() as db:
        _schema(db)
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE webauthn_credentials SET sign_count=?,last_used_at=? WHERE id=? AND user_id=?",
                   (verified.new_sign_count, timestamp, row["id"], user["id"]))
        active = db.execute(
            "UPDATE auth_sessions SET stepped_up_at=? WHERE token_hash=? AND user_id=? AND revoked_at IS NULL AND expires_at>?",
            (timestamp, user["_session_hash"], user["id"], timestamp),
        ).rowcount
        if active != 1:
            db.rollback()
            raise HTTPException(status_code=401, detail="Session expired or invalid")
        audit.record(db, "auth.passkey_step_up", actor=user, target_type="session",
                     target_id=user["_session_hash"][:16], details={"passkey_id": row["id"]})
    return {"status": "verified", "stepped_up_at": timestamp}
