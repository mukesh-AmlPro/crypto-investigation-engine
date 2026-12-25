"""Customer profiles: group a customer's addresses (any networks) and screen them together.

A customer is a record of the organisation (tenant): a name, an optional internal reference and notes, plus up to
50 addresses. "Screen all" runs the normal address screening for every address (each counts as one wallet search),
stores each address's latest outcome, and the profile shows the most serious one. No identity data is collected:
AMLPro does not screen people, so a customer record holds only what the organisation types in.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.base import now_iso
from app.chains.registry import ORDER
from app.db import connect
from app.intel.labels import norm
from app.intel import customer_checks, customer_limits, customer_policy, customer_risk
from app.intel.screening import STATUSES, ScreenIn, screen
from app.intel.screening_queue import PRIORITY
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/customers", tags=["Customers"])
MAX_ADDRESSES = 50


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS customers (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, name TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS customer_addresses (
        id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, network TEXT NOT NULL, address TEXT NOT NULL, address_key TEXT NOT NULL,
        label TEXT NOT NULL DEFAULT '', last_status TEXT, last_reasons TEXT, last_screened_at TEXT,
        UNIQUE(customer_id, network, address_key))""")


def worst(statuses: list[str | None]) -> str | None:
    """Most serious status, in the screening queue's order: Insufficient Data ranks above No Direct Match Found."""
    known = [s for s in statuses if s in STATUSES]
    return min(known, key=lambda s: PRIORITY[s]) if known else None


def _own(db, user, customer_id: str):
    row = db.execute("SELECT * FROM customers WHERE id=? AND tenant_id=?", (customer_id, user.get("tenant_id", "default"))).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Customer not found")
    return row


def _can_edit(user, row) -> bool:
    return user.get("role") == SUPER_ADMIN or row["created_by"] == user["email"]


def _profile(db, row) -> dict:
    addrs = db.execute("SELECT * FROM customer_addresses WHERE customer_id=? ORDER BY network, address", (row["id"],)).fetchall()
    items = [{"id": a["id"], "network": a["network"], "address": a["address"], "label": a["label"], "last_status": a["last_status"],
              "last_reasons": a["last_reasons"], "last_screened_at": a["last_screened_at"]} for a in addrs]
    counts: dict[str, int] = {}
    for a in items:
        if a["last_status"]:
            counts[a["last_status"]] = counts.get(a["last_status"], 0) + 1
    return {"id": row["id"], "name": row["name"], "reference": row["reference"], "notes": row["notes"],
            "created_by": row["created_by"], "created_at": row["created_at"], "updated_at": row["updated_at"],
            "addresses": items, "networks": sorted({a["network"] for a in items}),
            "overall_status": worst([a["last_status"] for a in items]), "status_counts": counts,
            "unscreened": sum(1 for a in items if not a["last_status"])}


class CustomerIn(BaseModel):
    model_config = {"extra": "forbid"}
    name: str = Field(min_length=2, max_length=120)
    reference: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=2000)


class AddressIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(min_length=2, max_length=130)
    label: str = Field(default="", max_length=80)


@router.get("")
def list_customers(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT * FROM customers WHERE tenant_id=? ORDER BY updated_at DESC LIMIT 500",
                          (user.get("tenant_id", "default"),)).fetchall()
        out = []
        for r in rows:
            p = _profile(db, r)
            out.append({k: p[k] for k in ("id", "name", "reference", "overall_status", "networks", "unscreened", "updated_at")}
                       | {"address_count": len(p["addresses"])})
    return {"items": out, "statuses": STATUSES}


