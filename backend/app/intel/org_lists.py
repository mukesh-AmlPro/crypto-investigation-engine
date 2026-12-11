"""Organisation blacklist and whitelist.

A Super Admin keeps two address lists for the tenant. Screening uses them:
* an address on the blacklist is at least "Suspicious / Under Review", with the list reason shown;
* a counterparty on the blacklist is reported as a blacklist interaction (also "Suspicious / Under Review");
* the whitelist is informational only: it never hides a sanctions match or a verified illicit label.
The lists are the organisation's own decisions, not intelligence, and are labelled that way everywhere.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_roles
from app.chains.base import now_iso
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel.labels import norm
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/org-lists", tags=["Organisation lists"])
LISTS = ("blacklist", "whitelist")
MAX_BULK = 500


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS org_lists (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, list TEXT NOT NULL CHECK(list IN ('blacklist','whitelist')),
        network TEXT NOT NULL, address TEXT NOT NULL, address_key TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '',
        added_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(tenant_id, network, address_key))""")


def lookup(db, tenant_id: str, network: str, addresses: list[str]) -> dict[str, dict]:
    """address (as given) -> {list, reason, added_by, created_at} for addresses on either list."""
    ensure_schema(db)
    keys = {norm(network, a): a for a in addresses if a}
    if not keys:
        return {}
    out = {}
    marks = ",".join("?" * len(keys))
    for r in db.execute(f"""SELECT list, address_key, reason, added_by, created_at FROM org_lists
                           WHERE tenant_id=? AND network=? AND address_key IN ({marks})""",
                        (tenant_id, network, *keys)).fetchall():
        out[keys[r["address_key"]]] = {"list": r["list"], "reason": r["reason"], "added_by": r["added_by"],
                                       "created_at": r["created_at"], "source": "Organisation list"}
    return out


def _clean(network: str, address: str) -> str:
    try:
        return validate(network, address.strip())
    except InvalidAddress as exc:
        raise ValueError(str(exc) or "Invalid address")


def _insert(db, user, list_name: str, network: str, address: str, reason: str) -> dict:
    address = _clean(network, address)
    row = {"id": str(uuid.uuid4()), "tenant_id": user.get("tenant_id", "default"), "list": list_name, "network": network,
           "address": address, "address_key": norm(network, address), "reason": (reason or "").strip()[:300],
           "added_by": user["email"], "created_at": now_iso()}
    db.execute("""INSERT INTO org_lists (id,tenant_id,list,network,address,address_key,reason,added_by,created_at)
                  VALUES (:id,:tenant_id,:list,:network,:address,:address_key,:reason,:added_by,:created_at)
                  ON CONFLICT(tenant_id, network, address_key) DO UPDATE SET list=excluded.list, reason=excluded.reason,
                  added_by=excluded.added_by, created_at=excluded.created_at""", row)
    return row


class EntryIn(BaseModel):
    model_config = {"extra": "forbid"}
    list: str = Field(pattern="^(blacklist|whitelist)$")
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(min_length=2, max_length=130)
    reason: str = Field(default="", max_length=300)


class BulkIn(BaseModel):
    model_config = {"extra": "forbid"}
    list: str = Field(pattern="^(blacklist|whitelist)$")
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    text: str = Field(min_length=2, max_length=100_000)


def _public(r) -> dict:
    return {k: r[k] for k in ("id", "list", "network", "address", "reason", "added_by", "created_at")}


@router.get("")
def list_entries(list: str | None = Query(default=None, pattern="^(blacklist|whitelist)$"),
                 network: str | None = Query(default=None, max_length=40), q: str | None = Query(default=None, max_length=130),
                 limit: int = Query(default=200, ge=1, le=1000), user=Depends(get_current_user)):
    where, params = ["tenant_id=?"], [user.get("tenant_id", "default")]
    if list:
        where.append("list=?"); params.append(list)
    if network:
        where.append("network=?"); params.append(network)
    if q:
        where.append("(address LIKE ? OR reason LIKE ?)"); params += [f"%{q.strip()}%"] * 2
    with connect() as db:
        ensure_schema(db)
        rows = db.execute(f"SELECT * FROM org_lists WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ?",
                          (*params, limit)).fetchall()
        counts = dict(db.execute("SELECT list, COUNT(*) FROM org_lists WHERE tenant_id=? GROUP BY list",
                                 (user.get("tenant_id", "default"),)).fetchall())
    return {"items": [_public(r) for r in rows], "counts": {k: counts.get(k, 0) for k in LISTS},
            "can_edit": user.get("role") == SUPER_ADMIN,
            "note": "Your organisation's own decisions, not intelligence. The whitelist never hides a sanctions match."}


@router.post("", status_code=201)
def add_entry(payload: EntryIn, user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        ensure_schema(db)
        try:
            row = _insert(db, user, payload.list, payload.network, payload.address, payload.reason)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        audit.record(db, "org_list.added", actor=user, target_type="address", target_id=f"{payload.network}:{row['address']}",
                     details={"list": payload.list})
        saved = db.execute("SELECT * FROM org_lists WHERE tenant_id=? AND network=? AND address_key=?",
                           (row["tenant_id"], row["network"], row["address_key"])).fetchone()
    return _public(saved)


@router.post("/bulk")
def add_bulk(payload: BulkIn, user=Depends(require_roles(SUPER_ADMIN))):
    """One address per line, optionally followed by a comma and a reason."""
    lines = [ln.strip() for ln in payload.text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if len(lines) > MAX_BULK:
        raise HTTPException(status_code=422, detail=f"At most {MAX_BULK} addresses per upload")
    added, invalid = 0, []
    with connect() as db:
        ensure_schema(db)
        for ln in lines:
            address, _, reason = ln.partition(",")
            try:
                _insert(db, user, payload.list, payload.network, address, reason)
                added += 1
            except ValueError:
                invalid.append(address.strip()[:130])
        audit.record(db, "org_list.bulk_added", actor=user, target_type="network", target_id=payload.network,
                     details={"list": payload.list, "added": added, "invalid": len(invalid)})
    return {"added": added, "invalid": invalid[:50], "invalid_count": len(invalid)}


@router.delete("/{entry_id}", status_code=204)
def delete_entry(entry_id: str, user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM org_lists WHERE id=? AND tenant_id=?", (entry_id, user.get("tenant_id", "default"))).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Entry not found")
        db.execute("DELETE FROM org_lists WHERE id=?", (entry_id,))
        audit.record(db, "org_list.removed", actor=user, target_type="address", target_id=f"{row['network']}:{row['address']}",
                     details={"list": row["list"]})
