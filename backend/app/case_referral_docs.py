"""Police and authority referral documentation (roadmap S8.19.08).

A victim or their representative usually has to give the police, a cybercrime unit or a regulator a written account of
the loss with the supporting material. This module drafts that document from what the case already holds:

- the complainant's own statement, typed by the case team and labelled as theirs (AMLPro does not verify it);
- a dated timeline of every active loss schedule entry, with the basis (confirmed, estimated, unknown) on each line;
- the per-asset loss totals, never adding confirmed, estimated and unknown together;
- the open reconciliation points (duplicates, unlinked or unscheduled transactions, unknown amounts), so gaps are shown
  to the authority rather than hidden;
- the exhibits cited by their permanent numbers (EX-001, ...), supporting files with the vault SHA-256;
- the preservation requests already drafted for the case (recipient, version, SHA-256), stated as drafts because AMLPro
  does not know whether the team sent them;
- optionally, an earlier referral recorded in the authority tracker (S8.19.09), so a supplementary document carries the
  authority's own reference.

AMLPro only drafts. It does not file, submit or contact any authority. Each draft is stored with its own version
number and the SHA-256 of its text, so the version handed over can be identified later; a correction is a new version.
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

AUTHORITY_KINDS = {"police": "Police", "cybercrime_unit": "Cybercrime unit or portal", "regulator": "Regulator",
                   "prosecutor": "Prosecutor", "court": "Court", "other": "Other authority"}
STATEMENT_BY = {"victim": "the victim", "representative": "the victim's authorised representative",
                "investigator": "the case investigator"}
MAX_DOCUMENTS = 100
MAX_STATEMENT_LINES = 80
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
NOTE = ("Draft only. AMLPro does not file, submit or send this document or contact any authority. The statement is the "
        "complainant's own account; AMLPro has not verified it. Confirmed losses were checked by the case team against "
        "the cited transactions; estimated and unknown losses are not proven.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_referral_documents (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, version INTEGER NOT NULL, authority TEXT NOT NULL,
        authority_kind TEXT NOT NULL, jurisdiction TEXT NOT NULL DEFAULT '', referral_id TEXT,
        exhibit_ids TEXT NOT NULL, preservation_ids TEXT NOT NULL, body_text TEXT NOT NULL, sha256 TEXT NOT NULL,
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(case_id, version))""")


class DocumentIn(BaseModel):
    model_config = {"extra": "forbid"}
    authority: str = Field(min_length=2, max_length=160)
    authority_kind: str = Field(pattern="^(police|cybercrime_unit|regulator|prosecutor|court|other)$")
    jurisdiction: str = Field(default="", pattern="^([A-Z]{2})?$")
    statement: str = Field(min_length=20, max_length=6000)
    statement_by: str = Field(pattern="^(victim|representative|investigator)$")
    exhibit_ids: list[str] = Field(min_length=1, max_length=70)
    include_preservation: bool = True
    referral_id: str | None = Field(default=None, max_length=64)


def _clean(text: str) -> str:
    return " ".join(CONTROL_RE.sub(" ", text).split())


def clean_statement(text: str) -> list[str]:
    """Keep the complainant's paragraphs; drop control characters and collapse runs of blank lines."""
    lines, blank = [], False
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = _clean(raw)
        if not line:
            if lines and not blank:
                lines.append("")
            blank = True
            continue
        lines.append(line)
        blank = False
    while lines and not lines[-1]:
        lines.pop()
    if sum(len(x) for x in lines) < 20:
        raise HTTPException(status_code=422, detail="Write the statement in at least a sentence or two")
    if len(lines) > MAX_STATEMENT_LINES:
        raise HTTPException(status_code=422, detail=f"Keep the statement to {MAX_STATEMENT_LINES} lines; attach longer accounts as a file exhibit")
    return lines


