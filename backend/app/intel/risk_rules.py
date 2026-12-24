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
from app.intel.poisoning import is_noise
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


def _not_real(t: dict) -> bool:
    """Rows a rule must not count: nothing moved, or the token only borrows the symbol of an issuer-listed asset."""
    return is_noise(t) or "unlisted_token_contract" in (t.get("flags") or ())


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS risk_rules (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, name TEXT NOT NULL, categories TEXT NOT NULL,
        direction TEXT NOT NULL CHECK(direction IN ('in','out','both')), min_amount TEXT, asset TEXT NOT NULL DEFAULT '',
        severity TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, created_by TEXT NOT NULL, created_at TEXT NOT NULL)""")


SAMPLE_DAYS = 90
SAMPLE_MAX_ROWS = 50000


def ensure_history_schema(db):
    """S6.16: append-only rule versions and a bounded sample of categorised transfers for backtesting."""
    db.execute("""CREATE TABLE IF NOT EXISTS risk_rule_versions (
        rule_id TEXT NOT NULL, tenant_id TEXT NOT NULL, version INTEGER NOT NULL, change TEXT NOT NULL,
        snapshot_json TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (rule_id, version))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS risk_rule_versions_no_update BEFORE UPDATE ON risk_rule_versions
                  BEGIN SELECT RAISE(ABORT, 'rule versions are append-only'); END""")
    db.execute("""CREATE TABLE IF NOT EXISTS risk_rule_sample (
        tenant_id TEXT NOT NULL, network TEXT NOT NULL, address TEXT NOT NULL, tx_hash TEXT NOT NULL,
        direction TEXT NOT NULL, counterparty TEXT NOT NULL, amount TEXT, asset TEXT NOT NULL DEFAULT '',
        categories TEXT NOT NULL, observed_at TEXT NOT NULL, PRIMARY KEY (tenant_id, network, address, tx_hash, counterparty, direction))""")


def _version(db, rule_id: str, tenant_id: str, change: str, snapshot: dict, actor: str) -> int:
    ensure_history_schema(db)
    n = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM risk_rule_versions WHERE rule_id=?", (rule_id,)).fetchone()[0]
    db.execute("INSERT INTO risk_rule_versions VALUES (?,?,?,?,?,?,?)",
               (rule_id, tenant_id, n, change, json.dumps(snapshot, sort_keys=True), actor, now_iso()))
    return n


def record_sample(db, tenant_id: str, network: str, address: str, items: list[dict], cp_categories: dict) -> int:
    """Keep the screened transfers whose counterparty has a category: only those can ever match a rule. Bounded by
    age and size; addresses and hashes are already in the organisation's screening records."""
    ensure_history_schema(db)
    stamp, kept = now_iso(), 0
    for t in items:
        d = t.get("direction")
        if d not in ("in", "out") or _not_real(t):
            continue
        cp = t.get("from_address") if d == "in" else t.get("to_address")
        cats = sorted(cp_categories.get(cp) or [])
        if not cp or not cats or not t.get("tx_hash"):
            continue
        kept += db.execute("""INSERT OR REPLACE INTO risk_rule_sample VALUES (?,?,?,?,?,?,?,?,?,?)""",
                           (tenant_id, network, address, t["tx_hash"], d, cp, t.get("amount"), (t.get("asset") or "").upper(),
                            json.dumps(cats), stamp)).rowcount
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(days=SAMPLE_DAYS)).isoformat()
    db.execute("DELETE FROM risk_rule_sample WHERE tenant_id=? AND observed_at<?", (tenant_id, cutoff))
    excess = db.execute("SELECT COUNT(*) FROM risk_rule_sample WHERE tenant_id=?", (tenant_id,)).fetchone()[0] - SAMPLE_MAX_ROWS
    if excess > 0:
        db.execute("""DELETE FROM risk_rule_sample WHERE rowid IN (SELECT rowid FROM risk_rule_sample WHERE tenant_id=?
                      ORDER BY observed_at LIMIT ?)""", (tenant_id, excess))
    return kept


