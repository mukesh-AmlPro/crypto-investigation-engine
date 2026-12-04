"""Address intelligence: independent labels with provenance.

Every label carries its source, classification and confidence. Labels are
never inferred from names; user notes are always classified USER-ADDED NOTE.
"""
import csv
import io
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_roles
from app.roles import SUPER_ADMIN
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect

router = APIRouter(prefix="/labels", tags=["Address intelligence"])

CLASSIFICATIONS = ["OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED", "PUBLICLY REPORTED", "COMMUNITY LABEL",
                   "HEURISTIC", "UNVERIFIED", "USER-ADDED NOTE"]
CATEGORIES = ["sanctioned", "exchange", "bridge", "mixer", "scam", "ransomware", "darknet", "hack", "gambling",
              "defi", "custodian", "merchant", "law-enforcement-seizure", "other"]
CASE_INSENSITIVE = {"ethereum", "bnb-smart-chain", "polygon", "arbitrum-one", "optimism", "avalanche-c", "base",
                    "sonic", "near", "cosmos", "cardano", "bitcoin-cash"}


def norm(network: str, address: str) -> str:
    value = address.strip()
    try:
        value = validate(network, value)
    except InvalidAddress:
        pass
    return value.lower() if network in CASE_INSENSITIVE or value.lower().startswith("bc1") else value


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS address_labels (
        id TEXT PRIMARY KEY, network TEXT NOT NULL, address TEXT NOT NULL, label TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'other', classification TEXT NOT NULL, source TEXT NOT NULL,
        source_url TEXT NOT NULL DEFAULT '', publication_date TEXT, retrieved_at TEXT NOT NULL,
        evidence_reference TEXT NOT NULL DEFAULT '', confidence TEXT NOT NULL DEFAULT 'low',
        last_reviewed TEXT, created_by TEXT NOT NULL DEFAULT 'system', tenant_id TEXT,
        origin TEXT NOT NULL DEFAULT 'manual', active INTEGER NOT NULL DEFAULT 1)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_labels_address ON address_labels(network, address)")


def labels_for(db, network: str, addresses: list[str], tenant_id: str = "default") -> dict[str, list[dict]]:
    ensure_schema(db)
    keys = {norm(network, a): a for a in addresses if a}
    out: dict[str, list[dict]] = {}
    if not keys:
        return out
    marks = ",".join("?" for _ in keys)
    rows = db.execute(f"""SELECT * FROM address_labels WHERE active=1 AND network=? AND address IN ({marks})
                          AND (tenant_id IS NULL OR tenant_id=?)""", (network, *keys, tenant_id)).fetchall()
    for r in rows:
        out.setdefault(keys[r["address"]], []).append(dict(r))
    return out


def add_label(db, *, network, address, label, category, classification, source, source_url="",
              publication_date=None, evidence_reference="", confidence="low", created_by="system",
              tenant_id=None, origin="manual") -> dict:
    ensure_schema(db)
    row = {"id": str(uuid.uuid4()), "network": network, "address": norm(network, address), "label": label[:200],
           "category": category, "classification": classification, "source": source[:200], "source_url": source_url[:500],
           "publication_date": publication_date, "retrieved_at": now(), "evidence_reference": evidence_reference[:1000],
           "confidence": confidence, "last_reviewed": now(), "created_by": created_by, "tenant_id": tenant_id,
           "origin": origin, "active": 1}
    db.execute(f"INSERT INTO address_labels ({','.join(row)}) VALUES ({','.join('?' for _ in row)})", tuple(row.values()))
    return row


PACK_DIR = __import__("pathlib").Path(__file__).with_name("label_packs")


def load_official_packs(db) -> dict:
    """Load bundled label packs (operator-published contract addresses with their documentation URL).
    Idempotent: entries already present from the same pack are skipped."""
    ensure_schema(db)
    loaded, skipped = 0, 0
    for path in sorted(PACK_DIR.glob("*.json")):
        pack = json.loads(path.read_text(encoding="utf-8"))
        origin = "pack:" + pack["pack"]
        for e in pack["entries"]:
            addr = norm(e["network"], e["address"])
            if db.execute("SELECT 1 FROM address_labels WHERE network=? AND address=? AND origin=? AND label=?",
                          (e["network"], addr, origin, e["label"])).fetchone():
                skipped += 1
                continue
            add_label(db, network=e["network"], address=e["address"], label=e["label"], category=e.get("category", "bridge"),
                      classification="OFFICIALLY CONFIRMED", source=e["source"], source_url=e["source_url"],
                      publication_date=pack.get("version"), confidence="high", origin=origin,
                      evidence_reference=f"Listed on the operator's documentation page; bundled pack {pack['pack']} {pack.get('version', '')}")
            loaded += 1
    return {"loaded": loaded, "already_present": skipped}


class LabelIn(BaseModel):
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(min_length=2, max_length=130)
    label: str = Field(min_length=2, max_length=200)
    category: str = Field(default="other")
    classification: str = Field(default="USER-ADDED NOTE")
    source: str = Field(default="", max_length=200)
    source_url: str = Field(default="", max_length=500)
    publication_date: str | None = Field(default=None, max_length=40)
    evidence_reference: str = Field(default="", max_length=1000)
    confidence: str = Field(default="low", pattern="^(high|medium|low)$")