def compose(*, case: dict, version: int, authority: str, authority_kind: str, jurisdiction: str, statement_by: str,
            statement: list[str], entries: list[dict], reconciliation: dict, subjects: list[dict], files: list[dict],
            packets: list[dict], referral: dict | None, prepared_by: str, prepared_on: str) -> str:
    """The referral document text. Pure function: the same inputs always give the same text (and the same SHA-256)."""
    lines = [
        "DRAFT REFERRAL DOCUMENT - NOT FILED BY AMLPRO",
        "",
        f"To: {authority} ({AUTHORITY_KINDS[authority_kind]})" + (f", jurisdiction {jurisdiction}" if jurisdiction else ""),
        f"Case: {case['title']} (AMLPro case {case['id']}), document version {version}",
        f"Prepared by: {prepared_by} on {prepared_on}",
    ]
    if referral:
        ref = f"reference {referral['reference']}" if referral.get("reference") else "no reference recorded"
        lines.append(f"Supplements the referral to {referral['authority']} submitted on {referral['submitted_on']} ({ref})")
    lines += ["", f"1. Statement (in the words of {STATEMENT_BY[statement_by]}; not verified by AMLPro)"]
    lines += [f"  {x}" if x else "" for x in statement]

    lines += ["", "2. Timeline of reported losses (case loss schedule)"]
    active = sorted((e for e in entries if not e.get("withdrawn_at")), key=lambda e: (e["occurred_on"], e["created_at"]))
    if not active:
        lines.append("  No loss schedule entries are recorded for this case yet.")
    for e in active:
        amount = f"{e['amount']} {e['asset']}" if e["basis"] != "unknown" else f"unknown amount of {e['asset']}"
        where = f" on {e['network']}" if e["network"] else ""
        lines.append(f"  {e['occurred_on']}  {amount}{where}  [{e['basis']}]")
        if e["tx_hash"]:
            lines.append(f"         transaction {e['tx_hash']}")
        if e.get("basis_note"):
            lines.append(f"         note: {e['basis_note']}")

    lines += ["", "3. Loss totals per asset (confirmed, estimated and unknown are never added together)"]
    rows = reconciliation.get("by_asset") or []
    if not rows:
        lines.append("  None.")
    for g in rows:
        where = f" on {g['network']}" if g["network"] else ""
        unknown = f", plus {g['unknown_count']} loss(es) of unknown amount" if g["unknown_count"] else ""
        lines.append(f"  {g['asset']}{where}: confirmed {g['confirmed']}, estimated {g['estimated']}{unknown}")
    for currency, v in (reconciliation.get("reported_value_by_currency") or {}).items():
        lines.append(f"  Value reported by the client in {currency} (client's figures, not AMLPro prices): "
                     f"confirmed {v['confirmed']}, estimated {v['estimated']}")

    issues = reconciliation.get("issues") or []
    lines += ["", "4. Open points in the loss figures"]
    if not issues:
        lines.append("  None recorded." if active else "  The loss schedule is empty.")
    for i in issues:
        tx = f" ({i['network']} {i['tx_hash']})" if i.get("tx_hash") else ""
        lines.append(f"  - {i['detail']}{tx}")

    lines += ["", "5. Exhibits (cited by exhibit number)"]
    for x in subjects:
        lines.append(f"  {x['label']}  {x['kind']}  {x['network']}  {x['reference']}")
        lines.append(f"         {x['title']}" + (f" - {x['relevance']}" if x.get("relevance") else ""))
    for x in files:
        lines.append(f"  {x['label']}  file  {x['file_name']}  sha256 {x['file_sha256']}")
        lines.append(f"         {x['title']}")

    lines += ["", "6. Preservation requests drafted for this case"]
    if not packets:
        lines.append("  None included.")
    for p in packets:
        lines.append(f"  Version {p['version']} to {p['recipient']}, drafted {p['created_at'][:10]}, sha256 {p['sha256']}")
    if packets:
        lines.append("  These are drafts prepared in AMLPro; whether and when each was sent is recorded by the case team.")

    lines += [
        "",
        "Limitations",
        "  - The statement is the complainant's account and has not been verified by AMLPro.",
        "  - Which person or service controls an address is the case team's assessment from blockchain analysis, not a confirmed fact.",
        "  - Confirmed losses were checked by the case team against the cited transactions; estimated and unknown losses are not proven.",
        "  - AMLPro prepared this draft; it did not file or submit it and has not contacted the authority.",
    ]
    return "\n".join(lines) + "\n"