@router.post("", status_code=201)
def create_customer(payload: CustomerIn, user=Depends(get_current_user)):
    now = now_iso()
    row = {"id": "CUS-" + uuid.uuid4().hex[:10].upper(), "tenant_id": user.get("tenant_id", "default"), "name": payload.name.strip(),
           "reference": payload.reference.strip(), "notes": payload.notes.strip(), "created_by": user["email"],
           "created_at": now, "updated_at": now}
    with connect() as db:
        ensure_schema(db)
        db.execute("""INSERT INTO customers (id,tenant_id,name,reference,notes,created_by,created_at,updated_at)
                      VALUES (:id,:tenant_id,:name,:reference,:notes,:created_by,:created_at,:updated_at)""", row)
        audit.record(db, "customer.created", actor=user, target_type="customer", target_id=row["id"])
        return _profile(db, _own(db, user, row["id"]))


def _checked(db, row, user) -> dict:
    addrs = db.execute("SELECT * FROM customer_addresses WHERE customer_id=? ORDER BY network, address", (row["id"],)).fetchall()
    policy = customer_policy.current(db, row["id"], row["tenant_id"])
    return customer_checks.build(db, dict(row), addrs, user, policy, customer_limits.watches(db, row["id"], user))


@router.get("/checks")
def list_checks(user=Depends(get_current_user)):
    """Which due-diligence checks are done, missing or out of date for each customer (S9.14.07). No provider is called."""
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT * FROM customers WHERE tenant_id=? ORDER BY name COLLATE NOCASE, id LIMIT ?", (user.get("tenant_id", "default"), customer_checks.MAX_LISTED + 1)).fetchall()
        return {"items": [_checked(db, r, user) for r in rows[:customer_checks.MAX_LISTED]], "partial": len(rows) > customer_checks.MAX_LISTED, "check_names": customer_checks.NAMES, "note": customer_checks.NOTE}


@router.get("/compare")
def compare_customers(id: list[str] = Query(min_length=2, max_length=5), user=Depends(get_current_user)):
    """Two to five customers side by side, in the order asked for (S10.15.08). No ranking and no score."""
    if len(set(id)) != len(id):
        raise HTTPException(status_code=422, detail="Choose two to five different customers")
    with connect() as db:
        ensure_schema(db)
        return {"items": [_checked(db, _own(db, user, i), user) for i in id], "check_names": customer_checks.NAMES, "note": customer_checks.NOTE}


