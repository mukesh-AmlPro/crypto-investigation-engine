"""Customer-specific monitoring limits (roadmap S6.16.03).

A customer profile can carry limits for the watched wallets that are the customer's addresses: a large-transfer amount per asset and
whether four routine alert types are on. For each setting the first of these that exists applies: the wallet's own rule, the customer's
limit, the default. When a wallet is on more than one customer, the lowest amount applies, and an alert type is on when any of them turns
it on. Limits set by a colleague can add alerts to a person's watch but never take a default one away. Saving a customer limit makes a new numbered version with a reason and an audit record; it never writes to a wallet's rule.

Sanctions, high-risk and flagged-funds alerts are not customer settings, so a customer limit can never turn them off.
"""
from __future__ import annotations

import json
import uuid
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.chains.base import now_iso
from app.intel.labels import norm

AMOUNT = "large_threshold"
# Monitor-rule column -> (text for people, default). Only these can come from a customer.
ALERTS = {"alert_new_counterparty": ("New counterparty", True), "alert_activity": ("Every new transfer", False),
          "alert_destinations": ("Funds sent to a labelled exchange or bridge", True),
          "alert_flagged_hop": ("Funds from a sender that recently received from a flagged address", False)}
GOVERNED = (AMOUNT, *ALERTS)
MAX_ASSETS = 20
NOTE = ("A wallet's own rule wins over the customer's limit, and the customer's limit wins over the default. Sanctions, high-risk and "
        "flagged-funds alerts cannot be changed here. On a colleague's watch, limits can add alerts but not remove them. The wallet's direction and asset filters still apply first.")


class LimitsIn(BaseModel):
    model_config = {"extra": "forbid"}
    large_amounts: dict[str, str] = Field(default_factory=dict, max_length=MAX_ASSETS)
    alerts: dict[str, bool] = Field(default_factory=dict)
    rationale: str = Field(min_length=5, max_length=500)

    @field_validator("large_amounts")
    @classmethod
    def amounts(cls, value):
        import re
        out = {}
        for asset, amount in value.items():
            asset, amount = asset.strip(), str(amount).strip()
            if not re.fullmatch(r"\S{1,130}", asset):
                raise ValueError("Name each asset by its symbol or contract address")
            if not re.fullmatch(r"\d{1,30}(\.\d{1,18})?", amount) or Decimal(amount) <= 0:
                raise ValueError(f"The amount for {asset} must be a positive number")
            if asset.lower() in {a.lower() for a in out}:
                raise ValueError(f"{asset} is listed twice")
            out[asset] = amount
        return out

    @field_validator("alerts")
    @classmethod
    def known(cls, value):
        if set(value) - set(ALERTS):
            raise ValueError("Only these alert types can be set for a customer: " + ", ".join(ALERTS)
                             + ". Sanctions, high-risk and flagged-funds alerts cannot be turned off for a customer")
        return value

    @field_validator("rationale")
    @classmethod
    def reason(cls, value):
        value = " ".join(value.split())
        if len(value) < 5:
            raise ValueError("Say why the limits change")
        return value


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS customer_monitor_limits (
        id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, tenant_id TEXT NOT NULL, version INTEGER NOT NULL,
        amounts_json TEXT NOT NULL, alerts_json TEXT NOT NULL, rationale TEXT NOT NULL,
        updated_by TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(customer_id, version))""")


def add_own_fields(db) -> None:
    """Remember which settings a wallet's owner chose. Rules that a person saved before this column existed count as chosen in full."""
    from app import audit
    audit.ensure_audit_schema(db)
    db.execute("SAVEPOINT own_fields")
    db.execute("ALTER TABLE monitor_rules ADD COLUMN own_fields TEXT")
    db.execute("""UPDATE monitor_rules SET own_fields=? WHERE watch_id IN
                  (SELECT target_id FROM audit_log WHERE action='monitoring.rules_updated')""", (json.dumps(GOVERNED),))
    db.execute("RELEASE own_fields")


def _row(r) -> dict:
    return {"version": r["version"], "large_amounts": json.loads(r["amounts_json"]), "alerts": json.loads(r["alerts_json"]),
            "rationale": r["rationale"], "updated_by": r["updated_by"], "updated_at": r["updated_at"]}


def history(db, customer_id: str, tenant_id: str, limit: int = 50) -> list[dict]:
    ensure_schema(db)
    return [_row(r) for r in db.execute("""SELECT * FROM customer_monitor_limits WHERE customer_id=? AND tenant_id=?
                                           ORDER BY version DESC LIMIT ?""", (customer_id, tenant_id, limit))]


def current(db, customer_id: str, tenant_id: str) -> dict:
    return next(iter(history(db, customer_id, tenant_id, 1)), None) or {
        "version": 0, "large_amounts": {}, "alerts": {}, "rationale": "", "updated_by": None, "updated_at": None}


def save(db, customer_id: str, tenant_id: str, payload: LimitsIn, user: dict) -> tuple[dict, dict]:
    """Store a new version. Returns (before, after)."""
    before = current(db, customer_id, tenant_id)
    db.execute("INSERT INTO customer_monitor_limits VALUES (?,?,?,?,?,?,?,?,?)",
               (str(uuid.uuid4()), customer_id, tenant_id, before["version"] + 1, json.dumps(payload.large_amounts),
                json.dumps(payload.alerts), payload.rationale, user["email"], now_iso()))
    return before, current(db, customer_id, tenant_id)


