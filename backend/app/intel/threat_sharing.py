"""Threat sharing in STIX 2.1 with approved sharing groups (roadmap S10.13, S10.13.01).

Export: a STIX 2.1 bundle of the workspace's OWN reviewed indicators only (its approved, sourced labels and its
risk-tier entries). Imported third-party datasets (OFAC, UK list, BitcoinHeist, GraphSense and others) and private
user notes are never exported, so no licence or confidentiality is passed on. Every export names an approved sharing
group, carries a TLP marking no wider than that group allows, and is audited. AMLPro does not send the file anywhere;
the investigator downloads it.

Import: STIX indicators in the same wallet pattern become pending submissions, classified UNVERIFIED, that do nothing
until the Super Admin reviews them. Nothing in a received bundle is trusted automatically.
"""
import json
import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app import audit, release_gate
from app.auth import get_current_user, require_roles
from app.entitlements import download_user
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel import risk_tiers
from app.intel.labels import CURRENT_LABEL, CATEGORIES, add_label, ensure_schema as labels_schema
from app.roles import SUPER_ADMIN

# STIX 2.1 TLP 1.0 marking definitions (fixed identifiers defined in the STIX 2.1 specification).
TLP = {"clear": "marking-definition--613f2e26-407d-48c7-9eca-b8e91df99dc9",
       "green": "marking-definition--34098fce-860f-48ae-8e50-ebd3cc5e41da",
       "amber": "marking-definition--f88d31f6-486f-44da-b317-01333bde0b82",
       "red": "marking-definition--5e57c739-391a-4eb3-b6be-7d15ca92d5ed"}
