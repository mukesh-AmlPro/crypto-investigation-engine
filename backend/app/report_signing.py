"""Digitally signed case reports (roadmap S8.10).

The server creates and keeps its own key (encrypted with the platform encryption key) unless the host sets one.
When AMLPRO_REPORT_SIGNING_KEY holds an Ed25519 private key (urlsafe base64 of the 32-byte seed, set only in the
host's environment), every exported case report carries an Ed25519 signature over
"AMLPro report v1|<report_id>|<content_sha256>|<generated_at>". Without a key, reports stay "hash-verifiable":
no signature is invented. The public verification key and retired keys (AMLPRO_REPORT_VERIFY_KEYS_PREVIOUS, comma
separated public keys) are published at GET /api/v1/public/report-keys; anyone can check a report at /verify-report.
AMLPro also records each signed report (id, content hash, key id, time) so the verifier can say whether AMLPro has a
record of issuing it. Key governance: docs/REPORT_SIGNING.md.

    python -m app.report_signing generate    # prints a new private key (for the host environment) and its public key
"""
import base64
import hashlib
import os
import sys
from datetime import datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.db import connect

public_router = APIRouter(prefix="/api/v1/public", tags=["Public website"])
ALG = "Ed25519"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    text = text.strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _raw_public(key: Ed25519PublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def key_id(public_raw: bytes) -> str:
    return hashlib.sha256(public_raw).hexdigest()[:16]


def _ensure_key_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS report_signing_keys (
        key_id TEXT PRIMARY KEY, public_key TEXT NOT NULL, private_encrypted BLOB NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('current','retired','revoked')), created_at TEXT NOT NULL, changed_at TEXT)""")


def _managed_key(create: bool) -> Ed25519PrivateKey | None:
    """Server-managed key (used when AMLPRO_REPORT_SIGNING_KEY is not set): created on first use, stored only encrypted
    with the platform encryption key, never shown to anyone. AMLPRO_REPORT_SIGNING_AUTO=0 turns this off."""
    from app.crypto_utils import decrypt_bytes, encrypt_bytes
    if os.getenv("AMLPRO_REPORT_SIGNING_AUTO", "1").strip() == "0":
        return None
    with connect() as db:
        _ensure_key_table(db)
        row = db.execute("SELECT private_encrypted FROM report_signing_keys WHERE status='current'").fetchone()
        if row is not None:
            return Ed25519PrivateKey.from_private_bytes(decrypt_bytes(row[0]))
        if not create:
            return None
        k = Ed25519PrivateKey.generate()
        seed = k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
        pub = _raw_public(k.public_key())
        db.execute("INSERT INTO report_signing_keys VALUES (?,?,?,'current',?,NULL)",
                   (key_id(pub), _b64(pub), encrypt_bytes(seed), datetime.now(timezone.utc).isoformat()))
        from app import audit
        audit.record(db, "report_signing.key_created", actor={"email": "system:report_signing"}, target_type="signing_key",
                     target_id=key_id(pub), details={"public_key": _b64(pub)})
        return k


def private_key(create: bool = False) -> Ed25519PrivateKey | None:
    raw = os.getenv("AMLPRO_REPORT_SIGNING_KEY", "").strip()
    if not raw:
        return _managed_key(create)
    seed = _unb64(raw)
    if len(seed) != 32:
        raise ValueError("AMLPRO_REPORT_SIGNING_KEY must be urlsafe base64 of a 32-byte Ed25519 seed")
    return Ed25519PrivateKey.from_private_bytes(seed)


def published_keys() -> list[dict]:
    keys = []
    priv = private_key()
    if priv is not None:
        pub = _raw_public(priv.public_key())
        keys.append({"key_id": key_id(pub), "public_key": _b64(pub), "algorithm": ALG, "status": "current"})
    with connect() as db:
        _ensure_key_table(db)
        for r in db.execute("SELECT key_id, public_key FROM report_signing_keys WHERE status='retired' ORDER BY created_at DESC"):
            if r[0] not in {k["key_id"] for k in keys}:
                keys.append({"key_id": r[0], "public_key": r[1], "algorithm": ALG, "status": "retired"})
    for item in os.getenv("AMLPRO_REPORT_VERIFY_KEYS_PREVIOUS", "").split(","):
        if item.strip():
            pub = _unb64(item)
            if len(pub) == 32 and key_id(pub) not in {k["key_id"] for k in keys}:
                keys.append({"key_id": key_id(pub), "public_key": _b64(pub), "algorithm": ALG, "status": "retired"})
    return keys


def message(report_id: str, content_sha256: str, generated_at: str) -> bytes:
    return f"AMLPro report v1|{report_id}|{content_sha256}|{generated_at}".encode()


# Fields that describe a report rather than form its content: they are never part of the content SHA-256.
NOT_HASHED = ("report_id", "generated_at", "content_sha256", "signature", "sensitive_information_check")


def content_hash_input(document: dict) -> dict:
    """The exact object whose canonical SHA-256 is a report's (or evidence manifest's) content_sha256.

    Shared by report generation and the public authenticity checker (S8.19.14) so the two cannot drift. For case
    reports the "report_generated" timeline events are left out, so an unchanged case hashes the same on every export.
    """
    body = {k: v for k, v in document.items() if k not in NOT_HASHED}
    if document.get("type") != "evidence_manifest" and isinstance(body.get("timeline"), list):
        body["timeline"] = [e for e in body["timeline"] if not (isinstance(e, dict) and e.get("event_type") == "report_generated")]
    return body


def recompute_content_hash(document: dict) -> str:
    from app.intel.reports import canonical_hash
    return canonical_hash(content_hash_input(document))


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS report_signatures (
        report_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, content_sha256 TEXT NOT NULL, key_id TEXT NOT NULL,
        generated_at TEXT NOT NULL, signed_at TEXT NOT NULL)""")