@router.get("/{customer_id}")
def get_customer(customer_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        return _profile(db, _own(db, user, customer_id)) | {"can_edit": _can_edit(user, _own(db, user, customer_id))}


@router.get("/{customer_id}/risk")
def customer_consolidated_risk(customer_id: str, user=Depends(get_current_user)):
    """Consolidated risk of one customer from this investigator's saved screenings and decisions (S7.21.11)."""
    with connect() as db:
        ensure_schema(db)
        row = _own(db, user, customer_id)
        addrs = db.execute("SELECT * FROM customer_addresses WHERE customer_id=? ORDER BY network, address",
                           (customer_id,)).fetchall()
        policy = customer_policy.current(db, customer_id, row["tenant_id"])
    return customer_risk.consolidated(dict(row), addrs, user, policy=policy)


@router.get("/{customer_id}/policy")
def get_customer_policy(customer_id: str, user=Depends(get_current_user)):
    """This customer's risk policy, its version history and the allowed values (S7.21.10)."""
    with connect() as db:
        ensure_schema(db)
        row = _own(db, user, customer_id)
        return {"policy": customer_policy.current(db, customer_id, row["tenant_id"]),
                "history": customer_policy.history(db, customer_id, row["tenant_id"]),
                "can_edit": _can_edit(user, row), "options": {
                    "rescreen_days": {"min": 1, "max": customer_policy.DEFAULT_RESCREEN_DAYS},
                    "hold_from": list(customer_policy.FINDINGS), "insufficient_action": list(customer_policy.ACTIONS)},
                "note": customer_policy.NOTE}


@router.put("/{customer_id}/policy")
def set_customer_policy(customer_id: str, payload: customer_policy.PolicyIn, user=Depends(get_current_user)):
    """Save a new version of this customer's risk policy. Creator or Super Admin; a rationale is required."""
    error = customer_policy.validate(payload)
    if error:
        raise HTTPException(status_code=422, detail=error)
    with connect() as db:
        ensure_schema(db)
        row = _own(db, user, customer_id)
        if not _can_edit(user, row):
            raise HTTPException(status_code=403, detail="Only the creator or the Super Admin can change this customer's policy")
        policy = customer_policy.save(db, customer_id, row["tenant_id"], payload, user)
        audit.record(db, "customer.policy_updated", actor=user, target_type="customer", target_id=customer_id,
                     details={"version": policy["version"], "rescreen_days": policy["rescreen_days"],
                              "hold_from": policy["hold_from"], "insufficient_action": policy["insufficient_action"]})
        return {"policy": policy, "history": customer_policy.history(db, customer_id, row["tenant_id"])}


def _limits(db, customer_id: str, row, user) -> dict:
    return {"limits": customer_limits.current(db, customer_id, row["tenant_id"]),
            "history": customer_limits.history(db, customer_id, row["tenant_id"]), "can_edit": _can_edit(user, row),
            "alert_types": [{"field": f, "label": label, "default": default} for f, (label, default) in customer_limits.ALERTS.items()],
            "max_assets": customer_limits.MAX_ASSETS, "your_watches": customer_limits.watches(db, customer_id, user), "note": customer_limits.NOTE}


@router.get("/{customer_id}/monitoring-limits")
def get_monitoring_limits(customer_id: str, user=Depends(get_current_user)):
    """Monitoring limits for this customer's watched wallets, and which of the caller's own watches they reach (S6.16.03)."""
    with connect() as db:
        ensure_schema(db)
        return _limits(db, customer_id, _own(db, user, customer_id), user)


@router.put("/{customer_id}/monitoring-limits")
def set_monitoring_limits(customer_id: str, payload: customer_limits.LimitsIn, user=Depends(get_current_user)):
    """Save a new version of the customer's monitoring limits. Creator or Super Admin; a reason is required. No wallet rule is written."""
    with connect() as db:
        ensure_schema(db)
        customer_limits.ensure_schema(db)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        row = _own(db, user, customer_id)
        if not _can_edit(user, row):
            raise HTTPException(status_code=403, detail="Only the creator or the Super Admin can change this customer's monitoring limits")
        before, after = customer_limits.save(db, customer_id, row["tenant_id"], payload, user)
        audit.record(db, "customer.monitoring_limits_updated", actor=user, target_type="customer", target_id=customer_id,
                     details={"version": after["version"], "reason": after["rationale"],
                              **{k: {"before": before[k], "after": after[k]} for k in ("large_amounts", "alerts")}})
        return _limits(db, customer_id, row, user)


@router.patch("/{customer_id}")
def update_customer(customer_id: str, payload: CustomerIn, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        row = _own(db, user, customer_id)
        if not _can_edit(user, row):
            raise HTTPException(status_code=403, detail="Only the creator or the Super Admin can edit this customer")
        db.execute("UPDATE customers SET name=?, reference=?, notes=?, updated_at=? WHERE id=?",
                   (payload.name.strip(), payload.reference.strip(), payload.notes.strip(), now_iso(), customer_id))
        audit.record(db, "customer.updated", actor=user, target_type="customer", target_id=customer_id)
        return _profile(db, _own(db, user, customer_id))


@router.delete("/{customer_id}", status_code=204)
def delete_customer(customer_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        row = _own(db, user, customer_id)
        if not _can_edit(user, row):
            raise HTTPException(status_code=403, detail="Only the creator or the Super Admin can delete this customer")
        db.execute("DELETE FROM customer_addresses WHERE customer_id=?", (customer_id,))
        customer_policy.delete_all(db, customer_id, row["tenant_id"])
        customer_limits.delete_all(db, customer_id, row["tenant_id"])
        db.execute("DELETE FROM customers WHERE id=?", (customer_id,))
        audit.record(db, "customer.deleted", actor=user, target_type="customer", target_id=customer_id)


@router.post("/{customer_id}/addresses", status_code=201)
def add_address(customer_id: str, payload: AddressIn, user=Depends(get_current_user)):
    if payload.network not in ORDER:
        raise HTTPException(status_code=422, detail="Choose a supported network")
    from app.chains.validation import InvalidAddress, validate
    try:
        address = validate(payload.network, payload.address.strip())
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=f"Not a valid {payload.network} address: {exc}")
    with connect() as db:
        ensure_schema(db)
        row = _own(db, user, customer_id)
        if not _can_edit(user, row):
            raise HTTPException(status_code=403, detail="Only the creator or the Super Admin can edit this customer")
        if db.execute("SELECT COUNT(*) FROM customer_addresses WHERE customer_id=?", (customer_id,)).fetchone()[0] >= MAX_ADDRESSES:
            raise HTTPException(status_code=409, detail=f"At most {MAX_ADDRESSES} addresses per customer")
        cur = db.execute("""INSERT OR IGNORE INTO customer_addresses (id,customer_id,network,address,address_key,label)
                            VALUES (?,?,?,?,?,?)""", (str(uuid.uuid4()), customer_id, payload.network, address,
                                                      norm(payload.network, address), payload.label.strip()))
        if not cur.rowcount:
            raise HTTPException(status_code=409, detail="This address is already on the customer")
        db.execute("UPDATE customers SET updated_at=? WHERE id=?", (now_iso(), customer_id))
        audit.record(db, "customer.address_added", actor=user, target_type="customer", target_id=customer_id,
                     details={"network": payload.network})
        return _profile(db, row)


@router.delete("/{customer_id}/addresses/{address_id}")
def remove_address(customer_id: str, address_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        row = _own(db, user, customer_id)
        if not _can_edit(user, row):
            raise HTTPException(status_code=403, detail="Only the creator or the Super Admin can edit this customer")
        if not db.execute("DELETE FROM customer_addresses WHERE id=? AND customer_id=?", (address_id, customer_id)).rowcount:
            raise HTTPException(status_code=404, detail="Address not found")
        db.execute("UPDATE customers SET updated_at=? WHERE id=?", (now_iso(), customer_id))
        audit.record(db, "customer.address_removed", actor=user, target_type="customer", target_id=customer_id)
        return _profile(db, row)


@router.post("/{customer_id}/screen")
async def screen_customer(customer_id: str, user=Depends(get_current_user)):
    """Screen every address of the customer (one wallet search each) and keep the latest outcome per address."""
    with connect() as db:
        ensure_schema(db)
        _own(db, user, customer_id)
        addrs = db.execute("SELECT * FROM customer_addresses WHERE customer_id=?", (customer_id,)).fetchall()
    if not addrs:
        raise HTTPException(status_code=422, detail="Add at least one address first")
    by_net: dict[str, list] = {}
    for a in addrs:
        by_net.setdefault(a["network"], []).append(a)
    errors = []
    for net, rows in by_net.items():
        for i in range(0, len(rows), 25):
            chunk = rows[i:i + 25]
            try:
                result = await screen(ScreenIn(network=net, addresses=[r["address"] for r in chunk]), user)
            except HTTPException as exc:
                errors.append({"network": net, "error": exc.detail if isinstance(exc.detail, str) else str(exc.detail)})
                continue
            found = {norm(net, r["address"]): r for r in result.get("results", [])}
            with connect() as db:
                for r in chunk:
                    hit = found.get(r["address_key"])
                    if hit:
                        db.execute("UPDATE customer_addresses SET last_status=?, last_reasons=?, last_screened_at=? WHERE id=?",
                                   (hit["status"], " ".join(hit.get("reasons") or [])[:1000], hit["freshness"]["screened_at"], r["id"]))
    with connect() as db:
        row = _own(db, user, customer_id)
        db.execute("UPDATE customers SET updated_at=? WHERE id=?", (now_iso(), customer_id))
        audit.record(db, "customer.screened", actor=user, target_type="customer", target_id=customer_id,
                     details={"addresses": len(addrs), "errors": len(errors)})
        return _profile(db, row) | {"errors": errors}
