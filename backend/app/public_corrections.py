"""Public 'Report incorrect attribution' form feeding the correction centre (roadmap S12.11).

Anyone (for example a wallet owner wrongly shown as a scammer) can say an AMLPro attribution is wrong. The report
never changes a label: it waits in a Super Admin review queue and, when accepted, is linked to the existing labels
for that address so they can be corrected through the normal versioned correction workflow.

Abuse controls match the public scam report: hidden honeypot field, per-network address validation, explicit
consent, at most 5 reports per hour per client (the client address is kept only as a salted hash), and the
contact detail is optional and used only to reply.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app import audit
from app.auth import require_roles
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.public_site import HOURLY_LIMIT, _client_hash
from app.roles import SUPER_ADMIN

public_router = APIRouter(prefix="/api/v1/public", tags=["Public website"])
admin_router = APIRouter(prefix="/api/v1/admin/attribution-corrections", tags=["Public scam reports (Super Admin)"])
REASONS = ["this is my own wallet", "the address belongs to someone else", "the category is wrong",
           "the information is outdated", "other"]


def _now():
    return datetime.now(timezone.utc)


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS public_attribution_corrections (
        id TEXT PRIMARY KEY, network TEXT NOT NULL, address TEXT NOT NULL, shown_label TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL, explanation TEXT NOT NULL, evidence_urls TEXT NOT NULL DEFAULT '',
        contact TEXT NOT NULL DEFAULT '', client_hash TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new','accepted','rejected')),
        linked_label_ids TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL, reviewed_by TEXT, reviewed_at TEXT,
        review_note TEXT NOT NULL DEFAULT '')""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_attr_corr_client ON public_attribution_corrections(client_hash, created_at)")


class CorrectionIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(min_length=10, max_length=130)
    shown_label: str = Field(default="", max_length=300)
    reason: str
    explanation: str = Field(min_length=20, max_length=5000)
    evidence_urls: str = Field(default="", max_length=2000)
    contact: str = Field(default="", max_length=254)
    website: str = Field(default="", max_length=200)   # honeypot
    consent: bool = False


@public_router.post("/attribution-corrections", status_code=201)
def submit_correction(payload: CorrectionIn, request: Request):
    if payload.website:
        return {"status": "received", "reference": "COR-" + uuid.uuid4().hex[:8].upper()}
    if payload.consent is not True:
        raise HTTPException(status_code=422, detail="Please agree to the processing of your report (see the privacy policy)")
    if payload.network not in ORDER:
        raise HTTPException(status_code=422, detail="Choose a supported network")
    if payload.reason not in REASONS:
        raise HTTPException(status_code=422, detail=f"Reason must be one of: {', '.join(REASONS)}")
    try:
        address = validate(payload.network, payload.address.strip())
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=f"The address is not a valid {payload.network} address: {exc}")
    client = _client_hash(request)
    with connect() as db:
        ensure_schema(db)
        since = (_now() - timedelta(hours=1)).isoformat()
        if db.execute("SELECT COUNT(*) FROM public_attribution_corrections WHERE client_hash=? AND created_at>=?",
                      (client, since)).fetchone()[0] >= HOURLY_LIMIT:
            raise HTTPException(status_code=429, detail="Too many reports from this connection. Please try again later.")
        ref = "COR-" + _now().strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6].upper()
        db.execute("""INSERT INTO public_attribution_corrections (id,network,address,shown_label,reason,explanation,evidence_urls,
                      contact,client_hash,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                   (ref, payload.network, address, payload.shown_label.strip(), payload.reason, payload.explanation,
                    payload.evidence_urls, payload.contact.strip(), client, _now().isoformat()))
        audit.record(db, "public.attribution_correction_received", actor={"email": "public"},
                     target_type="attribution_correction", target_id=ref, details={"network": payload.network})
    return {"status": "received", "reference": ref,
            "message": "Thank you. Your report will be reviewed by a person. Nothing changes automatically; if the "
                       "attribution is wrong it is corrected through AMLPro's versioned correction process."}


def _public(r) -> dict:
    out = {k: r[k] for k in r.keys() if k != "client_hash"}
    out["linked_label_ids"] = json.loads(out.get("linked_label_ids") or "[]")
    return out


@admin_router.get("")
def list_corrections(status: str = "new", user=Depends(require_roles(SUPER_ADMIN))):
    if status not in ("new", "accepted", "rejected", "all"):
        raise HTTPException(status_code=422, detail="Unknown status")
    from app.intel.labels import norm
    with connect() as db:
        ensure_schema(db)
        sql = "SELECT * FROM public_attribution_corrections" + ("" if status == "all" else " WHERE status=?")
        rows = db.execute(sql + " ORDER BY created_at DESC LIMIT 300", () if status == "all" else (status,)).fetchall()
        items = []
        for r in rows:
            labels = db.execute("SELECT id, label, category, classification, source FROM address_labels "
                                "WHERE network=? AND address=? AND active=1", (r["network"], norm(r["network"], r["address"]))).fetchall() \
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='address_labels'").fetchone() else []
            items.append(_public(r) | {"current_labels": [dict(x) for x in labels]})
    return {"items": items}


class ReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    decision: str = Field(pattern="^(accept|reject)$")
    note: str = Field(default="", max_length=2000)


@admin_router.post("/{ref}/review")
def review_correction(ref: str, payload: ReviewIn, user=Depends(require_roles(SUPER_ADMIN))):
    from app.intel.labels import norm
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM public_attribution_corrections WHERE id=?", (ref,)).fetchone()
        if row is None or row["status"] != "new":
            raise HTTPException(status_code=404, detail="No unreviewed correction report with this reference")
        linked = []
        if payload.decision == "accept" and db.execute("SELECT 1 FROM sqlite_master WHERE name='address_labels'").fetchone():
            linked = [x[0] for x in db.execute("SELECT id FROM address_labels WHERE network=? AND address=? AND active=1",
                                               (row["network"], norm(row["network"], row["address"])))]
        db.execute("""UPDATE public_attribution_corrections SET status=?, reviewed_by=?, reviewed_at=?, review_note=?,
                      linked_label_ids=? WHERE id=?""",
                   ("accepted" if payload.decision == "accept" else "rejected", user["email"], _now().isoformat(),
                    payload.note, json.dumps(linked), ref))
        audit.record(db, "public.attribution_correction_reviewed", actor=user, target_type="attribution_correction",
                     target_id=ref, details={"decision": payload.decision, "linked_labels": linked})
        out = _public(db.execute("SELECT * FROM public_attribution_corrections WHERE id=?", (ref,)).fetchone())
    return out | {"next_step": "Correct or withdraw the linked labels in Address intelligence; the report itself changed nothing."
                  if payload.decision == "accept" else None}
