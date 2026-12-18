"""Custom risk-tier address lists per workspace (roadmap S7.16.04).

A workspace keeps its own list of addresses it treats as higher risk (for example from its own cases or a
regulator's private notice), each with a tier and a reason. Entries are private to the workspace, every change is
audited, and a tier can only raise attention: there is no "low" or "trusted" tier, so a list can never lower a
sanctions result, a label or a risk score. Tiers are the workspace's own policy, not attribution.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel.labels import norm

TIERS = ("watch", "elevated", "high", "block-review")
MAX_ENTRIES = 5000
router = APIRouter(prefix="/api/v1/intel/risk-tiers", tags=["Intelligence"])


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS risk_tier_entries (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, network TEXT NOT NULL,
                  address TEXT NOT NULL, tier TEXT NOT NULL, reason TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                  active INTEGER NOT NULL DEFAULT 1)""")
    db.execute("CREATE INDEX IF NOT EXISTS ix_risk_tier_addr ON risk_tier_entries(tenant_id, network, address, active)")


def tiers_for(db, tenant: str, network: str, addresses: list[str]) -> dict[str, dict]:
    ensure_schema(db)
    keys = {norm(network, a): a for a in addresses if a}
    if not keys:
        return {}
    marks = ",".join("?" for _ in keys)
    rows = db.execute(f"SELECT * FROM risk_tier_entries WHERE active=1 AND tenant_id=? AND network=? AND address IN ({marks})",
                      (tenant, network, *keys)).fetchall()
    out: dict[str, dict] = {}
    for r in rows:
        cur = out.get(keys[r["address"]])
        if cur is None or TIERS.index(r["tier"]) > TIERS.index(cur["tier"]):
            out[keys[r["address"]]] = {"tier": r["tier"], "reason": r["reason"], "id": r["id"]}
    return out


class TierIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(max_length=40)
    address: str = Field(max_length=130)
    tier: str
    reason: str = Field(min_length=5, max_length=500)


def _tenant(user):
    return user.get("tenant_id", "default")


@router.get("")
def list_entries(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT id, network, address, tier, reason, created_by, created_at FROM risk_tier_entries "
                          "WHERE active=1 AND tenant_id=? ORDER BY created_at DESC LIMIT 1000", (_tenant(user),)).fetchall()
    return {"tiers": list(TIERS), "entries": [dict(r) for r in rows],
            "note": "Your workspace's own policy list. Tiers only raise attention; they never lower a result."}


@router.post("", status_code=201)
def add_entry(payload: TierIn, user=Depends(get_current_user)):
    if payload.network not in ORDER:
        raise HTTPException(status_code=400, detail="Unsupported network")
    if payload.tier not in TIERS:
        raise HTTPException(status_code=400, detail=f"Tier must be one of: {', '.join(TIERS)}")
    try:
        address = validate(payload.network, payload.address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    with connect() as db:
        ensure_schema(db)
        if db.execute("SELECT COUNT(*) FROM risk_tier_entries WHERE active=1 AND tenant_id=?", (_tenant(user),)).fetchone()[0] >= MAX_ENTRIES:
            raise HTTPException(status_code=429, detail=f"At most {MAX_ENTRIES} entries per workspace")
        row = {"id": str(uuid.uuid4()), "tenant_id": _tenant(user), "network": payload.network, "address": norm(payload.network, address),
               "tier": payload.tier, "reason": payload.reason.strip(), "created_by": user["email"],
               "created_at": datetime.now(timezone.utc).isoformat()}
        db.execute("UPDATE risk_tier_entries SET active=0 WHERE active=1 AND tenant_id=? AND network=? AND address=?",
                   (row["tenant_id"], row["network"], row["address"]))
        db.execute("INSERT INTO risk_tier_entries (id, tenant_id, network, address, tier, reason, created_by, created_at) "
                   "VALUES (:id,:tenant_id,:network,:address,:tier,:reason,:created_by,:created_at)", row)
        audit.record(db, "risk_tier.set", actor=user, target_type="address", target_id=f"{row['network']}:{row['address']}",
                     details={"tier": row["tier"]})
    return {k: v for k, v in row.items() if k != "tenant_id"}


@router.delete("/{entry_id}")
def remove_entry(entry_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        r = db.execute("SELECT * FROM risk_tier_entries WHERE id=? AND active=1 AND tenant_id=?", (entry_id, _tenant(user))).fetchone()
        if r is None:
            raise HTTPException(status_code=404, detail="Entry not found")
        db.execute("UPDATE risk_tier_entries SET active=0 WHERE id=?", (entry_id,))
        audit.record(db, "risk_tier.removed", actor=user, target_type="address", target_id=f"{r['network']}:{r['address']}",
                     details={"tier": r["tier"]})
    return {"status": "removed"}
