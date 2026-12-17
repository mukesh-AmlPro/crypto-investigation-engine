"""Configurable risk rules (per tenant), evaluated during address screening.

A rule says: "if this address received from / sent to a counterparty in these categories, at least this much of
one asset, flag it with this severity". Rules run only on the transfers screening already reads (the most recent
page of history, direct counterparties), using the labels and sanctions data AMLPro already holds. A hit raises
a "No match" or "Insufficient data" result to "Suspicious / Under Review" and is listed with its evidence; it never
lowers a stronger result. Rules are the organisation's own policy, not intelligence.
"""
from __future__ import annotations

import json
import uuid
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_roles
from app.chains.base import now_iso
from app.db import connect
from app.intel.labels import CATEGORIES
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/risk-rules", tags=["Risk rules"])
SEVERITIES = ("low", "medium", "high", "critical")
MAX_RULES = 50
TEMPLATES = [
    {"name": "Sanctioned counterparty (any amount)", "categories": ["sanctioned"], "direction": "both", "min_amount": None,
     "asset": "", "severity": "critical"},
    {"name": "Funds received from a mixer", "categories": ["mixer"], "direction": "in", "min_amount": None, "asset": "",
     "severity": "high"},
    {"name": "Exposure to scam, hack, ransomware or darknet", "categories": ["scam", "hack", "ransomware", "darknet"],
     "direction": "both", "min_amount": None, "asset": "", "severity": "high"},
    {"name": "Gambling deposits", "categories": ["gambling"], "direction": "in", "min_amount": None, "asset": "",
     "severity": "medium"},
]


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS risk_rules (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, name TEXT NOT NULL, categories TEXT NOT NULL,
        direction TEXT NOT NULL CHECK(direction IN ('in','out','both')), min_amount TEXT, asset TEXT NOT NULL DEFAULT '',
        severity TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, created_by TEXT NOT NULL, created_at TEXT NOT NULL)""")


def _dec(v) -> Decimal | None:
    try:
        return Decimal(str(v)) if v not in (None, "") else None
    except InvalidOperation:
        return None


def active_rules(db, tenant_id: str) -> list[dict]:
    ensure_schema(db)
    rows = db.execute("SELECT * FROM risk_rules WHERE tenant_id=? AND enabled=1 ORDER BY created_at", (tenant_id,)).fetchall()
    return [{**dict(r), "categories": json.loads(r["categories"])} for r in rows]


def evaluate(rules: list[dict], items: list[dict], cp_categories: dict[str, set[str]]) -> list[dict]:
    """items: transfers from the screened address's history page (each with direction in/out relative to it).
    cp_categories: counterparty -> set of categories ("sanctioned" for an exact sanctions match)."""
    hits = []
    for rule in rules:
        wanted = set(rule["categories"])
        minimum = _dec(rule.get("min_amount"))
        asset = (rule.get("asset") or "").strip().upper()
        totals: dict[tuple[str, str, str], dict] = {}
        for t in items:
            d = t.get("direction")
            if t.get("flags"):  # suspected address-poisoning spam or fake token (app.intel.poisoning): not real exposure
                continue
            if d not in ("in", "out") or (rule["direction"] != "both" and d != rule["direction"]):
                continue
            cp = t.get("from_address") if d == "in" else t.get("to_address")
            matched = wanted & cp_categories.get(cp, set())
            if not cp or not matched:
                continue
            t_asset = (t.get("asset") or "").upper()
            if asset and t_asset != asset:
                continue
            key = (cp, d, t_asset)
            entry = totals.setdefault(key, {"amount": Decimal(0), "transactions": [], "categories": sorted(matched)})
            entry["amount"] += _dec(t.get("amount")) or Decimal(0)
            if len(entry["transactions"]) < 5 and t.get("tx_hash"):
                entry["transactions"].append(t["tx_hash"])
        for (cp, d, t_asset), e in totals.items():
            if minimum is not None and e["amount"] < minimum:
                continue
            hits.append({"rule_id": rule["id"], "rule": rule["name"], "severity": rule["severity"], "counterparty": cp,
                         "direction": "received from" if d == "in" else "sent to", "amount": format(e["amount"].normalize(), "f"),
                         "asset": t_asset, "categories": e["categories"], "transactions": e["transactions"]})
    order = {s: i for i, s in enumerate(reversed(SEVERITIES))}
    return sorted(hits, key=lambda h: order.get(h["severity"], 9))


class RuleIn(BaseModel):
    model_config = {"extra": "forbid"}
    name: str = Field(min_length=3, max_length=100)
    categories: list[str] = Field(min_length=1, max_length=len(CATEGORIES))
    direction: str = Field(pattern="^(in|out|both)$")
    min_amount: str | None = Field(default=None, max_length=40)
    asset: str = Field(default="", max_length=20)
    severity: str = Field(pattern="^(low|medium|high|critical)$")
    enabled: bool = True


def _check(payload: RuleIn) -> None:
    bad = [c for c in payload.categories if c not in CATEGORIES]
    if bad:
        raise HTTPException(status_code=422, detail=f"Unknown categories: {', '.join(bad)}")
    if payload.min_amount not in (None, "") and (_dec(payload.min_amount) is None or _dec(payload.min_amount) < 0):
        raise HTTPException(status_code=422, detail="Minimum amount must be a positive number")


def _public(r) -> dict:
    return {"id": r["id"], "name": r["name"], "categories": json.loads(r["categories"]), "direction": r["direction"],
            "min_amount": r["min_amount"], "asset": r["asset"], "severity": r["severity"], "enabled": bool(r["enabled"]),
            "created_by": r["created_by"], "created_at": r["created_at"]}


@router.get("")
def list_rules(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT * FROM risk_rules WHERE tenant_id=? ORDER BY created_at", (user.get("tenant_id", "default"),)).fetchall()
    return {"items": [_public(r) for r in rows], "templates": TEMPLATES, "categories": CATEGORIES,
            "can_edit": user.get("role") == SUPER_ADMIN,
            "note": "Rules run on the transfers screening reads (latest page, direct counterparties) and are your own policy."}


@router.post("", status_code=201)
def add_rule(payload: RuleIn, user=Depends(require_roles(SUPER_ADMIN))):
    _check(payload)
    row = {"id": str(uuid.uuid4()), "tenant_id": user.get("tenant_id", "default"), "name": payload.name.strip(),
           "categories": json.dumps(sorted(set(payload.categories))), "direction": payload.direction,
           "min_amount": (payload.min_amount or "").strip() or None, "asset": payload.asset.strip().upper(),
           "severity": payload.severity, "enabled": int(payload.enabled), "created_by": user["email"], "created_at": now_iso()}
    with connect() as db:
        ensure_schema(db)
        if db.execute("SELECT COUNT(*) FROM risk_rules WHERE tenant_id=?", (row["tenant_id"],)).fetchone()[0] >= MAX_RULES:
            raise HTTPException(status_code=409, detail=f"At most {MAX_RULES} rules")
        db.execute("""INSERT INTO risk_rules (id,tenant_id,name,categories,direction,min_amount,asset,severity,enabled,created_by,created_at)
                      VALUES (:id,:tenant_id,:name,:categories,:direction,:min_amount,:asset,:severity,:enabled,:created_by,:created_at)""", row)
        audit.record(db, "risk_rule.added", actor=user, target_type="risk_rule", target_id=row["id"],
                     details={"name": row["name"], "severity": row["severity"]})
        return _public(db.execute("SELECT * FROM risk_rules WHERE id=?", (row["id"],)).fetchone())


@router.put("/{rule_id}")
def update_rule(rule_id: str, payload: RuleIn, user=Depends(require_roles(SUPER_ADMIN))):
    _check(payload)
    with connect() as db:
        ensure_schema(db)
        if not db.execute("SELECT 1 FROM risk_rules WHERE id=? AND tenant_id=?", (rule_id, user.get("tenant_id", "default"))).fetchone():
            raise HTTPException(status_code=404, detail="Rule not found")
        db.execute("""UPDATE risk_rules SET name=?, categories=?, direction=?, min_amount=?, asset=?, severity=?, enabled=? WHERE id=?""",
                   (payload.name.strip(), json.dumps(sorted(set(payload.categories))), payload.direction,
                    (payload.min_amount or "").strip() or None, payload.asset.strip().upper(), payload.severity,
                    int(payload.enabled), rule_id))
        audit.record(db, "risk_rule.updated", actor=user, target_type="risk_rule", target_id=rule_id,
                     details={"enabled": payload.enabled, "severity": payload.severity})
        return _public(db.execute("SELECT * FROM risk_rules WHERE id=?", (rule_id,)).fetchone())


@router.delete("/{rule_id}", status_code=204)
def delete_rule(rule_id: str, user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        ensure_schema(db)
        if not db.execute("SELECT 1 FROM risk_rules WHERE id=? AND tenant_id=?", (rule_id, user.get("tenant_id", "default"))).fetchone():
            raise HTTPException(status_code=404, detail="Rule not found")
        db.execute("DELETE FROM risk_rules WHERE id=?", (rule_id,))
        audit.record(db, "risk_rule.deleted", actor=user, target_type="risk_rule", target_id=rule_id)


from app.intel.risk_history import router as risk_history_router
router.include_router(risk_history_router)
