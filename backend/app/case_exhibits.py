"""Case exhibit register (roadmap S8.19.06).

The case team gives each piece of evidence it will rely on a permanent exhibit number (EX-001, EX-002, ...). An
exhibit points at an encrypted evidence vault file or at a wallet or transaction linked to the case, and records who
supplied it, when it was obtained and why it matters. Numbers are never reused: an exhibit entered by mistake is
withdrawn with a reason, and its number stays in the register as withdrawn.

What the exhibit refers to is copied when it is registered (file name, size and SHA-256, or network and reference), so
the register stays readable if the file is later deleted under retention or the link is removed; the register then
flags that gap. The SHA-256 is the value the vault recorded at upload. Listing the register does not re-verify files;
it reports the vault's last verification result. The register describes evidence; it does not establish that what the
evidence says is true.
"""
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

KINDS = ("file", "wallet", "transaction")
SOURCES = ("client", "exchange", "authority", "investigator", "public_source", "other")
MAX_EXHIBITS = 999
NOTE = ("Exhibit register kept by the case team. Numbers are permanent; withdrawn exhibits keep their number. File "
        "hashes are the SHA-256 the evidence vault recorded at upload, and the integrity column is the vault's last "
        "verification result, not a fresh check. The register describes evidence; it does not prove what the evidence says.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_exhibits (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, number INTEGER NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('file','wallet','transaction')), target_id TEXT NOT NULL,
        title TEXT NOT NULL, source TEXT NOT NULL, obtained_on TEXT NOT NULL, relevance TEXT NOT NULL DEFAULT '',
        file_name TEXT NOT NULL DEFAULT '', file_sha256 TEXT NOT NULL DEFAULT '', file_size INTEGER,
        network TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, withdrawn_at TEXT, withdrawn_by TEXT, withdraw_reason TEXT,
        UNIQUE(case_id, number))""")


class ExhibitIn(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str = Field(pattern="^(file|wallet|transaction)$")
    target_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=3, max_length=160)
    source: str = Field(pattern="^(client|exchange|authority|investigator|public_source|other)$")
    obtained_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    relevance: str = Field(default="", max_length=500)


class WithdrawIn(BaseModel):
    model_config = {"extra": "forbid"}
    reason: str = Field(min_length=3, max_length=300)


def label(number: int) -> str:
    return f"EX-{number:03d}"


def _targets(db, case_id):
    from app.case_report import ensure_schema as ensure_links
    from app.evidence_vault import ensure_vault_schema
    ensure_links(db)
    ensure_vault_schema(db)
    files = {r["id"]: dict(r) for r in db.execute(
        "SELECT id, original_filename, size_bytes, sha256, uploaded_at, deleted_at, last_verified_at, last_verification_result "
        "FROM evidence_files WHERE case_id=? ORDER BY uploaded_at", (case_id,))}
    links = {r["id"]: dict(r) for r in db.execute(
        "SELECT id, kind, network, reference, note FROM case_links WHERE case_id=? AND kind IN ('wallet','transaction') "
        "ORDER BY added_at", (case_id,))}
    return files, links


def register(exhibits: list[dict], files: dict, links: dict) -> dict:
    """The register with each exhibit's current state, gaps to close and items not yet exhibited. Pure function."""
    rows, issues, used = [], [], set()
    for e in sorted(exhibits, key=lambda x: x["number"]):
        row = {**e, "label": label(e["number"]), "available": True, "integrity": "not_applicable"}
        active = not e.get("withdrawn_at")
        if e["kind"] == "file":
            f = files.get(e["target_id"])
            if f is None or f.get("deleted_at"):
                row["available"] = False
            else:
                row["integrity"] = f.get("last_verification_result") or "not_verified_since_upload"
                row["last_verified_at"] = f.get("last_verified_at")
        elif e["target_id"] not in links:
            row["available"] = False
        rows.append(row)
        if not active:
            continue
        used.add((e["kind"], e["target_id"]))
        if not row["available"]:
            what = "evidence file was deleted" if e["kind"] == "file" else "wallet or transaction is no longer linked to the case"
            issues.append({"kind": "target_unavailable", "exhibit": row["label"], "detail": f"The exhibit's {what}"})
        elif row["integrity"] not in ("intact", "not_applicable", "not_verified_since_upload"):
            issues.append({"kind": "integrity_failed", "exhibit": row["label"],
                           "detail": f"The vault's last integrity check of this file reported '{row['integrity']}'"})
    unregistered = [{"kind": "file", "target_id": fid, "name": f["original_filename"], "sha256": f["sha256"]}
                    for fid, f in files.items() if not f.get("deleted_at") and ("file", fid) not in used]
    unregistered += [{"kind": l["kind"], "target_id": lid, "name": f"{l['network']} {l['reference']}", "note": l.get("note", "")}
                     for lid, l in links.items() if (l["kind"], lid) not in used]
    active_count = sum(1 for r in rows if not r.get("withdrawn_at"))
    return {"items": rows, "issues": issues, "unregistered": unregistered,
            "counts": {"active": active_count, "withdrawn": len(rows) - active_count},
            "next_label": label(max((r["number"] for r in rows), default=0) + 1)}


