"""Public website backend (master prompt section 6): network status and public scam reports.

* `GET /api/v1/public/networks`: the supported networks and which product works on each. No provider
  names, health checks, record counts or usage figures.
* `POST /api/v1/public/scam-reports`: anyone can report a scam. Reports are stored as UNVERIFIED and
  are never used for risk, screening or monitoring until the Super Admin reviews them. Accepting a
  report can create an intelligence record, which itself starts as a normal reviewed record.
  Abuse controls: honeypot field, per-network address validation, and at most 5 reports per hour
  per client (the client IP is stored only as a salted hash).
"""
import hashlib
import os
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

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
    # S13.5: a name for the credit, only when the reporter asked for it. Shown to the Super Admin and nowhere else.
    if "credit_name" not in {r[1] for r in db.execute("PRAGMA table_info(public_scam_reports)")}:
        try:
            db.execute("ALTER TABLE public_scam_reports ADD COLUMN credit_name TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError as exc:      # another request added it at the same moment
            if "duplicate column" not in str(exc):
                raise
    db.execute("""CREATE TABLE IF NOT EXISTS public_report_corrections (
        id TEXT PRIMARY KEY, report_ref TEXT NOT NULL, wish TEXT NOT NULL, explanation TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '', client_hash TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new','accepted','rejected')), created_at TEXT NOT NULL, reviewed_by TEXT, reviewed_at TEXT, review_note TEXT NOT NULL DEFAULT '')""")


def _client_hash(request: Request) -> str:
    from app.request_context import client_ip
    ip = client_ip(request)
    salt = os.getenv("AMLPRO_AUDIT_SIGNING_KEY", "") or "amlpro-public"
    return hashlib.sha256((salt + "|" + ip).encode()).hexdigest()


# History on this network needs a source AMLPro does not have on every address, so tracing and monitoring can be incomplete.
LIMITED_HISTORY = {"bnb-smart-chain"}


def _products(network: str, family: str) -> dict:
    """Which AMLPro product works on a network: yes, limited or no."""
    history = "limited" if network in LIMITED_HISTORY else "yes"
    return {"explorer": history, "trace": history, "defi": "yes" if family == "EVM" else "no", "monitor": history, "risk": "yes", "cases": "yes"}


@public_router.get("/networks")
def public_networks():
    """Names and supported products. Provider names, health checks and settings are for signed-in users and the Super Admin."""
    items = []
    for n in ORDER:
        d = describe(n)
        items.append({"id": n, "name": d["name"], "symbol": d["symbol"], "family": d["family"], "products": _products(n, d["family"])})
    return {"items": items}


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
    credit_name: str = Field(default="", max_length=80)
    credit_consent: bool = False  # without it a name is refused, not stored
    consent: bool = False  # DPDP: the reporter agrees to the report being processed as described in the privacy policy


@public_router.post("/scam-reports", status_code=201)
def submit_report(payload: ScamReportIn, request: Request):
    if payload.website:
        # Bots fill hidden fields; answer like a success without storing anything.
        return {"status": "received", "reference": "RPT-" + uuid.uuid4().hex[:8].upper()}
    if payload.consent is not True:
        raise HTTPException(status_code=422, detail="Please agree to the processing of your report (see the privacy policy)")
    credit = " ".join("".join(ch if ch.isprintable() else " " for ch in payload.credit_name).split())
    if credit and payload.credit_consent is not True:
        raise HTTPException(status_code=422, detail="Tick the box for the credit name, or leave the name empty")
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
                      client_hash,created_at,credit_name) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (ref, payload.network, address, payload.tx_hash.strip(), payload.scam_type, payload.description,
                    payload.evidence_urls, payload.amount_lost, payload.contact.strip(), client, _now().isoformat(), credit))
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


@public_router.get("/scam-reports/totals")
def contribution_totals():
    """How many reports came in and what the review said. Numbers only: no network, date, address or name."""
    with connect() as db:
        ensure_schema(db)
        n = {r[0]: r[1] for r in db.execute("SELECT status, COUNT(*) FROM public_scam_reports GROUP BY status")}
        fixed = db.execute("SELECT COUNT(*), COUNT(CASE WHEN status='accepted' THEN 1 END) FROM public_report_corrections").fetchone()
    accepted, refused, waiting = n.get("accepted", 0), n.get("rejected", 0), n.get("unverified", 0)
    return {"received": accepted + refused + waiting, "checked": accepted + refused, "accepted": accepted, "refused": refused, "waiting": waiting, "corrections_received": fixed[0], "corrections_accepted": fixed[1],
            "note": "Accepted means that the report passed a check by a person. It does not prove that somebody did wrong."}


WISHES = {"mistake": "Something in my report is wrong", "withdraw": "Please withdraw my report", "more": "I have more information"}


