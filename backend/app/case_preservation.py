"""Exchange preservation packets (roadmap S8.19.07).

When traced funds reach an exchange, custodian or stablecoin issuer, the case team usually asks that service to
preserve its records before they are lost, pending a formal request from the competent authority. This module drafts
that request from the case's own exhibit register: the deposit addresses and transactions are cited by their exhibit
numbers (EX-001, ...), supporting documents by number, file name and the SHA-256 the vault recorded, and the client's
losses by the loss schedule's per-asset totals (confirmed and estimated kept apart, unknown amounts counted).

AMLPro only drafts. It does not send the packet, contact the service, freeze anything or file anything; the case team
reviews the draft and sends it themselves through the service's law-enforcement or compliance channel. Which platform
an address belongs to is the investigator's assessment, not something this module establishes. Each draft is stored
with its own version number and the SHA-256 of its text, so the version sent can be identified later; drafts are never
edited, a correction is a new version.
"""
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

RECIPIENT_KINDS = {"exchange": "Exchange", "custodian": "Custodial wallet provider",
                   "stablecoin_issuer": "Stablecoin issuer", "other": "Other service"}
RECORDS = {
    "account_identity": "Account holder identity and verification (KYC) records for any account linked to the items below",
    "access_logs": "Login, IP address and device records for those accounts",
    "transaction_history": "Full deposit, withdrawal and internal transfer history of those accounts",
    "linked_accounts": "Other accounts linked to those accounts by identity, device, payment method or address",
    "fiat_rails": "Bank accounts, cards and other payment methods used to fund or withdraw from those accounts",
}
MAX_SUBJECTS = 50
MAX_PACKETS = 200
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
NOTE = ("Draft only. AMLPro does not send this request, contact the service, freeze funds or file anything. "
        "That an address belongs to the named service is the case team's assessment. Preservation is voluntary unless "
        "it is backed by legal process from the competent authority.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_preservation_packets (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, version INTEGER NOT NULL, recipient TEXT NOT NULL,
        recipient_kind TEXT NOT NULL, exhibit_ids TEXT NOT NULL, records TEXT NOT NULL, body_text TEXT NOT NULL,
        sha256 TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(case_id, version))""")


class PacketIn(BaseModel):
    model_config = {"extra": "forbid"}
    recipient: str = Field(min_length=2, max_length=120)
    recipient_kind: str = Field(pattern="^(exchange|custodian|stablecoin_issuer|other)$")
    exhibit_ids: list[str] = Field(min_length=1, max_length=MAX_SUBJECTS + 20)
    records: list[str] = Field(default_factory=lambda: list(RECORDS), min_length=1, max_length=len(RECORDS))
    requester_reference: str = Field(default="", max_length=200)


def _clean(text: str) -> str:
    return " ".join(CONTROL_RE.sub(" ", text).split())


def choose_exhibits(register: dict, wanted: list[str], *,
                    missing_subject: str = "Cite at least one wallet or transaction exhibit for the service to preserve"
                    ) -> tuple[list[dict], list[dict]]:
    """Split the chosen exhibits into subjects (wallets, transactions) and supporting files; reject unusable ones."""
    by_id = {x["id"]: x for x in register["items"]}
    subjects, files, seen = [], [], set()
    for xid in wanted:
        if xid in seen:
            raise HTTPException(status_code=422, detail="The same exhibit is chosen twice")
        seen.add(xid)
        x = by_id.get(xid)
        if x is None:
            raise HTTPException(status_code=404, detail="Exhibit not found in this case")
        if x.get("withdrawn_at"):
            raise HTTPException(status_code=409, detail=f"{x['label']} is withdrawn and cannot be cited")
        if not x["available"]:
            raise HTTPException(status_code=409, detail=f"{x['label']} is no longer available in the case; resolve it first")
        if x["integrity"] not in ("intact", "not_applicable", "not_verified_since_upload"):
            raise HTTPException(status_code=409, detail=f"{x['label']} failed its last integrity check; resolve it first")
        (files if x["kind"] == "file" else subjects).append(x)
    if not subjects:
        raise HTTPException(status_code=422, detail=missing_subject)
    if len(subjects) > MAX_SUBJECTS:
        raise HTTPException(status_code=422, detail=f"A packet cites at most {MAX_SUBJECTS} wallets or transactions")
    key = lambda x: x["number"]
    return sorted(subjects, key=key), sorted(files, key=key)


def compose(*, case: dict, version: int, recipient: str, recipient_kind: str, subjects: list[dict], files: list[dict],
            records: list[str], reconciliation: dict | None, requester_reference: str, prepared_by: str,
            prepared_on: str) -> str:
    """The packet text. Pure function: the same inputs always give the same text (and so the same SHA-256)."""
    lines = [
        "DRAFT PRESERVATION REQUEST - NOT SENT BY AMLPRO",
        "",
        f"To: {recipient} ({RECIPIENT_KINDS[recipient_kind]}), law-enforcement or compliance team",
        f"Case: {case['title']} (AMLPro case {case['id']}), packet version {version}",
        f"Prepared by: {prepared_by} on {prepared_on}",
    ]
    if requester_reference:
        lines.append(f"Requester reference: {requester_reference}")
    lines += [
        "",
        "Request",
        "We are investigating the loss of cryptoassets described below. We believe the addresses and transactions "
        "listed may relate to accounts on your platform. We ask you to preserve the following records, and not to "
        "delete them, while the competent authority prepares a formal request:",
    ]
    lines += [f"  - {RECORDS[r]}" for r in records]
    lines += ["", "Addresses and transactions (cited by exhibit number)"]
    for x in subjects:
        lines.append(f"  {x['label']}  {x['kind']}  {x['network']}  {x['reference']}")
        lines.append(f"         {x['title']}" + (f" - {x['relevance']}" if x.get("relevance") else ""))
    if files:
        lines += ["", "Supporting documents (available on request; SHA-256 as recorded when uploaded)"]
        for x in files:
            lines.append(f"  {x['label']}  {x['file_name']}  sha256 {x['file_sha256']}")
            lines.append(f"         {x['title']}")
    lines += ["", "Reported losses (case loss schedule; confirmed, estimated and unknown are never added together)"]
    rows = (reconciliation or {}).get("by_asset") or []
    if not rows:
        lines.append("  No loss schedule entries are recorded for this case yet.")
    for g in rows:
        where = f" on {g['network']}" if g["network"] else ""
        unknown = f", plus {g['unknown_count']} loss(es) of unknown amount" if g["unknown_count"] else ""
        lines.append(f"  {g['asset']}{where}: confirmed {g['confirmed']}, estimated {g['estimated']}{unknown}")
    lines += [
        "",
        "Limitations",
        "  - That these addresses belong to your platform is our assessment from blockchain analysis, not a confirmed fact.",
        "  - Confirmed losses were checked by the case team against the cited transactions; estimated and unknown losses are not proven.",
        "  - This is a voluntary preservation request, not a court order or a request to freeze funds.",
        "  - AMLPro prepared this draft; it did not send it and has not contacted you.",
    ]
    return "\n".join(lines) + "\n"


def _row(r) -> dict:
    d = dict(r)
    d["exhibit_ids"] = json.loads(d["exhibit_ids"])
    d["records"] = json.loads(d["records"])
    return d


@router.get("/{case_id}/preservation-packets")
def list_packets(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        rows = [_row(r) for r in db.execute(
            "SELECT * FROM case_preservation_packets WHERE case_id=? ORDER BY version DESC", (case_id,))]
    return {"items": rows, "record_options": RECORDS, "recipient_kinds": RECIPIENT_KINDS, "note": NOTE}


@router.post("/{case_id}/preservation-packets", status_code=201)
def create_packet(case_id: str, payload: PacketIn, user=Depends(get_current_user)):
    from app import case_exhibits, case_losses
    from app.case_management import ensure_case, record_event
    recipient = _clean(payload.recipient)
    if len(recipient) < 2:
        raise HTTPException(status_code=422, detail="Name the service the request is for")
    unknown = [r for r in payload.records if r not in RECORDS]
    if unknown or len(set(payload.records)) != len(payload.records):
        raise HTTPException(status_code=422, detail="Choose records from the listed options, each once")
    records = [r for r in RECORDS if r in payload.records]
    reference = _clean(payload.requester_reference)
    with connect() as db:
        ensure_schema(db)
        case_exhibits.ensure_schema(db)
        case_losses.ensure_schema(db)
        case = dict(ensure_case(db, case_id, user))
        exhibits = [dict(r) for r in db.execute("SELECT * FROM case_exhibits WHERE case_id=? ORDER BY number", (case_id,))]
        files, links = case_exhibits._targets(db, case_id)
        subjects, docs = choose_exhibits(case_exhibits.register(exhibits, files, links), payload.exhibit_ids)
        entries, loss_links = case_losses._load(db, case_id)
        version = db.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM case_preservation_packets WHERE case_id=?",
                             (case_id,)).fetchone()[0]
        if version > MAX_PACKETS:
            raise HTTPException(status_code=409, detail=f"A case holds at most {MAX_PACKETS} preservation packets")
        now = datetime.now(timezone.utc)
        text = compose(case=case, version=version, recipient=recipient, recipient_kind=payload.recipient_kind,
                       subjects=subjects, files=docs, records=records,
                       reconciliation=case_losses.reconcile(entries, loss_links), requester_reference=reference,
                       prepared_by=user["email"], prepared_on=now.date().isoformat())
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        cited = [x["id"] for x in subjects + docs]
        pid = str(uuid.uuid4())
        db.execute("INSERT INTO case_preservation_packets VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (pid, case_id, version, recipient, payload.recipient_kind, json.dumps(cited), json.dumps(records),
                    text, digest, user["email"], now.isoformat()))
        record_event(db, case_id, "preservation_packet_drafted", user["email"],
                     {"packet_id": pid, "version": version, "recipient": recipient, "sha256": digest,
                      "exhibits": [x["label"] for x in subjects + docs]}, user)
        out = _row(db.execute("SELECT * FROM case_preservation_packets WHERE id=?", (pid,)).fetchone())
    return {**out, "note": NOTE}