def sign_report(db, report: dict, case_id: str) -> dict:
    """Adds report['signature'] when a key is configured; otherwise marks the report hash-verifiable only."""
    priv = private_key(create=True)
    if priv is None:
        report["signature"] = {"status": "unsigned", "note": "Hash-verifiable report: compare its content SHA-256. "
                                                              "No signing key is configured on this server."}
        return report
    pub = _raw_public(priv.public_key())
    generated_at = str(report.get("generated_at") or datetime.now(timezone.utc).isoformat())
    sig = priv.sign(message(report["report_id"], report["content_sha256"], generated_at))
    report["signature"] = {"status": "signed", "algorithm": ALG, "key_id": key_id(pub), "report_id": report["report_id"],
                           "content_sha256": report["content_sha256"], "generated_at": generated_at, "signature": _b64(sig),
                           "verify_at": "/verify-report"}
    ensure_schema(db)
    db.execute("INSERT OR REPLACE INTO report_signatures VALUES (?,?,?,?,?,?)",
               (report["report_id"], case_id, report["content_sha256"], key_id(pub), generated_at, datetime.now(timezone.utc).isoformat()))
    return report


class VerifyIn(BaseModel):
    model_config = {"extra": "ignore"}
    report_id: str = Field(min_length=1, max_length=100)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    generated_at: str = Field(min_length=10, max_length=60)
    key_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    signature: str = Field(min_length=40, max_length=200)


def verify(payload: VerifyIn) -> dict:
    key = next((k for k in published_keys() if k["key_id"] == payload.key_id), None)
    if key is None:
        return {"valid": False, "reason": "The key id is not one of AMLPro's published report keys."}
    try:
        Ed25519PublicKey.from_public_bytes(_unb64(key["public_key"])).verify(
            _unb64(payload.signature), message(payload.report_id, payload.content_sha256, payload.generated_at))
    except (InvalidSignature, ValueError):
        return {"valid": False, "reason": "The signature does not match these report details. The report or its "
                                          "signature block was changed, or it was not signed by AMLPro."}
    with connect() as db:
        ensure_schema(db)
        issued = db.execute("SELECT 1 FROM report_signatures WHERE report_id=? AND content_sha256=?",
                            (payload.report_id, payload.content_sha256)).fetchone() is not None
    return {"valid": True, "key_status": key["status"], "issued_record": issued,
            "note": "The signature is genuine for this report id, content hash and time. It proves who issued the report "
                    "and that it was not changed, not that its findings are correct."}


admin_router = APIRouter(prefix="/api/v1/admin/report-signing", tags=["Control centre"])


class RotateIn(BaseModel):
    model_config = {"extra": "forbid"}
    reason: str = Field(min_length=5, max_length=500)
    compromised: bool = False


def _admin():
    from app.auth import require_roles
    from app.roles import SUPER_ADMIN
    return require_roles(SUPER_ADMIN)