class ReportCorrectionIn(BaseModel):
    model_config = {"extra": "forbid"}
    reference: str = Field(min_length=8, max_length=40)
    wish: str
    explanation: str = Field(min_length=10, max_length=5000)
    contact: str = Field(default="", max_length=254)
    website: str = Field(default="", max_length=200)  # honeypot
    consent: bool = False

    @field_validator("reference")
    @classmethod
    def shape(cls, value: str) -> str:
        value = value.strip().upper()
        if not re.fullmatch(r"RPT-(?:\d{8}-[0-9A-F]{6}|[0-9A-F]{8})", value):
            raise ValueError("The reference looks like RPT-20260131-AB12CD")
        return value


@public_router.post("/scam-reports/corrections", status_code=201)
def submit_report_correction(payload: ReportCorrectionIn, request: Request):
    """A wish about an earlier report. It changes nothing by itself, and the answer never says whether the reference exists."""
    answer = {"status": "received", "message": "Thank you. If this reference belongs to a report, a person reads your message together with it. Nothing changes automatically."}
    if payload.website:
        return answer
    if payload.consent is not True:
        raise HTTPException(status_code=422, detail="Please agree to the processing of your message (see the privacy policy)")
    if payload.wish not in WISHES:
        raise HTTPException(status_code=422, detail="Choose what should happen with the report")
    client = _client_hash(request)
    with connect() as db:
        ensure_schema(db)
        since = (_now() - timedelta(hours=1)).isoformat()
        if db.execute("SELECT COUNT(*) FROM public_report_corrections WHERE client_hash=? AND created_at>=?", (client, since)).fetchone()[0] >= HOURLY_LIMIT:
            raise HTTPException(status_code=429, detail="Too many messages from this connection. Please try again later.")
        ref = "RCO-" + _now().strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6].upper()
        db.execute("INSERT INTO public_report_corrections (id,report_ref,wish,explanation,contact,client_hash,created_at) VALUES (?,?,?,?,?,?,?)",
                   (ref, payload.reference, payload.wish, payload.explanation, payload.contact.strip(), client, _now().isoformat()))
        audit.record(db, "public.report_correction_received", actor={"email": "public"}, target_type="report_correction", target_id=ref, details={"wish": payload.wish})
    return answer


@admin_router.get("/corrections")
def list_report_corrections(status: str = "new", user=Depends(require_roles(SUPER_ADMIN))):
    if status not in ("new", "accepted", "rejected", "all"):
        raise HTTPException(status_code=422, detail="Unknown status")
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT * FROM public_report_corrections" + ("" if status == "all" else " WHERE status=?") + " ORDER BY created_at DESC LIMIT 300", () if status == "all" else (status,)).fetchall()
        items = []
        for r in rows:
            report = db.execute("SELECT id,network,address,scam_type,status,created_at,label_id FROM public_scam_reports WHERE id=?", (r["report_ref"],)).fetchone()
            items.append({k: r[k] for k in r.keys() if k != "client_hash"} | {"wish_text": WISHES[r["wish"]], "report": dict(report) if report else None})
    return {"items": items, "note": "Anybody who knows a reference can write here. Check that the message fits the report before you act on it."}


class CorrectionReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    decision: str = Field(pattern="^(accept|reject)$")
    note: str = Field(min_length=5, max_length=2000)
    refuse_report: bool = False


@admin_router.post("/corrections/{ref}/review")
def review_report_correction(ref: str, payload: CorrectionReviewIn, user=Depends(require_roles(SUPER_ADMIN))):
    """Accepting keeps the message as a justified one. The report is set to refused only when the Super Admin asks for it; a label is never changed here."""
    if payload.refuse_report and payload.decision != "accept":
        raise HTTPException(status_code=422, detail="A report can be set to refused only together with an accepted message")
    with connect() as db:
        ensure_schema(db)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM public_report_corrections WHERE id=?", (ref,)).fetchone()
        if row is None or row["status"] != "new":
            raise HTTPException(status_code=404, detail="No open message with this reference")
        report = db.execute("SELECT * FROM public_scam_reports WHERE id=?", (row["report_ref"],)).fetchone()
        if payload.refuse_report and report is None:
            raise HTTPException(status_code=409, detail="No report has this reference")
        db.execute("UPDATE public_report_corrections SET status=?, reviewed_by=?, reviewed_at=?, review_note=? WHERE id=?",
                   ("accepted" if payload.decision == "accept" else "rejected", user["email"], _now().isoformat(), payload.note.strip(), ref))
        if payload.refuse_report:
            db.execute("UPDATE public_scam_reports SET status='rejected', reviewed_by=?, reviewed_at=?, review_note=? WHERE id=?",
                       (user["email"], _now().isoformat(), f"{report['review_note']} [{ref}: {payload.note.strip()}]".strip()[:4000], report["id"]))
        audit.record(db, "public.report_correction_reviewed", actor=user, target_type="report_correction", target_id=ref,
                     details={"decision": payload.decision, "report": row["report_ref"], "report_was": report["status"] if report else None, "report_refused": payload.refuse_report})
    return {"id": ref, "status": "accepted" if payload.decision == "accept" else "rejected", "report_refused": payload.refuse_report,
            "next_step": "A label was made from this report. Correct or withdraw it in Address intelligence; this did not change it." if payload.decision == "accept" and report is not None and report["label_id"] else None}