def _check(payload: LabelIn, user: dict) -> LabelIn:
    if payload.network not in ORDER:
        raise HTTPException(status_code=422, detail="Unsupported network")
    try:
        validate(payload.network, payload.address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if payload.category not in CATEGORIES:
        raise HTTPException(status_code=422, detail=f"Category must be one of {CATEGORIES}")
    if payload.classification not in CLASSIFICATIONS:
        raise HTTPException(status_code=422, detail=f"Classification must be one of {CLASSIFICATIONS}")
    if payload.classification != "USER-ADDED NOTE":
        if user["role"] != SUPER_ADMIN:
            raise HTTPException(status_code=403, detail="Only the Super Admin can add sourced labels; investigators add USER-ADDED NOTE")
        if not payload.source or not (payload.source_url or payload.evidence_reference):
            raise HTTPException(status_code=422, detail="Sourced labels require a source and a source URL or evidence reference")
    return payload


@router.get("/{network}/{address}")
def get_labels(network: str, address: str, user=Depends(get_current_user)):
    with connect() as db:
        found = labels_for(db, network, [address], user.get("tenant_id", "default"))
    return {"network": network, "address": address, "labels": found.get(address, [])}


@router.get("")
def search_labels(q: str | None = Query(default=None, max_length=100), category: str | None = None,
                  limit: int = Query(default=100, ge=1, le=500), user=Depends(get_current_user)):
    clauses, params = ["active=1", "(tenant_id IS NULL OR tenant_id=?)"], [user.get("tenant_id", "default")]
    if q:
        clauses.append("(address LIKE ? OR label LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    if category:
        clauses.append("category=?")
        params.append(category)
    with connect() as db:
        ensure_schema(db)
        rows = db.execute(f"SELECT * FROM address_labels WHERE {' AND '.join(clauses)} ORDER BY retrieved_at DESC LIMIT ?",
                          (*params, limit)).fetchall()
    return {"items": [dict(r) for r in rows], "classifications": CLASSIFICATIONS, "categories": CATEGORIES}


@router.post("", status_code=201)
def create_label(payload: LabelIn, user=Depends(get_current_user)):
    payload = _check(payload, user)
    with connect() as db:
        row = add_label(
            db, network=payload.network, address=payload.address, label=payload.label, category=payload.category,
            classification=payload.classification, source=payload.source or f"User note by {user['email']}",
            source_url=payload.source_url, publication_date=payload.publication_date,
            evidence_reference=payload.evidence_reference, confidence=payload.confidence,
            created_by=user["email"], tenant_id=user.get("tenant_id", "default"))
        audit.record(db, "label.created", actor=user, target_type="address", target_id=f"{payload.network}:{row['address']}",
                     details={"label": payload.label, "classification": payload.classification})
    return row


@router.delete("/{label_id}")
def delete_label(label_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM address_labels WHERE id=? AND active=1", (label_id,)).fetchone()
        if row is None or row["origin"] != "manual" or row["tenant_id"] not in (user.get("tenant_id", "default"),):
            raise HTTPException(status_code=404, detail="Label not found")
        if user["role"] != SUPER_ADMIN and row["created_by"] != user["email"]:
            raise HTTPException(status_code=403, detail="You can remove only your own labels")
        db.execute("UPDATE address_labels SET active=0, last_reviewed=? WHERE id=?", (now(), label_id))
        audit.record(db, "label.removed", actor=user, target_type="label", target_id=label_id)
    return {"status": "removed"}


@router.post("/import", status_code=201)
async def import_labels(file: UploadFile = File(...), user=Depends(require_roles(SUPER_ADMIN))):
    """Import sourced labels from CSV or JSON. Required columns: network,address,label,category,
    classification,source and source_url or evidence_reference."""
    raw = (await file.read(5 * 1024 * 1024 + 1))
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Import file too large (5 MB max)")
    text = raw.decode("utf-8-sig", errors="replace")
    rows = json.loads(text) if text.lstrip().startswith("[") else list(csv.DictReader(io.StringIO(text)))
    imported, errors = 0, []
    with connect() as db:
        for i, r in enumerate(rows, start=1):
            try:
                payload = _check(LabelIn(**{k: v for k, v in r.items() if k in LabelIn.model_fields and v not in (None, "")}), user)
                add_label(db, network=payload.network, address=payload.address, label=payload.label, category=payload.category,
                          classification=payload.classification, source=payload.source, source_url=payload.source_url,
                          publication_date=payload.publication_date, evidence_reference=payload.evidence_reference,
                          confidence=payload.confidence, created_by=user["email"], tenant_id=None, origin="import")
                imported += 1
            except Exception as exc:
                detail = getattr(exc, "detail", None) or str(exc)
                errors.append({"row": i, "error": str(detail)[:200]})
        audit.record(db, "label.imported", actor=user, details={"imported": imported, "errors": len(errors), "file": file.filename})
    return {"imported": imported, "errors": errors[:50]}