@admin_router.post("/rotate")
def rotate(payload: RotateIn, user=Depends(_admin())):
    """Replace the server-managed key. The old key becomes 'retired' (old reports still verify) or, if compromised,
    'revoked' (reports signed with it stop verifying)."""
    if os.getenv("AMLPRO_REPORT_SIGNING_KEY", "").strip():
        raise HTTPException(status_code=409, detail="The signing key is set in the host environment; rotate it there (docs/REPORT_SIGNING.md)")
    from app import audit
    with connect() as db:
        _ensure_key_table(db)
        old = db.execute("SELECT key_id FROM report_signing_keys WHERE status='current'").fetchone()
        if old:
            db.execute("UPDATE report_signing_keys SET status=?, changed_at=? WHERE key_id=?",
                       ("revoked" if payload.compromised else "retired", datetime.now(timezone.utc).isoformat(), old[0]))
        audit.record(db, "report_signing.key_rotated", actor=user, target_type="signing_key", target_id=old[0] if old else "",
                     details={"reason": payload.reason, "compromised": payload.compromised})
    new = private_key(create=True)
    return {"previous_key_id": old[0] if old else None, "current_key_id": key_id(_raw_public(new.public_key())),
            "previous_status": ("revoked" if payload.compromised else "retired") if old else None}


@public_router.get("/report-keys")
def report_keys():
    return {"algorithm": ALG, "keys": published_keys(),
            "message_format": "AMLPro report v1|<report_id>|<content_sha256>|<generated_at>",
            "note": "No current key means reports from this server are hash-verifiable only."}


@public_router.post("/report-verify")
def report_verify(payload: VerifyIn):
    return verify(payload)


MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
_HEX64 = frozenset("0123456789abcdef")


def verify_document(document) -> dict:
    """S8.19.14: check a whole exported report, not just its signature block.

    The content SHA-256 is recomputed from the report body, so a report whose findings, wallets or timeline were edited
    after export is caught even if its original hash and signature block were kept. Verdicts:
    authentic (content matches and AMLPro's signature is valid), altered (content no longer matches its hash, or the
    signature block belongs to other content), signature_invalid, unsigned_consistent (no signature; the hash only
    shows internal consistency, which anyone can recompute, so it does not prove AMLPro issued it).
    """
    if not isinstance(document, dict):
        raise HTTPException(status_code=422, detail="Expected the report's JSON export (an object)")
    stated = document.get("content_sha256")
    if not isinstance(document.get("report_id"), str) or not isinstance(stated, str) or len(stated) != 64 or not set(stated) <= _HEX64:
        raise HTTPException(status_code=422, detail="This is not an AMLPro report export: report_id or content_sha256 is missing")
    recomputed = recompute_content_hash(document)
    result = {"report_id": document["report_id"][:100], "document_type": "evidence_manifest" if document.get("type") == "evidence_manifest" else "screening_report" if str(document.get("report_version") or "").startswith("kyt-report-") else "case_report",
              "stated_content_sha256": stated, "recomputed_content_sha256": recomputed, "content_matches": recomputed == stated,
              "signature": None}
    sig = document.get("signature")
    signed = isinstance(sig, dict) and sig.get("status") == "signed"
    if not result["content_matches"]:
        result.update(verdict="altered", note="The report content does not match its content SHA-256: it was changed after "
                                              "AMLPro produced it. Ask the sender for the original export.")
        return result
    if not signed:
        result.update(verdict="unsigned_consistent", note="This report is not signed. Its content matches its own SHA-256, "
                      "which only shows internal consistency: anyone can recompute it. Compare the hash with the one the sender "
                      "gave you through a separate channel.")
        return result
    if sig.get("report_id") != document["report_id"] or sig.get("content_sha256") != recomputed:
        result.update(verdict="altered", note="The signature block belongs to different report content.")
        return result
    try:
        payload = VerifyIn(**{k: sig.get(k) for k in ("report_id", "content_sha256", "generated_at", "key_id", "signature")})
    except Exception:
        result.update(verdict="signature_invalid", note="The signature block is malformed.")
        return result
    check = verify(payload)
    result["signature"] = check
    result.update(verdict="authentic" if check["valid"] else "signature_invalid",
                  note=check.get("note") if check["valid"] else check.get("reason"))
    return result


@public_router.post("/report-verify-document")
async def report_verify_document(request: Request):
    """Public, stateless: post the whole JSON export (at most 5 MB). Nothing in it is stored."""
    import json
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail="Report file is larger than 5 MB")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail="Report file is larger than 5 MB")
    try:
        document = json.loads(bytes(body))
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=422, detail="This file is not valid JSON")
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(verify_document, document)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "generate":
    k = Ed25519PrivateKey.generate()
    seed = k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    print("AMLPRO_REPORT_SIGNING_KEY=" + _b64(seed))
    print("public key: " + _b64(_raw_public(k.public_key())) + "  key id: " + key_id(_raw_public(k.public_key())))
