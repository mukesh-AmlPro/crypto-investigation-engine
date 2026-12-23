"""Public website backend (master prompt section 6): network status and public scam reports.

* `GET /api/v1/public/networks`: the 23 roadmap networks with their implementation status and the
  result of the last real source check. Nothing else (no usage figures).
* `POST /api/v1/public/scam-reports`: anyone can report a scam. Reports are stored as UNVERIFIED and
  are never used for risk, screening or monitoring until the Super Admin reviews them. Accepting a
  report can create an intelligence record, which itself starts as a normal reviewed record.
  Abuse controls: honeypot field, per-network address validation, and at most 5 reports per hour
  per client (the client IP is stored only as a salted hash).
"""
import hashlib
import os
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app import audit
from app.auth import require_roles
from app.chains.registry import ORDER, describe
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.roles import SUPER_ADMIN

public_router = APIRouter(prefix="/api/v1/public", tags=["Public website"])
admin_router = APIRouter(prefix="/api/v1/admin/scam-reports", tags=["Public scam reports (Super Admin)"])
HOURLY_LIMIT = 5


def _now():
    return datetime.now(timezone.utc)


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS public_scam_reports (
        id TEXT PRIMARY KEY, network TEXT NOT NULL, address TEXT NOT NULL, tx_hash TEXT NOT NULL DEFAULT '',
        scam_type TEXT NOT NULL, description TEXT NOT NULL, evidence_urls TEXT NOT NULL DEFAULT '',
        amount_lost TEXT NOT NULL DEFAULT '', contact TEXT NOT NULL DEFAULT '', client_hash TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'unverified' CHECK(status IN ('unverified','accepted','rejected')),
        created_at TEXT NOT NULL, reviewed_by TEXT, reviewed_at TEXT, review_note TEXT NOT NULL DEFAULT '', label_id TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_scam_reports_client ON public_scam_reports(client_hash, created_at)")


def _client_hash(request: Request) -> str:
    from app.request_context import client_ip
    ip = client_ip(request)
    salt = os.getenv("AMLPRO_AUDIT_SIGNING_KEY", "") or "amlpro-public"
    return hashlib.sha256((salt + "|" + ip).encode()).hexdigest()


PUBLIC_CHECKS = ("balance", "history")


def _check_word(value) -> str:
    """The outcome of one capability in the latest check, without any provider detail."""
    text = str(value).lower()
    for start, word in (("ok", "passed"), ("partial", "partial"), ("needs key", "needs a key"), ("not supported", "not supported"),
                        ("rate", "source busy")):
        if text.startswith(start):
            return word
    return "not passed"


@public_router.get("/networks")
def public_networks():
    from app.chains import health
    checks = health.load()
    items = []
    for n in ORDER:
        d = describe(n)
        h = checks.get(n) or {}
        items.append({"id": n, "name": d["name"], "symbol": d["symbol"], "family": d["family"],
                      "implementation": d["implementation_status"], "capabilities": d["capabilities"],
                      "live_status": h.get("status", "NOT CHECKED"), "checked_at": h.get("checked_at"),
                      "checks": {k: _check_word(v) for k, v in (h.get("checks") or {}).items() if k in PUBLIC_CHECKS},
                      "limitations": d.get("limitations") or (f"Needs an API key for {d['requires_key']['capability']}"
                                                                if d.get("requires_key") else None)})
    from app.chains.registry import DISABLED
    return {"items": items, "disabled": [{"id": n, "name": describe(n)["name"], "live_status": "DISABLED"} for n in sorted(DISABLED)],
            "statement": "Source status comes from the latest automatic check of each network's public data source. Operational: the source "
                         "answered every check that was run. Limited: some checks did not pass, need a free key or are limited by design. "
                         "Degraded: a check failed or the source was busy; other checks may have passed. "
                         "Maintenance: the source did not answer and will be checked again. A working source does not mean that every AMLPro "
                         "feature is available on that network."}


TERMS_VERSION = "2026-12-11"  # bump when the privacy policy or terms change materially

ATTRIBUTION = "attribution reference"
SCAM_TYPES = [ATTRIBUTION, "investment / pig-butchering", "phishing / wallet drainer", "fake exchange or app", "impersonation",
              "romance", "ransomware / extortion", "address poisoning", "rug pull", "other"]


class ScamReportIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(min_length=10, max_length=130)
    tx_hash: str = Field(default="", max_length=160)
    scam_type: str
    description: str = Field(min_length=20, max_length=5000)
    evidence_urls: str = Field(default="", max_length=2000)
    amount_lost: str = Field(default="", max_length=100)
    contact: str = Field(default="", max_length=254)
    website: str = Field(default="", max_length=200)  # honeypot: must stay empty
    consent: bool = False  # DPDP: the reporter agrees to the report being processed as described in the privacy policy


@public_router.post("/scam-reports", status_code=201)
def submit_report(payload: ScamReportIn, request: Request):
    if payload.website:
        # Bots fill hidden fields; answer like a success without storing anything.
        return {"status": "received", "reference": "RPT-" + uuid.uuid4().hex[:8].upper()}
    if payload.consent is not True:
        raise HTTPException(status_code=422, detail="Please agree to the processing of your report (see the privacy policy)")
    if payload.network not in ORDER:
        raise HTTPException(status_code=422, detail="Choose a supported network")
    if payload.scam_type == ATTRIBUTION:
        from pydantic import HttpUrl, TypeAdapter, ValidationError
        url = payload.evidence_urls.strip()
        if any(char.isspace() for char in url):
            raise HTTPException(status_code=422, detail="Provide one HTTPS attribution source")
        try:
            source = TypeAdapter(HttpUrl).validate_python(url)
        except ValidationError:
            raise HTTPException(status_code=422, detail="Provide one HTTPS attribution source") from None
        if source.scheme != "https" or source.username or source.password or len(payload.description.strip()) < 20:
            raise HTTPException(status_code=422, detail="Explain the attribution and provide a credential-free HTTPS source")
    if payload.scam_type not in SCAM_TYPES:
        raise HTTPException(status_code=422, detail=f"Scam type must be one of: {', '.join(SCAM_TYPES)}")
    try:
        address = validate(payload.network, payload.address.strip())
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=f"The address is not a valid {payload.network} address: {exc}")
    client = _client_hash(request)
    with connect() as db:
        ensure_schema(db)
        since = (_now() - timedelta(hours=1)).isoformat()
        if db.execute("SELECT COUNT(*) FROM public_scam_reports WHERE client_hash=? AND created_at>=?", (client, since)).fetchone()[0] >= HOURLY_LIMIT:
            raise HTTPException(status_code=429, detail="Too many reports from this connection. Please try again later.")
        ref = "RPT-" + _now().strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6].upper()
        db.execute("""INSERT INTO public_scam_reports (id,network,address,tx_hash,scam_type,description,evidence_urls,amount_lost,contact,
                      client_hash,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                   (ref, payload.network, address, payload.tx_hash.strip(), payload.scam_type, payload.description,
                    payload.evidence_urls, payload.amount_lost, payload.contact.strip(), client, _now().isoformat()))
        audit.record(db, "public.scam_report_received", actor={"email": "public"}, target_type="scam_report", target_id=ref,
                     details={"network": payload.network})
    return {"status": "received", "reference": ref,
            "message": "Thank you. Your report is stored as UNVERIFIED and will be reviewed. It is not published and is "
                       "not treated as a confirmed fact. AMLPro cannot recover funds; please also report to your local police "
                       "or cybercrime authority."}


@public_router.get("/scam-reports/stats")
def contribution_stats():
    """Aggregate review outcomes only. Acceptance does not establish wrongdoing."""
    with connect() as db:
        ensure_schema(db)
        row = db.execute("""SELECT COUNT(*), COUNT(CASE WHEN scam_type=? THEN 1 END)
                            FROM public_scam_reports WHERE status='accepted'""", (ATTRIBUTION,)).fetchone()
    return {"accepted_scam_reports": row[0] - row[1], "accepted_attribution_references": row[1]}


@admin_router.get("")
def list_reports(status: str = "unverified", user=Depends(require_roles(SUPER_ADMIN))):
    if status not in ("unverified", "accepted", "rejected", "all"):
        raise HTTPException(status_code=422, detail="Unknown status")
    with connect() as db:
        ensure_schema(db)
        sql = "SELECT * FROM public_scam_reports" + ("" if status == "all" else " WHERE status=?") + " ORDER BY created_at DESC LIMIT 300"
        rows = db.execute(sql, () if status == "all" else (status,)).fetchall()
    return {"items": [{k: r[k] for k in r.keys() if k != "client_hash"} for r in rows]}


class ReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    decision: str = Field(pattern="^(accept|reject)$")
    note: str = Field(default="", max_length=2000)
    create_record: bool = False
    classification: str = Field(default="UNVERIFIED")


@admin_router.post("/{report_id}/review")
def review_report(report_id: str, payload: ReviewIn, user=Depends(require_roles(SUPER_ADMIN))):
    from app.intel.labels import CLASSIFICATIONS, add_label
    if payload.classification not in CLASSIFICATIONS:
        raise HTTPException(status_code=422, detail="Unknown classification")
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM public_scam_reports WHERE id=?", (report_id,)).fetchone()
        if row is None or row["status"] != "unverified":
            raise HTTPException(status_code=404, detail="No unreviewed report with this reference")
        if row["scam_type"] == ATTRIBUTION and payload.decision == "accept":
            if payload.create_record or not payload.note.strip():
                raise HTTPException(status_code=422, detail="Document source verification. References cannot create scam labels.")
        label_id = None
        if payload.decision == "accept" and payload.create_record:
            label = add_label(db, network=row["network"], address=row["address"], label=f"Reported scam: {row['scam_type']}",
                              category="scam", classification=payload.classification, source=f"Public scam report {report_id}",
                              evidence_reference=f"Public report {report_id}" + (f"; tx {row['tx_hash']}" if row["tx_hash"] else ""),
                              confidence="low", created_by=user["email"], tenant_id=None, origin="public_report",
                              analyst_notes=payload.note)
            label_id = label["id"]
        db.execute("UPDATE public_scam_reports SET status=?, reviewed_by=?, reviewed_at=?, review_note=?, label_id=? WHERE id=?",
                   ("accepted" if payload.decision == "accept" else "rejected", user["email"], _now().isoformat(), payload.note,
                    label_id, report_id))
        audit.record(db, "public.scam_report_reviewed", actor=user, target_type="scam_report", target_id=report_id,
                     details={"decision": payload.decision, "label_id": label_id, "classification": payload.classification if label_id else None})
        r = db.execute("SELECT * FROM public_scam_reports WHERE id=?", (report_id,)).fetchone()
    return {k: r[k] for k in r.keys() if k != "client_hash"}


_EMAIL_RE = __import__("re").compile(r"^[^\s@<>\"']+@[^\s@<>\"']+\.[^\s@<>\"']+$")


@public_router.get("/site-info")
def site_info():
    """Operator details shown on the public legal and contact pages. They come from deployment settings
    (AMLPRO_CONTACT_EMAIL, AMLPRO_OPERATOR_NAME, AMLPRO_LEGAL_APPROVED), never from code, so the operator
    publishes their own details and approves the legal text."""
    email = os.getenv("AMLPRO_CONTACT_EMAIL", "").strip()
    name = os.getenv("AMLPRO_OPERATOR_NAME", "").strip()[:120]
    address = os.getenv("AMLPRO_OPERATOR_ADDRESS", "").strip()[:300]
    officer = os.getenv("AMLPRO_GRIEVANCE_OFFICER", "").strip()[:120]
    g_email = os.getenv("AMLPRO_GRIEVANCE_EMAIL", "").strip()
    return {"contact_email": email if _EMAIL_RE.match(email) else None,
            "operator_name": name or None,
            "operator_address": address or None,
            "grievance_officer": officer or None,
            "grievance_email": g_email if _EMAIL_RE.match(g_email) else (email if _EMAIL_RE.match(email) else None),
            "terms_version": TERMS_VERSION,
            "legal_approved": os.getenv("AMLPRO_LEGAL_APPROVED", "").strip().lower() == "true"}