def delete_all(db, customer_id: str, tenant_id: str) -> None:
    ensure_schema(db)
    db.execute("DELETE FROM customer_monitor_limits WHERE customer_id=? AND tenant_id=?", (customer_id, tenant_id))


def own_fields(rules: dict) -> set[str]:
    """Settings this wallet has of its own: those its owner saved, and any that differ from the default."""
    own = set(json.loads(rules.get("own_fields") or "[]")) & set(GOVERNED)
    if rules.get(AMOUNT) not in (None, ""):
        own.add(AMOUNT)
    return own | {f for f, (_, default) in ALERTS.items() if bool(rules.get(f, default)) is not default}


def _customers(db, watch) -> list[dict]:
    """Customers of the watch's organisation that hold this address and have limits. None while the Customers module is off."""
    from app.features import is_enabled
    from app.intel import customers
    customers.ensure_schema(db)
    if not is_enabled(db, watch["tenant_id"], "customers"):
        return []
    rows = db.execute("""SELECT c.id, c.name FROM customer_addresses a JOIN customers c ON c.id=a.customer_id
                         WHERE c.tenant_id=? AND a.network=? AND a.address_key=? ORDER BY c.name, c.id""",
                      (watch["tenant_id"], watch["network"], norm(watch["network"], watch["address"]))).fetchall()
    found = [{"id": r["id"], "name": r["name"], **limits} for r in rows if (limits := current(db, r["id"], watch["tenant_id"]))["version"]]
    # A colleague's customer can add alerts to this watch, but only the watch's owner or a Super Admin can take a default alert away from it.
    trusted = {r["email"] for r in db.execute("SELECT email FROM users WHERE tenant_id=? AND (id=? OR role='super_admin')",
                                              (watch["tenant_id"], watch["owner_user_id"]))}
    for c in found:
        if c["updated_by"] not in trusted:
            c["alerts"] = {f: on for f, on in c["alerts"].items() if on or not ALERTS[f][1]}
    return found


def effective(db, watch, rules: dict) -> list[dict]:
    """Each setting that applies to this wallet, with its source. Large amounts are one line per asset."""
    own, customers, out = own_fields(rules), _customers(db, watch), []

    def line(field, label, value, source, customer=None, **extra):
        out.append({"field": field, "label": label, "value": value, "source": source, "customer_id": customer and customer["id"],
                    "customer": customer and customer["name"], "version": customer and customer["version"], **extra})
    amounts: dict[str, tuple] = {}
    for c in customers:
        for asset, amount in c["large_amounts"].items():
            if asset.lower() not in amounts or Decimal(amount) < Decimal(amounts[asset.lower()][1]):
                amounts[asset.lower()] = (asset, amount, c)
    if AMOUNT in own:
        line(AMOUNT, "Large transfer, any asset", rules.get(AMOUNT) or None, "wallet", not_used=len(amounts))
    elif amounts:
        for asset, amount, c in amounts.values():
            line(AMOUNT, f"Large transfer, {asset}", amount, "customer", c, asset=asset)
    else:
        line(AMOUNT, "Large transfer", None, "default")
    for field, (label, default) in ALERTS.items():
        setting = sorted((c for c in customers if field in c["alerts"]), key=lambda c: not c["alerts"][field])
        if field in own:
            line(field, label, bool(rules.get(field, default)), "wallet", not_used=len(setting))
        elif setting:
            line(field, label, setting[0]["alerts"][field], "customer", setting[0])
        else:
            line(field, label, default, "default")
    return out


def applied(rules: dict, lines: list[dict]) -> dict:
    """A copy of the wallet's rules with the alert switches that apply now. The copy is for checking only and is never saved."""
    return {**rules, **{x["field"]: int(x["value"]) for x in lines if x["field"] in ALERTS}}


def amount_line(lines: list[dict], transfer: dict) -> dict | None:
    """The large-transfer line for one transfer. A token that only borrows a symbol matches by contract, not by symbol."""
    names = {str(transfer.get("contract") or "").lower()}
    if "unlisted_token_contract" not in (transfer.get("flags") or ()):
        names.add(str(transfer.get("asset") or "").lower())
    found = [x for x in lines if x["field"] == AMOUNT and x["value"] and ("asset" not in x or x["asset"].lower() in names - {""})]
    return min(found, key=lambda x: Decimal(x["value"]), default=None)


def source(line: dict) -> dict:
    """Where a limit came from, for the alert's saved evidence."""
    return {"source": line["source"], **({k: line[k] for k in ("customer_id", "customer", "version")} if line["source"] == "customer" else {})}


def watches(db, customer_id: str, user: dict) -> list[dict]:
    """The caller's own watched wallets on this customer, with the settings where the wallet's own rule wins."""
    from app.intel import monitoring
    monitoring.ensure_schema(db)
    keys = {(r["network"], r["address_key"]) for r in db.execute(
        "SELECT network, address_key FROM customer_addresses WHERE customer_id=?", (customer_id,))}
    rows = db.execute("SELECT * FROM watchlist WHERE kind='watch' AND owner_user_id=? AND tenant_id=? ORDER BY network, address",
                      (user["id"], user.get("tenant_id", "default"))).fetchall()
    return [{"watch_id": w["id"], "network": w["network"], "address": w["address"],
             "own": sorted(own_fields(monitoring._rules(db, w["id"])))} for w in rows if (w["network"], norm(w["network"], w["address"])) in keys]