def backtest(db, tenant_id: str, rules: list[dict]) -> dict:
    """Replay rules over the recorded sample, per screened address. Only transfers already recorded are used."""
    ensure_history_schema(db)
    rows = db.execute("SELECT * FROM risk_rule_sample WHERE tenant_id=? ORDER BY network, address", (tenant_id,)).fetchall()
    by_address: dict[tuple[str, str], list] = {}
    for r in rows:
        by_address.setdefault((r["network"], r["address"]), []).append(r)
    flagged, severity, hits_total, examples = 0, {s: 0 for s in SEVERITIES}, 0, []
    for (network, address), group in by_address.items():
        items, cats = [], {}
        for r in group:
            items.append({"tx_hash": r["tx_hash"], "direction": r["direction"], "amount": r["amount"], "asset": r["asset"],
                          "from_address": r["counterparty"] if r["direction"] == "in" else address,
                          "to_address": r["counterparty"] if r["direction"] == "out" else address})
            cats.setdefault(r["counterparty"], set()).update(json.loads(r["categories"]))
        hits = evaluate(rules, items, cats)
        if hits:
            flagged += 1
            hits_total += len(hits)
            for h in hits:
                severity[h["severity"]] += 1
            if len(examples) < 10:
                examples.append({"network": network, "address": address, "hits": hits[:3]})
    oldest = db.execute("SELECT MIN(observed_at) FROM risk_rule_sample WHERE tenant_id=?", (tenant_id,)).fetchone()[0]
    return {"addresses_in_sample": len(by_address), "addresses_flagged": flagged, "hits": hits_total,
            "hits_by_severity": severity, "examples": examples, "sample_since": oldest,
            "note": "Replays only transfers recorded during past screenings (latest page per screening, counterparties "
                    "with a category), so it estimates alert volume on your own recent work, not on all activity."}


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
            if _not_real(t):  # suspected address-poisoning spam or fake token (app.intel.poisoning): not real exposure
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
        version = _version(db, row["id"], row["tenant_id"], "added", _public(row), user["email"])
        audit.record(db, "risk_rule.added", actor=user, target_type="risk_rule", target_id=row["id"],
                     details={"name": row["name"], "severity": row["severity"], "version": version})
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
        current = _public(db.execute("SELECT * FROM risk_rules WHERE id=?", (rule_id,)).fetchone())
        version = _version(db, rule_id, user.get("tenant_id", "default"), "updated", current, user["email"])
        audit.record(db, "risk_rule.updated", actor=user, target_type="risk_rule", target_id=rule_id,
                     details={"enabled": payload.enabled, "severity": payload.severity, "version": version})
        return current


@router.get("/{rule_id}/versions")
def rule_versions(rule_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_history_schema(db)
        rows = db.execute("SELECT * FROM risk_rule_versions WHERE rule_id=? AND tenant_id=? ORDER BY version",
                          (rule_id, user.get("tenant_id", "default"))).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="Rule not found")
    return {"rule_id": rule_id, "versions": [{"version": r["version"], "change": r["change"], "by": r["actor"],
                                              "at": r["created_at"], "rule": json.loads(r["snapshot_json"])} for r in rows]}


class BacktestIn(BaseModel):
    model_config = {"extra": "forbid"}
    rule: RuleIn


@router.post("/backtest")
def backtest_rule(payload: BacktestIn, user=Depends(require_roles(SUPER_ADMIN))):
    """Alert-volume simulation for a draft rule against recent screenings, next to the active rules' volume."""
    _check(payload.rule)
    tenant = user.get("tenant_id", "default")
    draft = {"id": "draft", "name": payload.rule.name.strip(), "categories": sorted(set(payload.rule.categories)),
             "direction": payload.rule.direction, "min_amount": (payload.rule.min_amount or "").strip() or None,
             "asset": payload.rule.asset.strip().upper(), "severity": payload.rule.severity}
    with connect() as db:
        result = {"draft": backtest(db, tenant, [draft]), "active_rules": backtest(db, tenant, active_rules(db, tenant))}
        audit.record(db, "risk_rule.backtested", actor=user, target_type="risk_rule", target_id="draft",
                     details={"name": draft["name"], "addresses_flagged": result["draft"]["addresses_flagged"]})
    return result


@router.delete("/{rule_id}", status_code=204)
def delete_rule(rule_id: str, user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        ensure_schema(db)
        if not db.execute("SELECT 1 FROM risk_rules WHERE id=? AND tenant_id=?", (rule_id, user.get("tenant_id", "default"))).fetchone():
            raise HTTPException(status_code=404, detail="Rule not found")
        last = _public(db.execute("SELECT * FROM risk_rules WHERE id=?", (rule_id,)).fetchone())
        db.execute("DELETE FROM risk_rules WHERE id=?", (rule_id,))
        version = _version(db, rule_id, user.get("tenant_id", "default"), "deleted", last, user["email"])
        audit.record(db, "risk_rule.deleted", actor=user, target_type="risk_rule", target_id=rule_id, details={"version": version})


from app.intel.risk_history import router as risk_history_router
router.include_router(risk_history_router)