def _row(r) -> dict:
    d = dict(r)
    d["exhibit_ids"] = json.loads(d["exhibit_ids"])
    d["preservation_ids"] = json.loads(d["preservation_ids"])
    return d


@router.get("/{case_id}/referral-documents")
def list_documents(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        rows = [_row(r) for r in db.execute(
            "SELECT * FROM case_referral_documents WHERE case_id=? ORDER BY version DESC", (case_id,))]
    return {"items": rows, "authority_kinds": AUTHORITY_KINDS, "statement_by": STATEMENT_BY, "note": NOTE}


@router.post("/{case_id}/referral-documents", status_code=201)
def create_document(case_id: str, payload: DocumentIn, user=Depends(get_current_user)):
    from app import case_authority, case_exhibits, case_losses, case_preservation
    from app.case_management import ensure_case, record_event
    authority = _clean(payload.authority)
    if len(authority) < 2:
        raise HTTPException(status_code=422, detail="Name the authority the document is for")
    statement = clean_statement(payload.statement)
    with connect() as db:
        for module in (case_exhibits, case_losses, case_preservation, case_authority):
            module.ensure_schema(db)
        ensure_schema(db)
        case = dict(ensure_case(db, case_id, user))
        referral = None
        if payload.referral_id:
            row = db.execute("SELECT * FROM case_authority_referrals WHERE id=? AND case_id=?",
                             (payload.referral_id, case_id)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Referral not found in this case")
            if row["withdrawn_at"]:
                raise HTTPException(status_code=409, detail="That referral was withdrawn and cannot be supplemented")
            referral = dict(row)
        exhibits = [dict(r) for r in db.execute("SELECT * FROM case_exhibits WHERE case_id=? ORDER BY number", (case_id,))]
        targets, links = case_exhibits._targets(db, case_id)
        subjects, docs = case_preservation.choose_exhibits(
            case_exhibits.register(exhibits, targets, links), payload.exhibit_ids,
            missing_subject="Cite at least one wallet or transaction exhibit the authority can check")
        entries, loss_links = case_losses._load(db, case_id)
        packets = [dict(r) for r in db.execute(
            "SELECT id, version, recipient, sha256, created_at FROM case_preservation_packets WHERE case_id=? ORDER BY version",
            (case_id,))] if payload.include_preservation else []
        version = db.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM case_referral_documents WHERE case_id=?",
                             (case_id,)).fetchone()[0]
        if version > MAX_DOCUMENTS:
            raise HTTPException(status_code=409, detail=f"A case holds at most {MAX_DOCUMENTS} referral documents")
        now = datetime.now(timezone.utc)
        text = compose(case=case, version=version, authority=authority, authority_kind=payload.authority_kind,
                       jurisdiction=payload.jurisdiction, statement_by=payload.statement_by, statement=statement,
                       entries=entries, reconciliation=case_losses.reconcile(entries, loss_links), subjects=subjects,
                       files=docs, packets=packets, referral=referral, prepared_by=user["email"],
                       prepared_on=now.date().isoformat())
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        cited = [x["id"] for x in subjects + docs]
        did = str(uuid.uuid4())
        db.execute("INSERT INTO case_referral_documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (did, case_id, version, authority, payload.authority_kind, payload.jurisdiction,
                    referral["id"] if referral else None, json.dumps(cited), json.dumps([p["id"] for p in packets]),
                    text, digest, user["email"], now.isoformat()))
        record_event(db, case_id, "referral_document_drafted", user["email"],
                     {"document_id": did, "version": version, "authority": authority, "sha256": digest,
                      "exhibits": [x["label"] for x in subjects + docs]}, user)
        out = _row(db.execute("SELECT * FROM case_referral_documents WHERE id=?", (did,)).fetchone())
    return {**out, "note": NOTE}