CONNECTION_SCAN = 5000   # newest reports read for the connection view
CONNECTION_GROUPS = 100  # groups returned, largest first
CONNECTIONS_NOTE = ("Reports are connected only where they name the same wallet, the same transaction or cite the same website. "
                    "This connects reports, not people: a shared link does not show one scam or one operator, and a website that many "
                    "reports cite can be a social network or a news site. UNVERIFIED reports are claims nobody has checked; a group "
                    "rests on checked reports only when every report in it is accepted. Refused reports are left out. Reporter "
                    "descriptions, contact details, amounts and credit names are not shown here; open the report list for them.")
_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def cited_sites(evidence_urls: str) -> set[str]:
    """Website names in the evidence links of a report, without 'www.', a port or a sign-in part. Invalid links are skipped."""
    from urllib.parse import urlsplit
    sites = set()
    for url in _URL_RE.findall(evidence_urls or ""):
        try:
            host = (urlsplit(url.rstrip(".,;)")).hostname or "").lower().rstrip(".")
        except ValueError:
            continue
        host = host[4:] if host.startswith("www.") else host
        if "." in host and re.fullmatch(r"[a-z0-9.-]{3,253}", host):
            sites.add(host)
    return sites


def report_connections(rows) -> list[dict]:
    """Groups of two or more reports that share a wallet, a transaction or a cited website, joined where groups share a report.

    `rows` are public_scam_reports rows (accepted and unverified). Returns groups with the links that join them and, per report,
    only facts needed to review the link: no description, contact, amount, credit name or connection hash."""
    from app.intel.labels import norm
    parent = {r["id"]: r["id"] for r in rows}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    keys: dict[tuple, set] = {}
    for r in rows:
        keys.setdefault(("wallet", r["network"], norm(r["network"], r["address"])), set()).add(r["id"])
        if (r["tx_hash"] or "").strip():
            tx = r["tx_hash"].strip()
            keys.setdefault(("transaction", r["network"], tx.lower() if tx.lower().startswith("0x") else tx), set()).add(r["id"])
        for site in cited_sites(r["evidence_urls"]):
            keys.setdefault(("website", "", site), set()).add(r["id"])
    links = {k: ids for k, ids in keys.items() if len(ids) > 1}
    for ids in links.values():
        first, *rest = sorted(ids)
        for other in rest:
            a, b = find(first), find(other)
            if a != b:
                parent[b] = a
    by_id = {r["id"]: r for r in rows}
    groups: dict[str, dict] = {}
    for (kind, network, value), ids in links.items():
        g = groups.setdefault(find(next(iter(ids))), {"links": [], "ids": set()})
        g["links"].append({"kind": kind, "network": network or None, "value": value, "reports": sorted(ids)})
        g["ids"] |= ids
    out = []
    for g in groups.values():
        reports = sorted((by_id[i] for i in g["ids"]), key=lambda r: (r["created_at"], r["id"]))
        accepted = sum(r["status"] == "accepted" for r in reports)
        out.append({
            "reports": [{"id": r["id"], "status": r["status"], "scam_type": r["scam_type"], "network": r["network"], "address": r["address"],
                         "tx_hash": r["tx_hash"] or "", "created_at": r["created_at"], "label_id": r["label_id"]} for r in reports],
            "links": sorted(g["links"], key=lambda link: (-len(link["reports"]), link["kind"], link["value"])),
            "accepted": accepted, "unverified": len(reports) - accepted,
            "checked_only": accepted == len(reports),
            "first_reported": reports[0]["created_at"], "last_reported": reports[-1]["created_at"]})
    out.sort(key=lambda g: g["last_reported"], reverse=True)          # newest first within equal size
    out.sort(key=lambda g: (-g["accepted"], -len(g["reports"])))     # groups with more checked reports first
    return out


@admin_router.get("/connections")
def report_connection_groups(user=Depends(require_roles(SUPER_ADMIN))):
    """Scam directory view (S10.14): public reports connected by the same wallet, transaction or cited website. Read-only."""
    with connect() as db:
        ensure_schema(db)
        total = db.execute("SELECT COUNT(*) FROM public_scam_reports WHERE status IN ('accepted','unverified')").fetchone()[0]
        rows = db.execute("""SELECT id,network,address,tx_hash,scam_type,evidence_urls,status,created_at,label_id FROM public_scam_reports
                             WHERE status IN ('accepted','unverified') ORDER BY created_at DESC, id DESC LIMIT ?""", (CONNECTION_SCAN,)).fetchall()
    groups = report_connections(rows)
    return {"groups": groups[:CONNECTION_GROUPS], "groups_found": len(groups), "groups_shown": min(len(groups), CONNECTION_GROUPS),
            "reports_read": len(rows), "reports_total": total, "complete": len(rows) == total, "note": CONNECTIONS_NOTE}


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
