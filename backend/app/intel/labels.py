"""Address intelligence: independent labels with provenance.

Every label carries its source, classification and confidence. Labels are
never inferred from names; user notes are always classified USER-ADDED NOTE.
"""
from app.chains.evm_config import EVM_CONFIG
import csv
import hashlib
import io
import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, UploadFile
from pydantic import AwareDatetime, BaseModel, Field

from app import audit
from app.auth import get_current_user, require_roles
from app.roles import SUPER_ADMIN
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel.burn_addresses import built_in_label, is_burn
from app.intel import issuer_freezes
from app.intel.label_usage import (ensure_correction_notice_schema,
                                   list_label_correction_notices,
                                   mark_label_correction_notice_read,
                                   notify_label_consumers)

router = APIRouter(prefix="/labels", tags=["Address intelligence"])

CLASSIFICATIONS = ["OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED", "PUBLICLY REPORTED", "COMMUNITY LABEL",
                   "HEURISTIC", "UNVERIFIED", "USER-ADDED NOTE"]
CATEGORIES = ["sanctioned", "exchange", "bridge", "mixer", "scam", "ransomware", "darknet", "hack", "gambling",
              "defi", "custodian", "merchant", "law-enforcement-seizure", "issuer-freeze", "other"]
CASE_INSENSITIVE = {"ethereum", "bnb-smart-chain", "polygon", "arbitrum-one", "optimism", "avalanche-c", "base",
                    "sonic", "near", "cosmos", "cardano", "bitcoin-cash", "sui", "aptos"} | set(EVM_CONFIG)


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
    # Only workspace labels: shared imports have no tenant, so the index stays small.
    db.execute("""CREATE INDEX IF NOT EXISTS idx_labels_workspace ON address_labels(tenant_id, retrieved_at)
                  WHERE tenant_id IS NOT NULL""")
    cols = {r[1] for r in db.execute("PRAGMA table_info(address_labels)")}
    for name, decl in EXTRA_COLUMNS.items():
        if name not in cols:
            db.execute(f"ALTER TABLE address_labels ADD COLUMN {name} {decl}")
    db.execute("""CREATE TABLE IF NOT EXISTS label_reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT, label_id TEXT NOT NULL, action TEXT NOT NULL, actor TEXT NOT NULL,
        at TEXT NOT NULL, comment TEXT NOT NULL DEFAULT '', details_json TEXT NOT NULL DEFAULT '{}')""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_label_reviews ON label_reviews(label_id, id)")
    db.execute("""CREATE TABLE IF NOT EXISTS address_label_versions (
        id TEXT PRIMARY KEY, label_id TEXT NOT NULL, version INTEGER NOT NULL,
        action TEXT NOT NULL, actor TEXT NOT NULL, recorded_at TEXT NOT NULL,
        previous_hash TEXT NOT NULL, snapshot_json TEXT NOT NULL, content_hash TEXT NOT NULL,
        UNIQUE(label_id, version))""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_address_label_versions ON address_label_versions(label_id, version)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS address_label_versions_no_update
                  BEFORE UPDATE ON address_label_versions
                  BEGIN SELECT RAISE(ABORT, 'address label versions are append-only'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS address_label_versions_no_delete
                  BEFORE DELETE ON address_label_versions
                  BEGIN SELECT RAISE(ABORT, 'address label versions are append-only'); END""")


# Section 16 record fields added to the original schema (existing rows count as approved, direct).
# Expiry affects current intelligence only. Keep the record and its review history.
CURRENT_LABEL = "active=1 AND (expires_at IS NULL OR julianday(expires_at) > julianday('now'))"

EXTRA_COLUMNS = {
    "expires_at": "TEXT",
    "entity": "TEXT NOT NULL DEFAULT ''",
    "review_status": "TEXT NOT NULL DEFAULT 'approved'",
    "reviewed_by": "TEXT",
    "first_identified": "TEXT",
    "effective_date": "TEXT",
    "removal_date": "TEXT",
    "relationship": "TEXT NOT NULL DEFAULT 'direct'",
    "analyst_notes": "TEXT NOT NULL DEFAULT ''",
    "source_last_verified": "TEXT",
}
REVIEW_STATES = ("approved", "pending", "rejected")


def log_review(db, label_id: str, action: str, actor: str, comment: str = "", details: dict | None = None):
    db.execute("INSERT INTO label_reviews (label_id, action, actor, at, comment, details_json) VALUES (?,?,?,?,?,?)",
               (label_id, action, actor, now(), comment[:2000], json.dumps(details or {}, default=str)))


def record_label_version(db, row, action: str, actor: str) -> dict:
    """Append a canonical, tamper-evident snapshot of a label revision."""
    label = dict(row)
    prior = db.execute("SELECT version, content_hash FROM address_label_versions WHERE label_id=? "
                       "ORDER BY version DESC LIMIT 1", (label["id"],)).fetchone()
    version = int(prior["version"]) + 1 if prior else 1
    previous_hash = prior["content_hash"] if prior else ""
    recorded_at = now()
    snapshot_json = json.dumps(label, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    envelope = json.dumps({"label_id": label["id"], "version": version, "action": action,
                           "actor": actor, "recorded_at": recorded_at,
                           "previous_hash": previous_hash, "snapshot": json.loads(snapshot_json)},
                          sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    content_hash = hashlib.sha256(envelope.encode("utf-8")).hexdigest()
    result = {"id": str(uuid.uuid4()), "label_id": label["id"], "version": version,
              "action": action, "actor": actor, "recorded_at": recorded_at,
              "previous_hash": previous_hash, "snapshot_json": snapshot_json,
              "content_hash": content_hash}
    db.execute("INSERT INTO address_label_versions "
               "(id,label_id,version,action,actor,recorded_at,previous_hash,snapshot_json,content_hash) "
               "VALUES (:id,:label_id,:version,:action,:actor,:recorded_at,:previous_hash,:snapshot_json,:content_hash)",
               result)
    return result


SAFE_URL = re.compile(r"^https?://[^\s<>\"']+$", re.IGNORECASE)


def safe_source_url(value) -> str:
    """Only http(s) URLs are kept: a label's source link is rendered as a hyperlink, so javascript:, data: and
    other schemes are dropped on write and on read (rows stored before this check included)."""
    value = (value or "").strip()
    return value if SAFE_URL.match(value) else ""


def public_row(row) -> dict:
    out = dict(row)
    if "source_url" in out:
        out["source_url"] = safe_source_url(out["source_url"])
    return out


def labels_for(db, network: str, addresses: list[str], tenant_id: str = "default",
               include_pending: bool = False) -> dict[str, list[dict]]:
    """Active labels for addresses. Only approved records are used for risk, unless include_pending is set
    (screening uses it to report "Suspicious / Under Review")."""
    ensure_schema(db)
    keys = {norm(network, a): a for a in addresses if a}
    out: dict[str, list[dict]] = {}
    if not keys:
        return out
    marks = ",".join("?" for _ in keys)
    review = "review_status IN ('approved','pending')" if include_pending else "review_status='approved'"
    rows = db.execute(f"""SELECT * FROM address_labels WHERE {CURRENT_LABEL} AND network=? AND address IN ({marks})
                          AND (tenant_id IS NULL OR tenant_id=?) AND {review}""", (network, *keys, tenant_id)).fetchall()
    for r in rows:
        out.setdefault(keys[r["address"]], []).append(public_row(r))
    if network in issuer_freezes.NETWORKS:  # wallets that Tether or Circle froze, from the contracts' own events
        for key, rows_ in issuer_freezes.lookup(db, network, list(keys)).items():
            out.setdefault(keys[key], []).extend(issuer_freezes.as_label(r) for r in rows_)
    for key, a in keys.items():
        if is_burn(network, key):  # nobody's address: a shared dataset's label for it would describe every wallet that ever got new tokens
            out[a] = [built_in_label(network, key), *(r for r in out.get(a, []) if r.get("tenant_id"))]
    return out


def add_label(db, *, network, address, label, category, classification, source, source_url="",
              publication_date=None, evidence_reference="", confidence="low", created_by="system",
              tenant_id=None, origin="manual", review_status="approved", entity="", first_identified=None,
              effective_date=None, relationship="direct", analyst_notes="", source_last_verified=None,
              expires_at: datetime | None = None) -> dict:
    if expires_at is not None and expires_at.utcoffset() is None:
        raise ValueError("Expiry requires a timezone")
    ensure_schema(db)
    row = {"id": str(uuid.uuid4()), "network": network, "address": norm(network, address), "label": label[:200],
           "category": category, "classification": classification, "source": source[:200], "source_url": safe_source_url(source_url)[:500],
           "publication_date": publication_date, "retrieved_at": now(), "evidence_reference": evidence_reference[:1000],
           "confidence": confidence, "last_reviewed": now(), "created_by": created_by, "tenant_id": tenant_id,
           "origin": origin, "active": 1, "review_status": review_status, "entity": (entity or "")[:200],
           "first_identified": first_identified, "effective_date": effective_date, "relationship": relationship,
           "analyst_notes": (analyst_notes or "")[:4000], "reviewed_by": created_by if review_status == "approved" else None,
           "source_last_verified": source_last_verified,
           "expires_at": expires_at.astimezone(timezone.utc).isoformat() if expires_at else None}
    db.execute(f"INSERT INTO address_labels ({','.join(row)}) VALUES ({','.join('?' for _ in row)})", tuple(row.values()))
    record_label_version(db, row, "created", created_by)
    log_review(db, row["id"], "submitted" if review_status == "pending" else "created", created_by,
               details={"classification": classification, "source": source, "origin": origin})
    if review_status == "approved" and (expires_at is None or expires_at > datetime.now(timezone.utc)):  # S6.17: early warning for watches that dealt with this address
        from app.intel.early_warning import on_label_active
        on_label_active(db, row)
    return row


PACK_DIR = __import__("pathlib").Path(__file__).with_name("label_packs")


def load_official_packs(db) -> dict:
    """Load bundled sourced label packs, preserving each pack's evidence strength and provenance.

    Packs default to officially confirmed operator addresses for backward compatibility. A community
    dataset must explicitly declare its lower confidence and relationship limits in its own metadata.
    """
    ensure_schema(db)
    loaded, skipped = 0, 0
    for path in sorted(PACK_DIR.glob("*.json")):
        pack = json.loads(path.read_text(encoding="utf-8"))
        classification = pack.get("classification", "OFFICIALLY CONFIRMED")
        confidence = pack.get("confidence", "high")
        if classification not in CLASSIFICATIONS or confidence not in {"high", "medium", "low"}:
            raise ValueError(f"Invalid label pack evidence level: {path.name}")
        origin = "pack:" + pack["pack"]
        for e in pack["entries"]:
            addr = norm(e["network"], e["address"])
            if e.get("previous_label"):      # the source renamed this entry: rename our row instead of adding a second label
                for old in db.execute("SELECT id FROM address_labels WHERE network=? AND address=? AND origin=? AND label=?",
                                      (e["network"], addr, origin, e["previous_label"])).fetchall():
                    db.execute("UPDATE address_labels SET label=?, entity=?, evidence_reference=? WHERE id=?",
                               (e["label"], e.get("entity", ""), e.get("evidence_reference", ""), old["id"]))
                    log_review(db, old["id"], "source_renamed", "system:official-pack-loader",
                               details={"pack": pack["pack"], "previous_label": e["previous_label"], "label": e["label"]})
            existing = db.execute("SELECT id,source_last_verified FROM address_labels "
                                  "WHERE network=? AND address=? AND origin=? AND label=?",
                                  (e["network"], addr, origin, e["label"])).fetchone()
            if existing:
                if e.get("entity"):  # backfill the bridge identity on packs loaded before it was recorded
                    db.execute("UPDATE address_labels SET entity=? WHERE network=? AND address=? AND origin=? AND label=? "
                               "AND (entity IS NULL OR entity='')", (e["entity"], e["network"], addr, origin, e["label"]))
                verified = e.get("last_verified", pack.get("last_verified"))
                if verified and existing["source_last_verified"] != verified:
                    db.execute("UPDATE address_labels SET source_last_verified=? WHERE id=?",
                               (verified, existing["id"]))
                    log_review(db, existing["id"], "source_verification_refreshed", "system:official-pack-loader",
                              details={"pack": pack["pack"], "previous": existing["source_last_verified"],
                                       "current": verified, "source_url": pack.get("source_url", "")})
                skipped += 1
                continue
            add_label(db, network=e["network"], address=e["address"], label=e["label"],
                      category=e.get("category", pack.get("category", "bridge")),
                      entity=e.get("entity", ""),
                      classification=e.get("classification", classification), source=e.get("source", pack.get("source", "")),
                      source_url=e.get("source_url", pack.get("source_url", "")),
                      publication_date=e.get("publication_date", pack.get("version")),
                      source_last_verified=e.get("last_verified", pack.get("last_verified")),
                      confidence=e.get("confidence", confidence), origin=origin,
                      relationship=e.get("relationship", pack.get("relationship", "direct")),
                      analyst_notes=e.get("analyst_notes", pack.get("analyst_notes", "")),
                      evidence_reference=e.get("evidence_reference") or
                      f"Listed in bundled source pack {pack['pack']} {pack.get('version', '')}")
            loaded += 1
    return {"loaded": loaded, "already_present": skipped}


class LabelIn(BaseModel):
    expires_at: AwareDatetime | None = None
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
    entity: str = Field(default="", max_length=200)
    first_identified: str | None = Field(default=None, max_length=40)
    effective_date: str | None = Field(default=None, max_length=40)
    relationship: str = Field(default="direct", pattern="^(direct|indirect)$")
    analyst_notes: str = Field(default="", max_length=4000)


def _check(payload: LabelIn, user: dict) -> LabelIn:
    if payload.network not in ORDER:
        raise HTTPException(status_code=422, detail="Unsupported network")
    try:
        validate(payload.network, payload.address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if payload.source_url and not safe_source_url(payload.source_url):
        raise HTTPException(status_code=422, detail="Source URL must be an http:// or https:// address")
    if payload.category not in CATEGORIES:
        raise HTTPException(status_code=422, detail=f"Category must be one of {CATEGORIES}")
    if payload.classification not in CLASSIFICATIONS:
        raise HTTPException(status_code=422, detail=f"Classification must be one of {CLASSIFICATIONS}")
    if payload.classification != "USER-ADDED NOTE":
        if not payload.source or not (payload.source_url or payload.evidence_reference):
            raise HTTPException(status_code=422, detail="Sourced labels require a source and a source URL or evidence reference")
    return payload


class ReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    decision: str = Field(pattern="^(approve|reject)$")
    classification: str | None = None
    comment: str = Field(default="", max_length=2000)


@router.get("/review-queue")
def review_queue(user=Depends(require_roles(SUPER_ADMIN))):
    """Intelligence records submitted by Investigators and awaiting the Super Admin's decision."""
    with connect() as db:
        ensure_schema(db)
        rows = db.execute(f"SELECT * FROM address_labels WHERE review_status='pending' AND {CURRENT_LABEL} ORDER BY retrieved_at").fetchall()
        items = [public_row(r) | {"submitter_reliability": submitter_reliability(db, r["created_by"])} for r in rows]
    return {"items": items}


def submitter_reliability(db, email: str) -> dict:
    """S10.12.01: a reviewer sees how a submitter's earlier submissions were decided, and whether they are submitting in a
    burst, as a guard against intelligence poisoning. Counts only manual submissions; it never decides anything itself."""
    counts = dict(db.execute("""SELECT review_status, COUNT(*) FROM address_labels WHERE created_by=? AND origin='manual'
                                GROUP BY review_status""", (email,)).fetchall())
    approved, rejected = counts.get("approved", 0), counts.get("rejected", 0)
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    last_day = db.execute("SELECT COUNT(*) FROM address_labels WHERE created_by=? AND origin='manual' AND retrieved_at>=?",
                          (email, since)).fetchone()[0]
    warnings = []
    if rejected >= 5 and rejected / max(1, approved + rejected) > 0.5:
        warnings.append("Most of this submitter's earlier submissions were rejected")
    if last_day > 20:
        warnings.append(f"{last_day} submissions in the last 24 hours")
    return {"approved": approved, "rejected": rejected, "pending": counts.get("pending", 0), "last_24h": last_day, "warnings": warnings}


MAX_PENDING_PER_DAY = 50


@router.post("/records/{label_id}/review")
def review_record(label_id: str, payload: ReviewIn, user=Depends(require_roles(SUPER_ADMIN))):
    if payload.classification and payload.classification not in CLASSIFICATIONS:
        raise HTTPException(status_code=422, detail=f"Classification must be one of {CLASSIFICATIONS}")
    with connect() as db:
        ensure_schema(db)
        row = db.execute(f"SELECT * FROM address_labels WHERE id=? AND {CURRENT_LABEL}", (label_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="No reviewable record with this id")
        previous_status = row["review_status"]
        retracting = previous_status == "approved" and payload.decision == "reject"
        if previous_status != "pending" and not retracting:
            raise HTTPException(status_code=404, detail="No reviewable record with this id")
        if retracting and (not payload.comment.strip() or payload.classification is not None):
            raise HTTPException(status_code=422, detail="Withdrawing an approved label requires a reason and preserves its classification")
        status = "approved" if payload.decision == "approve" else "rejected"
        classification = payload.classification or row["classification"]
        update = db.execute(
            "UPDATE address_labels SET review_status=?, classification=?, reviewed_by=?, last_reviewed=? "
            f"WHERE id=? AND {CURRENT_LABEL} AND review_status=?",
            (status, classification, user["email"], now(), label_id, previous_status),
        )
        if update.rowcount != 1:
            raise HTTPException(status_code=409, detail="The record changed during review")
        if not db.execute("SELECT 1 FROM address_label_versions WHERE label_id=? LIMIT 1", (label_id,)).fetchone():
            # Legacy labels receive an explicitly dated baseline immediately before their first new revision.
            record_label_version(db, row, "legacy_baseline", user["email"])
        revised = db.execute("SELECT * FROM address_labels WHERE id=?", (label_id,)).fetchone()
        version = record_label_version(db, revised, f"review_{status}", user["email"])
        if status == "approved":  # S6.17: early warning once a reviewed label becomes active
            from app.intel.early_warning import on_label_active
            on_label_active(db, revised)
        if retracting:
            notify_label_consumers(db, label_id=label_id, label_version=version["version"],
                                   label_tenant_id=row["tenant_id"],
                                   previous_classification=row["classification"],
                                   current_classification=classification, created_at=version["recorded_at"])
        log_review(db, label_id, status, user["email"], payload.comment,
                   {"classification": classification, "previous_classification": row["classification"],
                    "previous_review_status": previous_status})
        audit.record(db, "label.reviewed", actor=user, target_type="label", target_id=label_id,
                     details={"decision": status, "classification": classification})
        return dict(db.execute("SELECT * FROM address_labels WHERE id=?", (label_id,)).fetchone())


@router.get("/records/{label_id}/history")
def record_history(label_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM address_labels WHERE id=?", (label_id,)).fetchone()
        if row is None or row["tenant_id"] not in (None, user.get("tenant_id", "default")) or (
                row["review_status"] != "approved" and user["role"] != SUPER_ADMIN and row["created_by"] != user["email"]):
            raise HTTPException(status_code=404, detail="Record not found")
        history = db.execute("SELECT action, actor, at, comment, details_json FROM label_reviews WHERE label_id=? ORDER BY id",
                             (label_id,)).fetchall()
        versions = db.execute("SELECT version, action, actor, recorded_at, previous_hash, snapshot_json, content_hash "
                              "FROM address_label_versions WHERE label_id=? ORDER BY version", (label_id,)).fetchall()
    snaps = [{**dict(v), "snapshot": json.loads(v["snapshot_json"])} for v in versions]
    # S7.22.04: how the record's confidence and classification changed over time, one row per change.
    conf, last = [], None
    for v in snaps:
        cur = (v["snapshot"].get("confidence"), v["snapshot"].get("classification"))
        if cur != last:
            conf.append({"version": v["version"], "recorded_at": v["recorded_at"], "actor": v["actor"], "action": v["action"],
                         "confidence": cur[0], "classification": cur[1]})
            last = cur
    return {"record": dict(row), "history": [{**dict(h), "details": json.loads(h["details_json"])} for h in history],
            "versions": snaps, "confidence_history": conf}


@router.get("/notifications")
def label_correction_notifications(limit: int = Query(default=50, ge=1, le=100), user=Depends(get_current_user)):
    """List only the signed-in user's notices for a reviewed label included in prior AMLPro output."""
    with connect() as db:
        ensure_correction_notice_schema(db)
        items = list_label_correction_notices(db, user=user, limit=limit)
    return {"items": items, "count": len(items),
            "interpretation": "A label appeared in previously generated output; this does not establish analyst reliance."}


@router.post("/notifications/{notice_id}/read")
def acknowledge_label_correction_notification(
    notice_id: str = Path(..., min_length=16, max_length=80), user=Depends(get_current_user)
):
    with connect() as db:
        ensure_correction_notice_schema(db)
        updated = mark_label_correction_notice_read(db, notice_id=notice_id, user=user)
    if not updated:
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"id": notice_id, "read": True}


@router.get("/{network}/{address}")
def get_labels(network: str, address: str, user=Depends(get_current_user)):
    with connect() as db:
        found = labels_for(db, network, [address], user.get("tenant_id", "default"))
    return {"network": network, "address": address, "labels": found.get(address, [])}


@router.get("")
def search_labels(q: str | None = Query(default=None, max_length=100), category: str | None = None,
                  limit: int = Query(default=100, ge=0, le=500), user=Depends(get_current_user)):
    """Labels, newest first. `limit=0` returns only the lists of classifications and categories, without reading any label."""
    exact = False
    clauses, params = [CURRENT_LABEL, "(tenant_id IS NULL OR tenant_id=?)"], [user.get("tenant_id", "default")]
    # Approved records for everyone; Investigators also see their own pending/rejected submissions.
    clauses.append("(review_status='approved' OR created_by=?)" if user["role"] != SUPER_ADMIN else "1=1")
    if user["role"] != SUPER_ADMIN:
        params.append(user["email"])
    # Owner decision 2026-12-19: the imported datasets (sanctions lists, GraphSense, BitcoinHeist and other shared labels) are not
    # browsable by Investigators. They see shared labels only for one exact address they look up; free-text search and listing
    # cover their own workspace's labels. The Super Admin can browse everything.
    if user["role"] != SUPER_ADMIN:
        exact = bool(q) and " " not in q.strip() and len(q.strip()) >= 25
        if exact:
            clauses.append("address IN (?,?)")
            params += [q.strip(), q.strip().lower()]
        else:
            clauses.append("tenant_id=?")
            params.append(user.get("tenant_id", "default"))
    if q and user["role"] == SUPER_ADMIN or (q and user["role"] != SUPER_ADMIN and not exact):
        clauses.append("(address LIKE ? OR label LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    if category:
        clauses.append("category=?")
        params.append(category)
    rows = []
    if limit:
        # The Super Admin reads across millions of imported rows: in insertion order SQLite can stop at the limit, while sorting by
        # time read the whole table (6 s in production). A workspace's own labels are few and have their own index.
        order = "rowid" if user["role"] == SUPER_ADMIN else "retrieved_at"
        with connect() as db:
            ensure_schema(db)
            rows = db.execute(f"SELECT * FROM address_labels WHERE {' AND '.join(clauses)} ORDER BY {order} DESC LIMIT ?",
                              (*params, limit)).fetchall()
    return {"items": [public_row(r) for r in rows], "classifications": CLASSIFICATIONS, "categories": CATEGORIES,
            "review_states": list(REVIEW_STATES)}


@router.post("", status_code=201)
def create_label(payload: LabelIn, user=Depends(get_current_user)):
    payload = _check(payload, user)
    # Investigators' sourced intelligence is a submission: it is not used for risk until the Super Admin approves it.
    pending = payload.classification != "USER-ADDED NOTE" and user["role"] != SUPER_ADMIN
    with connect() as db:
        if pending:
            ensure_schema(db)
            # S10.12: duplicate detection and a daily submission ceiling for moderated contributions.
            dup = db.execute(f"""SELECT id, review_status FROM address_labels WHERE network=? AND address=? AND category=? AND {CURRENT_LABEL}
                                AND origin='manual' AND review_status IN ('approved','pending') AND (tenant_id IS NULL OR tenant_id=?)""",
                             (payload.network, norm(payload.network, payload.address), payload.category,
                              user.get("tenant_id", "default"))).fetchone()
            if dup:
                raise HTTPException(status_code=409, detail={"code": "duplicate_submission", "duplicate_of": dup["id"],
                                                             "status": dup["review_status"],
                                                             "message": "This address already has a submitted label in this category. "
                                                                        "Add your evidence to the existing record or open a dispute instead."})
            since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
            if db.execute("SELECT COUNT(*) FROM address_labels WHERE created_by=? AND origin='manual' AND review_status='pending' "
                          "AND retrieved_at>=?", (user["email"], since)).fetchone()[0] >= MAX_PENDING_PER_DAY:
                raise HTTPException(status_code=429, detail=f"At most {MAX_PENDING_PER_DAY} submissions awaiting review per day")
        row = add_label(
            db, network=payload.network, address=payload.address, label=payload.label, category=payload.category,
            classification=payload.classification, source=payload.source or f"User note by {user['email']}",
            source_url=payload.source_url, publication_date=payload.publication_date, expires_at=payload.expires_at,
            evidence_reference=payload.evidence_reference, confidence=payload.confidence,
            created_by=user["email"], tenant_id=user.get("tenant_id", "default"),
            review_status="pending" if pending else "approved", entity=payload.entity,
            first_identified=payload.first_identified, effective_date=payload.effective_date,
            relationship=payload.relationship, analyst_notes=payload.analyst_notes)
        audit.record(db, "label.submitted" if pending else "label.created", actor=user, target_type="address",
                     target_id=f"{payload.network}:{row['address']}",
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
        db.execute("UPDATE address_labels SET active=0, last_reviewed=?, removal_date=? WHERE id=?", (now(), now(), label_id))
        if not db.execute("SELECT 1 FROM address_label_versions WHERE label_id=? LIMIT 1", (label_id,)).fetchone():
            record_label_version(db, row, "legacy_baseline", user["email"])
        revised = db.execute("SELECT * FROM address_labels WHERE id=?", (label_id,)).fetchone()
        record_label_version(db, revised, "removed", user["email"])
        log_review(db, label_id, "removed", user["email"])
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
                          confidence=payload.confidence, created_by=user["email"], tenant_id=None, origin="import", expires_at=payload.expires_at,
                          entity=payload.entity, first_identified=payload.first_identified,
                          effective_date=payload.effective_date, relationship=payload.relationship,
                          analyst_notes=payload.analyst_notes)
                imported += 1
            except Exception as exc:
                detail = getattr(exc, "detail", None) or str(exc)
                errors.append({"row": i, "error": str(detail)[:200]})
        audit.record(db, "label.imported", actor=user, details={"imported": imported, "errors": len(errors), "file": file.filename})
    return {"imported": imported, "errors": errors[:50]}


# Attribution correction reports are separate case records. They never silently
# overwrite the source label or change risk/screening output.
from typing import Literal as _DisputeLiteral
from datetime import datetime as _DisputeDateTime, timezone as _DisputeTimezone, timedelta as _DisputeTimedelta


class LabelDisputeIn(BaseModel):
    model_config = {"extra": "forbid"}
    report_type: _DisputeLiteral["incorrect_attribution", "outdated", "wrong_category", "other"]
    rationale: str = Field(min_length=10, max_length=4000)
    evidence_url: str = Field(default="", max_length=500)


class LabelDisputeReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    decision: _DisputeLiteral["start_review", "dismiss", "correction_required"]
    rationale: str = Field(min_length=10, max_length=2000)


class LabelDisputeAppealIn(BaseModel):
    model_config = {"extra": "forbid"}
    rationale: str = Field(min_length=10, max_length=4000)
    evidence_url: str = Field(default="", max_length=500)


class LabelDisputeAppealReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    decision: _DisputeLiteral["reopen_review", "dismiss"]
    rationale: str = Field(min_length=10, max_length=2000)


def _ensure_dispute_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS label_disputes (
        id TEXT PRIMARY KEY,
        label_id TEXT NOT NULL,
        tenant_id TEXT NOT NULL,
        reporter_user_id TEXT NOT NULL,
        reporter_email TEXT NOT NULL,
        report_type TEXT NOT NULL CHECK(report_type IN ('incorrect_attribution','outdated','wrong_category','other')),
        rationale TEXT NOT NULL,
        evidence_url TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'new'
            CHECK(status IN ('new','in_review','dismissed','correction_required')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        reviewed_by TEXT,
        reviewed_at TEXT,
        resolution_rationale TEXT NOT NULL DEFAULT ''
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_label_disputes_tenant ON label_disputes(tenant_id,status,created_at DESC)")
    db.execute("""CREATE TABLE IF NOT EXISTS label_dispute_events (
        id TEXT PRIMARY KEY, dispute_id TEXT NOT NULL, tenant_id TEXT NOT NULL,
        actor_user_id TEXT NOT NULL, actor_email TEXT NOT NULL, action TEXT NOT NULL,
        rationale TEXT NOT NULL, created_at TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_label_dispute_events ON label_dispute_events(tenant_id,dispute_id,created_at,id)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS label_dispute_events_no_update
                  BEFORE UPDATE ON label_dispute_events
                  BEGIN SELECT RAISE(ABORT, 'label dispute events are append-only'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS label_dispute_events_no_delete
                  BEFORE DELETE ON label_dispute_events
                  BEGIN SELECT RAISE(ABORT, 'label dispute events are append-only'); END""")
    db.execute("""CREATE TABLE IF NOT EXISTS label_dispute_appeals (
        id TEXT PRIMARY KEY, dispute_id TEXT NOT NULL UNIQUE, tenant_id TEXT NOT NULL,
        appellant_user_id TEXT NOT NULL, appellant_email TEXT NOT NULL,
        rationale TEXT NOT NULL, evidence_url TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_label_dispute_appeals_tenant ON label_dispute_appeals(tenant_id,created_at DESC)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS label_dispute_appeals_no_update
                  BEFORE UPDATE ON label_dispute_appeals
                  BEGIN SELECT RAISE(ABORT, 'label dispute appeals are append-only'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS label_dispute_appeals_no_delete
                  BEFORE DELETE ON label_dispute_appeals
                  BEGIN SELECT RAISE(ABORT, 'label dispute appeals are append-only'); END""")


def _visible_label(db, label_id: str, user: dict):
    tenant_id = user.get("tenant_id", "default")
    row = db.execute("SELECT * FROM address_labels WHERE id=? AND active=1", (label_id,)).fetchone()
    if (row is None or row["tenant_id"] not in (None, tenant_id) or
            (row["review_status"] != "approved" and user["role"] != SUPER_ADMIN
             and row["created_by"] != user["email"])):
        raise HTTPException(status_code=404, detail="Label not found")
    return row


def _dispute_event(db, dispute: dict, user: dict, action: str, rationale: str):
    event_id = str(uuid.uuid4())
    created_at = now()
    tenant_id = user.get("tenant_id", "default")
    db.execute("""INSERT INTO label_dispute_events
                  (id,dispute_id,tenant_id,actor_user_id,actor_email,action,rationale,created_at)
                  VALUES (?,?,?,?,?,?,?,?)""",
               (event_id, dispute["id"], tenant_id, str(user.get("id") or ""),
                str(user.get("email") or ""), action, rationale, created_at))
    audit.record(db, "label.dispute_" + action, actor=user, tenant_id=tenant_id,
                 target_type="label_dispute", target_id=dispute["id"],
                 details={"label_id": dispute["label_id"], "action": action, "rationale": rationale})
    return event_id, created_at


@router.post("/records/{label_id}/disputes", status_code=201)
def submit_label_dispute(label_id: str, payload: LabelDisputeIn, user=Depends(get_current_user)):
    if payload.evidence_url and not safe_source_url(payload.evidence_url):
        raise HTTPException(status_code=422, detail="Evidence URL must use http:// or https://")
    rationale = payload.rationale.strip()
    if len(rationale) < 10:
        raise HTTPException(status_code=422, detail="Please provide a specific correction rationale")
    tenant_id = str(user.get("tenant_id") or "default")
    cutoff = (_DisputeDateTime.now(_DisputeTimezone.utc) - _DisputeTimedelta(hours=24)).isoformat()
    dispute_id = str(uuid.uuid4())
    timestamp = now()
    with connect() as db:
        ensure_schema(db)
        _ensure_dispute_schema(db)
        db.execute("BEGIN IMMEDIATE")
        label = _visible_label(db, label_id, user)
        recent = db.execute("SELECT COUNT(*) FROM label_disputes WHERE tenant_id=? AND reporter_user_id=? AND created_at>=?",
                            (tenant_id, str(user.get("id") or ""), cutoff)).fetchone()[0]
        if recent >= 10:
            raise HTTPException(status_code=429, detail="Correction report limit reached; try again later")
        db.execute("""INSERT INTO label_disputes
                      (id,label_id,tenant_id,reporter_user_id,reporter_email,report_type,rationale,evidence_url,
                       status,created_at,updated_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                   (dispute_id, label_id, tenant_id, str(user.get("id") or ""),
                    str(user.get("email") or ""), payload.report_type, rationale,
                    payload.evidence_url, "new", timestamp, timestamp))
        dispute = {"id": dispute_id, "label_id": label_id}
        _dispute_event(db, dispute, user, "submitted", rationale)
    return {"id": dispute_id, "label_id": label_id, "network": label["network"],
            "address": label["address"], "status": "new", "created_at": timestamp,
            "message": "Correction report recorded for human review; the current label and risk output were not changed."}


@router.get("/disputes")
def list_label_disputes(status: _DisputeLiteral["new", "in_review", "dismissed", "correction_required"] | None = None,
                        limit: int = Query(default=100, ge=1, le=300),
                        user=Depends(get_current_user)):
    tenant_id = str(user.get("tenant_id") or "default")
    with connect() as db:
        ensure_schema(db)
        _ensure_dispute_schema(db)
        clauses, params = ["tenant_id=?"], [tenant_id]
        if user["role"] != SUPER_ADMIN:
            clauses.append("reporter_user_id=?")
            params.append(str(user.get("id") or ""))
        if status:
            clauses.append("status=?")
            params.append(status)
        rows = db.execute("SELECT * FROM label_disputes WHERE " + " AND ".join(clauses) +
                          " ORDER BY created_at DESC,id DESC LIMIT ?", (*params, limit)).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.post("/disputes/{dispute_id}/review")
def review_label_dispute(dispute_id: str, payload: LabelDisputeReviewIn,
                         user=Depends(require_roles(SUPER_ADMIN))):
    tenant_id = str(user.get("tenant_id") or "default")
    rationale = payload.rationale.strip()
    if len(rationale) < 10:
        raise HTTPException(status_code=422, detail="A specific review rationale is required")
    with connect() as db:
        ensure_schema(db)
        _ensure_dispute_schema(db)
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM label_disputes WHERE id=? AND tenant_id=?",
                         (dispute_id, tenant_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Correction report not found")
        if row["status"] in ("dismissed", "correction_required"):
            raise HTTPException(status_code=409, detail="Correction report is already resolved")
        if payload.decision == "start_review" and row["status"] != "new":
            raise HTTPException(status_code=409, detail="Correction report is already under review")
        new_status = {"start_review": "in_review", "dismiss": "dismissed",
                      "correction_required": "correction_required"}[payload.decision]
        reviewed_at = now()
        db.execute("""UPDATE label_disputes SET status=?,updated_at=?,reviewed_by=?,reviewed_at=?,
                      resolution_rationale=? WHERE id=? AND tenant_id=?""",
                   (new_status, reviewed_at, user.get("email", ""), reviewed_at, rationale,
                    dispute_id, tenant_id))
        _dispute_event(db, {"id": dispute_id, "label_id": row["label_id"]},
                       user, payload.decision, rationale)
        result = dict(db.execute("SELECT * FROM label_disputes WHERE id=?", (dispute_id,)).fetchone())
    result["label_changed"] = False
    result["notice"] = ("The correction workflow records review only; apply any verified label correction through the "
                        "existing label review process. No label or risk output was changed.")
    return result


@router.get("/disputes/{dispute_id}/events")
def label_dispute_history(dispute_id: str, user=Depends(get_current_user)):
    tenant_id = str(user.get("tenant_id") or "default")
    with connect() as db:
        ensure_schema(db)
        _ensure_dispute_schema(db)
        clauses = ["id=?", "tenant_id=?"]
        params = [dispute_id, tenant_id]
        if user["role"] != SUPER_ADMIN:
            clauses.append("reporter_user_id=?")
            params.append(str(user.get("id") or ""))
        row = db.execute("SELECT * FROM label_disputes WHERE " + " AND ".join(clauses), params).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Correction report not found")
        events = db.execute("""SELECT action,rationale,actor_email,created_at FROM label_dispute_events
                               WHERE dispute_id=? AND tenant_id=? ORDER BY created_at,rowid""",
                            (dispute_id, tenant_id)).fetchall()
    return {"dispute": dict(row), "events": [dict(event) for event in events],
            "label_changed": False}


@router.post("/disputes/{dispute_id}/appeals", status_code=201)
def submit_label_dispute_appeal(dispute_id: str, payload: LabelDisputeAppealIn,
                                user=Depends(get_current_user)):
    if payload.evidence_url and not safe_source_url(payload.evidence_url):
        raise HTTPException(status_code=422, detail="Evidence URL must use http:// or https://")
    rationale = payload.rationale.strip()
    if len(rationale) < 10:
        raise HTTPException(status_code=422, detail="Please provide a specific appeal rationale")
    tenant_id = str(user.get("tenant_id") or "default")
    user_id = str(user.get("id") or "")
    appeal_id, timestamp = str(uuid.uuid4()), now()
    with connect() as db:
        ensure_schema(db)
        _ensure_dispute_schema(db)
        db.execute("BEGIN IMMEDIATE")
        dispute = db.execute("SELECT * FROM label_disputes WHERE id=? AND tenant_id=?",
                             (dispute_id, tenant_id)).fetchone()
        if dispute is None or dispute["reporter_user_id"] != user_id:
            raise HTTPException(status_code=404, detail="Correction report not found")
        if dispute["status"] not in ("dismissed", "correction_required"):
            raise HTTPException(status_code=409, detail="Only a resolved correction report can be appealed")
        if db.execute("SELECT 1 FROM label_dispute_appeals WHERE dispute_id=?", (dispute_id,)).fetchone():
            raise HTTPException(status_code=409, detail="An appeal has already been submitted for this report")
        db.execute("""INSERT INTO label_dispute_appeals
                      (id,dispute_id,tenant_id,appellant_user_id,appellant_email,rationale,evidence_url,created_at)
                      VALUES (?,?,?,?,?,?,?,?)""",
                   (appeal_id, dispute_id, tenant_id, user_id, str(user.get("email") or ""),
                    rationale, payload.evidence_url, timestamp))
        _dispute_event(db, {"id": dispute_id, "label_id": dispute["label_id"]},
                       user, "appeal_submitted", rationale)
    return {"id": appeal_id, "dispute_id": dispute_id, "status": "pending_review",
            "created_at": timestamp, "label_changed": False,
            "message": "Appeal recorded for independent human review; the source label and risk output were not changed."}


@router.get("/disputes/{dispute_id}/appeals")
def list_label_dispute_appeals(dispute_id: str, user=Depends(get_current_user)):
    tenant_id = str(user.get("tenant_id") or "default")
    with connect() as db:
        ensure_schema(db)
        _ensure_dispute_schema(db)
        dispute = db.execute("SELECT * FROM label_disputes WHERE id=? AND tenant_id=?",
                             (dispute_id, tenant_id)).fetchone()
        if dispute is None or (user["role"] != SUPER_ADMIN and dispute["reporter_user_id"] != str(user.get("id") or "")):
            raise HTTPException(status_code=404, detail="Correction report not found")
        appeal = db.execute("SELECT * FROM label_dispute_appeals WHERE dispute_id=? AND tenant_id=?",
                            (dispute_id, tenant_id)).fetchone()
        events = db.execute("""SELECT action,rationale,actor_email,created_at FROM label_dispute_events
                               WHERE dispute_id=? AND tenant_id=? AND action IN
                               ('appeal_submitted','appeal_reopen_review','appeal_dismiss') ORDER BY rowid""",
                            (dispute_id, tenant_id)).fetchall()
    if appeal is None:
        return {"appeal": None, "events": [], "label_changed": False}
    terminal = next((event["action"] for event in reversed(events)
                     if event["action"] in ("appeal_reopen_review", "appeal_dismiss")), None)
    status = {"appeal_reopen_review": "reopened_for_review", "appeal_dismiss": "dismissed"}.get(terminal)
    return {"appeal": dict(appeal), "status": "pending_review" if status is None else status,
            "events": [dict(event) for event in events], "label_changed": False}


@router.post("/disputes/{dispute_id}/appeals/review")
def review_label_dispute_appeal(dispute_id: str, payload: LabelDisputeAppealReviewIn,
                                user=Depends(require_roles(SUPER_ADMIN))):
    tenant_id = str(user.get("tenant_id") or "default")
    rationale = payload.rationale.strip()
    if len(rationale) < 10:
        raise HTTPException(status_code=422, detail="A specific appeal review rationale is required")
    with connect() as db:
        ensure_schema(db)
        _ensure_dispute_schema(db)
        db.execute("BEGIN IMMEDIATE")
        dispute = db.execute("SELECT * FROM label_disputes WHERE id=? AND tenant_id=?",
                             (dispute_id, tenant_id)).fetchone()
        appeal = db.execute("SELECT * FROM label_dispute_appeals WHERE dispute_id=? AND tenant_id=?",
                            (dispute_id, tenant_id)).fetchone()
        if dispute is None or appeal is None:
            raise HTTPException(status_code=404, detail="Appeal not found")
        terminal = db.execute("""SELECT action FROM label_dispute_events WHERE dispute_id=? AND tenant_id=?
                                  AND action IN ('appeal_reopen_review','appeal_dismiss') ORDER BY rowid DESC LIMIT 1""",
                              (dispute_id, tenant_id)).fetchone()
        if terminal:
            raise HTTPException(status_code=409, detail="Appeal has already been reviewed")
        action = "appeal_" + payload.decision
        _dispute_event(db, {"id": dispute_id, "label_id": dispute["label_id"]}, user, action, rationale)
    result_status = "reopened_for_review" if payload.decision == "reopen_review" else "dismissed"
    return {"dispute_id": dispute_id, "appeal_id": appeal["id"], "status": result_status,
            "label_changed": False,
            "notice": ("Appeal disposition is recorded; the correction report must be reviewed separately. "
                       "Source labels and risk outputs are unchanged.")}