TLP_ORDER = list(TLP)
PATTERN = re.compile(r"^\[x-crypto-wallet:address = '([^'\\]{2,130})' AND x-crypto-wallet:network = '([a-z0-9-]{2,40})'\]$")
MAX_IMPORT = 500
router = APIRouter(prefix="/api/v1/intel/sharing", tags=["Intelligence"])


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS sharing_groups (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
                  max_tlp TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1)""")


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def pattern(network: str, address: str) -> str:
    return f"[x-crypto-wallet:address = '{address}' AND x-crypto-wallet:network = '{network}']"


def build_bundle(db, tenant: str, workspace_name: str, tlp: str, group: dict) -> dict:
    labels_schema(db)
    risk_tiers.ensure_schema(db)
    ts, ident = _now(), f"identity--{uuid.uuid5(uuid.NAMESPACE_URL, 'amlpro-workspace:' + tenant)}"
    objects = [{"type": "identity", "spec_version": "2.1", "id": ident, "created": ts, "modified": ts,
                "name": workspace_name, "identity_class": "organization"}]
    common = {"spec_version": "2.1", "created_by_ref": ident, "object_marking_refs": [TLP[tlp]], "pattern_type": "stix"}
    rows = db.execute(f"""SELECT * FROM address_labels WHERE {CURRENT_LABEL} AND origin='manual' AND review_status='approved' AND tenant_id=?
                         AND classification<>'USER-ADDED NOTE' ORDER BY retrieved_at LIMIT 5000""", (tenant,)).fetchall()
    for r in rows:
        objects.append({"type": "indicator", "id": f"indicator--{uuid.uuid5(uuid.NAMESPACE_URL, 'amlpro-label:' + r['id'])}",
                        "created": ts, "modified": ts, "valid_from": ts, "name": r["label"], "indicator_types": ["malicious-activity"]
                        if r["category"] not in ("exchange", "bridge", "defi", "custodian", "merchant", "other") else ["attribution"],
                        "pattern": pattern(r["network"], r["address"]), "confidence": {"high": 85, "medium": 60}.get(r["confidence"], 30),
                        "x_amlpro_category": r["category"], "x_amlpro_classification": r["classification"], **common})
        if r["expires_at"]:
            objects[-1]["valid_until"] = r["expires_at"].replace("+00:00", "Z")
    for t in db.execute("SELECT * FROM risk_tier_entries WHERE active=1 AND tenant_id=? LIMIT 5000", (tenant,)).fetchall():
        objects.append({"type": "indicator", "id": f"indicator--{uuid.uuid5(uuid.NAMESPACE_URL, 'amlpro-tier:' + t['id'])}",
                        "created": ts, "modified": ts, "valid_from": ts, "name": f"Workspace risk tier: {t['tier']}",
                        "indicator_types": ["anomalous-activity"], "pattern": pattern(t["network"], t["address"]),
                        "x_amlpro_tier": t["tier"], **common})
    return {"type": "bundle", "id": f"bundle--{uuid.uuid4()}", "objects": objects,
            "x_amlpro_sharing_group": group["name"], "x_amlpro_note":
            "Workspace's own reviewed indicators. Investigative leads, not proof. Wallet pattern uses the x-crypto-wallet custom object."}


class GroupIn(BaseModel):
    model_config = {"extra": "forbid"}
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=5, max_length=500)
    max_tlp: str


class ExportIn(BaseModel):
    model_config = {"extra": "forbid"}
    group_id: str
    tlp: str


@router.get("/groups")
def list_groups(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT id, name, description, max_tlp, created_at FROM sharing_groups WHERE active=1 ORDER BY name").fetchall()
    return {"groups": [dict(r) for r in rows], "tlp": TLP_ORDER}


@router.post("/groups", status_code=201)
def create_group(payload: GroupIn, user=Depends(require_roles(SUPER_ADMIN))):
    if payload.max_tlp not in TLP:
        raise HTTPException(status_code=400, detail=f"max_tlp must be one of: {', '.join(TLP_ORDER)}")
    row = {"id": str(uuid.uuid4()), "name": payload.name.strip(), "description": payload.description.strip(), "max_tlp": payload.max_tlp,
           "created_by": user["email"], "created_at": _now()}
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO sharing_groups (id, name, description, max_tlp, created_by, created_at) "
                   "VALUES (:id,:name,:description,:max_tlp,:created_by,:created_at)", row)
        audit.record(db, "sharing_group.created", actor=user, target_type="sharing_group", target_id=row["id"], details={"max_tlp": row["max_tlp"]})
    return row


@router.post("/export")
def export_bundle(payload: ExportIn, user=Depends(download_user)):
    if payload.tlp not in TLP:
        raise HTTPException(status_code=400, detail=f"tlp must be one of: {', '.join(TLP_ORDER)}")
    tenant = user.get("tenant_id", "default")
    with connect() as db:
        ensure_schema(db)
        g = db.execute("SELECT * FROM sharing_groups WHERE id=? AND active=1", (payload.group_id,)).fetchone()
        if g is None:
            raise HTTPException(status_code=404, detail="Sharing group not found. The Super Admin approves sharing groups first.")
        if TLP_ORDER.index(payload.tlp) < TLP_ORDER.index(g["max_tlp"]):
            raise HTTPException(status_code=400, detail=f"This group accepts TLP:{g['max_tlp'].upper()} or stricter only")
        bundle = build_bundle(db, tenant, f"AMLPro workspace {tenant}", payload.tlp, dict(g))
        stable = [{k: v for k, v in o.items() if k not in ("created", "modified", "valid_from")} for o in bundle["objects"]]
        release_gate.gate(db, user, "sharing_bundle", g["id"], {"group": g["name"], "tlp": payload.tlp, "objects": stable}, title=f"{g['name']}, TLP:{payload.tlp.upper()}")
        audit.record(db, "sharing.exported", actor=user, target_type="sharing_group", target_id=g["id"],
                     details={"tlp": payload.tlp, "indicators": len(bundle["objects"]) - 1})
    return bundle


@router.post("/import", status_code=201)
async def import_bundle(file: UploadFile = File(...), user=Depends(get_current_user)):
    raw = await file.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Bundle too large (2 MB max)")
    try:
        bundle = json.loads(raw.decode("utf-8-sig"))
        assert isinstance(bundle, dict) and bundle.get("type") == "bundle" and isinstance(bundle.get("objects"), list)
    except Exception:
        raise HTTPException(status_code=400, detail="Not a STIX 2.1 bundle")
    names = {o.get("id"): str(o.get("name") or "")[:120] for o in bundle["objects"] if isinstance(o, dict) and o.get("type") == "identity"}
    created, skipped = 0, []
    with connect() as db:
        for o in bundle["objects"][:5000]:
            if not isinstance(o, dict) or o.get("type") != "indicator":
                continue
            m = PATTERN.match(str(o.get("pattern") or ""))
            if not m or m.group(2) not in ORDER:
                skipped.append({"id": str(o.get("id"))[:80], "reason": "unsupported pattern or network"})
                continue
            if created >= MAX_IMPORT:
                skipped.append({"id": str(o.get("id"))[:80], "reason": f"over {MAX_IMPORT} per import"})
                continue
            try:
                validate(m.group(2), m.group(1))
            except InvalidAddress:
                skipped.append({"id": str(o.get("id"))[:80], "reason": "invalid address"})
                continue
            expiry = None
            if "valid_until" in o:
                try:
                    expiry = datetime.fromisoformat(o["valid_until"])
                    if expiry.utcoffset() is None:
                        raise ValueError
                    expiry = expiry.astimezone(timezone.utc)
                except (TypeError, ValueError, OverflowError):
                    skipped.append({"id": str(o.get("id"))[:80], "reason": "invalid valid_until"})
                    continue
                if expiry <= datetime.now(timezone.utc):
                    skipped.append({"id": str(o.get("id"))[:80], "reason": "expired indicator"})
                    continue
            cat = o.get("x_amlpro_category") if o.get("x_amlpro_category") in CATEGORIES else "other"
            source = "STIX import: " + (names.get(o.get("created_by_ref")) or "unnamed producer")
            add_label(db, network=m.group(2), address=m.group(1), label=str(o.get("name") or "Shared indicator")[:200], category=cat,
                      classification="UNVERIFIED", source=source, evidence_reference=str(o.get("id"))[:200], confidence="low",
                      created_by=user["email"], tenant_id=user.get("tenant_id", "default"), origin="stix-import", review_status="pending",
                      expires_at=expiry)
            created += 1
        audit.record(db, "sharing.imported", actor=user, details={"pending": created, "skipped": len(skipped), "file": file.filename})
    return {"pending_review": created, "skipped": skipped[:50],
            "note": "Imported indicators wait for Super Admin review and do not affect any result until approved."}