@router.get("/{case_id}/exhibits")
def list_exhibits(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        exhibits = [dict(r) for r in db.execute("SELECT * FROM case_exhibits WHERE case_id=? ORDER BY number", (case_id,))]
        files, links = _targets(db, case_id)
    return {**register(exhibits, files, links), "note": NOTE}


@router.post("/{case_id}/exhibits", status_code=201)
def add_exhibit(case_id: str, payload: ExhibitIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    try:
        obtained = date.fromisoformat(payload.obtained_on)
    except ValueError:
        raise HTTPException(status_code=422, detail="Date obtained must be a real date")
    if obtained > date.today():
        raise HTTPException(status_code=422, detail="Date obtained cannot be in the future")
    title = payload.title.strip()
    if len(title) < 3:
        raise HTTPException(status_code=422, detail="Give the exhibit a short title")
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        files, links = _targets(db, case_id)
        snap = {"file_name": "", "file_sha256": "", "file_size": None, "network": "", "reference": ""}
        if payload.kind == "file":
            f = files.get(payload.target_id)
            if f is None or f.get("deleted_at"):
                raise HTTPException(status_code=404, detail="Evidence file not found in this case")
            snap.update(file_name=f["original_filename"], file_sha256=f["sha256"], file_size=f["size_bytes"])
        else:
            l = links.get(payload.target_id)
            if l is None or l["kind"] != payload.kind:
                raise HTTPException(status_code=404, detail=f"No {payload.kind} with that id is linked to this case")
            snap.update(network=l["network"], reference=l["reference"])
        if db.execute("SELECT 1 FROM case_exhibits WHERE case_id=? AND kind=? AND target_id=? AND withdrawn_at IS NULL",
                      (case_id, payload.kind, payload.target_id)).fetchone():
            raise HTTPException(status_code=409, detail="This item is already an exhibit in this case")
        number = db.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM case_exhibits WHERE case_id=?", (case_id,)).fetchone()[0]
        if number > MAX_EXHIBITS:
            raise HTTPException(status_code=409, detail=f"A case register holds at most {MAX_EXHIBITS} exhibit numbers")
        xid = str(uuid.uuid4())
        db.execute("INSERT INTO case_exhibits (id, case_id, number, kind, target_id, title, source, obtained_on, relevance, "
                   "file_name, file_sha256, file_size, network, reference, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (xid, case_id, number, payload.kind, payload.target_id, title, payload.source, payload.obtained_on,
                    payload.relevance.strip(), snap["file_name"], snap["file_sha256"], snap["file_size"], snap["network"],
                    snap["reference"], user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "exhibit_registered", user["email"],
                     {"exhibit": label(number), "exhibit_id": xid, "kind": payload.kind, "target_id": payload.target_id,
                      "sha256": snap["file_sha256"] or None}, user)
        return {**dict(db.execute("SELECT * FROM case_exhibits WHERE id=?", (xid,)).fetchone()), "label": label(number)}


@router.post("/{case_id}/exhibits/{exhibit_id}/retract")
def withdraw_exhibit(case_id: str, exhibit_id: str, payload: WithdrawIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        row = db.execute("SELECT * FROM case_exhibits WHERE id=? AND case_id=?", (exhibit_id, case_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Exhibit not found")
        if row["withdrawn_at"]:
            raise HTTPException(status_code=409, detail="This exhibit is already withdrawn")
        reason = payload.reason.strip()
        if len(reason) < 3:
            raise HTTPException(status_code=422, detail="Give a reason for withdrawing the exhibit")
        db.execute("UPDATE case_exhibits SET withdrawn_at=?, withdrawn_by=?, withdraw_reason=? WHERE id=?",
                   (datetime.now(timezone.utc).isoformat(), user["email"], reason, exhibit_id))
        record_event(db, case_id, "exhibit_withdrawn", user["email"],
                     {"exhibit": label(row["number"]), "exhibit_id": exhibit_id, "reason": reason}, user)
        return {**dict(db.execute("SELECT * FROM case_exhibits WHERE id=?", (exhibit_id,)).fetchone()), "label": label(row["number"])}
