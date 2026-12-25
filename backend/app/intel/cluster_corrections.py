"""Corrections that a person makes to a Bitcoin address group, kept as versions (roadmap S3.16).

A correction says that one transaction must not join addresses (exclude), or takes that back (restore). Nothing is changed or deleted: each one
is a new version with its reason and author, and the group can be shown as it was after any version. Corrections belong to one workspace and one
start address. They can only take links away. A transaction that the CoinJoin rule left out stays out.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.validation import InvalidAddress, validate
from app.db import connect

router = APIRouter(prefix="/intel/clusters", tags=["Investigation intelligence"])
MAX_CORRECTIONS = 500
SERVICE = {"exchange", "custodian", "payment_processor", "mixer", "service", "gambling", "mining_pool"}


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS cluster_corrections (tenant_id TEXT NOT NULL, network TEXT NOT NULL, seed TEXT NOT NULL, version INTEGER NOT NULL, tx_hash TEXT NOT NULL,
                  action TEXT NOT NULL CHECK(action IN ('exclude','restore')), reason TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
                  PRIMARY KEY (tenant_id, network, seed, version))""")
    for op in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS cluster_corrections_no_{op.lower()} BEFORE {op} ON cluster_corrections
                       BEGIN SELECT RAISE(ABORT, 'corrections are append-only'); END""")


def _load(db, tenant: str, network: str, seed: str) -> list[dict]:
    ensure_schema(db)
    return [dict(r) for r in db.execute("SELECT version, tx_hash, action, reason, created_by, created_at FROM cluster_corrections WHERE tenant_id=? AND network=? AND seed=? ORDER BY version",
                                        (tenant, network, seed))]


def load(tenant: str, network: str, seed: str) -> list[dict]:
    if network != "bitcoin":
        return []
    with connect() as db:
        return _load(db, tenant, network, seed)


def excluded(corrections: list[dict]) -> set[str]:
    out = set()
    for c in corrections:
        (out.add if c["action"] == "exclude" else out.discard)(c["tx_hash"])
    return out


def describe(result: dict, saved: list[dict], tenant: str) -> None:
    """Add who corrected what, and labels that speak against one group: different names, or a service that spends for many customers."""
    from app.intel.labels import labels_for
    profile = result["entity_profile"]
    authors = {c["version"]: c for c in saved}
    profile["corrections"] = [{**c, **{k: authors[c["version"]][k] for k in ("created_by", "created_at")}} for c in profile["corrections"]]
    profile["latest_version"] = len(saved)
    profile["excluded_transactions"] = sorted(excluded(profile["corrections"]))
    members = [result["address"], *(c["address"] for c in result["candidates"])]
    with connect() as db:
        found = labels_for(db, result["network"], members, tenant)
    named = {a: [{k: x.get(k) for k in ("label", "category", "classification", "source")} for x in found.get(a, [])] for a in members}
    names = sorted({str(x["label"]) for xs in named.values() for x in xs})
    notes = []
    if len(names) > 1:
        notes.append("Members carry different labels: " + ", ".join(names[:10]) + ". That can speak against one group; check the labels and the transactions.")
    if any(x["category"] in SERVICE for xs in named.values() for x in xs):
        notes.append("A member is labelled as a service. Services spend for many customers at once, so their co-spending says little about any one customer.")
    profile["member_labels"] = {a: xs for a, xs in named.items() if xs}
    profile["label_warnings"] = notes


class CorrectionIn(BaseModel):
    model_config = {"extra": "forbid"}
    tx_hash: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    action: str = Field(pattern="^(exclude|restore)$")
    reason: str = Field(min_length=5, max_length=500)
    after_version: int = Field(ge=0, le=MAX_CORRECTIONS)


@router.post("/{network}/{address}/corrections", status_code=201)
def add_correction(payload: CorrectionIn, network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"), address: str = Path(min_length=2, max_length=130), user=Depends(get_current_user)):
    if network != "bitcoin":
        raise HTTPException(status_code=422, detail="Corrections are kept for Bitcoin address groups")
    try:
        seed = validate(network, address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    reason, tx, tenant = " ".join(payload.reason.split()), payload.tx_hash.lower(), user.get("tenant_id", "default")
    if len(reason) < 5:
        raise HTTPException(status_code=422, detail="Give a reason of at least 5 characters")
    with connect() as db:
        ensure_schema(db)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        saved = _load(db, tenant, network, seed)
        if len(saved) != payload.after_version:
            raise HTTPException(status_code=409, detail="Someone corrected this group in the meantime. Read it again first")
        if len(saved) >= MAX_CORRECTIONS:
            raise HTTPException(status_code=429, detail=f"At most {MAX_CORRECTIONS} corrections per group")
        if (tx in excluded(saved)) == (payload.action == "exclude"):
            raise HTTPException(status_code=409, detail="This transaction is already left out" if payload.action == "exclude" else "No person left this transaction out")
        row = {"version": len(saved) + 1, "tx_hash": tx, "action": payload.action, "reason": reason, "created_by": user["email"], "created_at": datetime.now(timezone.utc).isoformat()}
        db.execute("INSERT INTO cluster_corrections VALUES (?,?,?,?,?,?,?,?,?)", (tenant, network, seed, row["version"], tx, row["action"], reason, row["created_by"], row["created_at"]))
        audit.record(db, "cluster.corrected", actor=user, target_type="address_group", target_id=f"{network}:{seed}", tenant_id=tenant,
                     details={k: row[k] for k in ("version", "tx_hash", "action")})
    return row
