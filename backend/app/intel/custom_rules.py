"""Investigator-written alert rules for a watched wallet (roadmap S6.16.01 rule builder, S6.16.02 AND/OR combinations).

A rule is a list of groups: every condition in a group must hold (AND), and one matching group is enough (OR). Conditions look
at one new transfer: direction, amount, asset, the sourced label category of the other address, and whether that address is
new to the wallet. A value the source did not provide never matches, so a missing amount cannot trigger or satisfy a limit.

A window condition (final roadmap M02-02 to M02-05) looks at the transfers of the last hours or days: their number, their sum in one asset, the number of other addresses,
the share that a label category has, or the share of the largest single address. It holds when this transfer carries the window over the limit, so a window that stays
over it raises one alert and not one for every transfer. Times are those of the transfers, not of their arrival: a transfer that is found late counts where it belongs.
A share of fewer than MIN_SHARE_TRANSFERS transfers is called unreliable and never matches.

All rules that match one transfer are listed in a single alert (custom_rule) with the highest severity among them. Rules never change a risk score.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal, Union

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.intel.labels import CATEGORIES

router = APIRouter(prefix="/monitoring", tags=["monitoring"])
MAX_RULES = 10
LABEL_EVIDENCE = {"OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED", "PUBLICLY REPORTED", "COMMUNITY LABEL"}


class _Strict(BaseModel):
    model_config = {"extra": "forbid"}


class Direction(_Strict):
    field: Literal["direction"]
    value: Literal["in", "out"]


class Amount(_Strict):
    field: Literal["amount"]
    op: Literal["at_least", "at_most"]
    value: str = Field(max_length=40)

    @field_validator("value")
    @classmethod
    def number(cls, v: str) -> str:
        d = _number(v)
        if d is None or d <= 0:
            raise ValueError("Enter an amount above zero")
        return format(d.normalize(), "f")


class Asset(_Strict):
    field: Literal["asset"]
    value: str = Field(min_length=1, max_length=130, pattern=r"^\S+$")      # symbol or contract address


class Label(_Strict):
    field: Literal["label"]
    value: str

    @field_validator("value")
    @classmethod
    def known(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError("Choose a listed label category")
        return v


class NewCounterparty(_Strict):
    field: Literal["new_counterparty"]
    value: bool


WINDOW_DAYS, MIN_SHARE_TRANSFERS, MIN_SHARE_ADDRESSES = 30, 5, 3
MEASURES = {"count": "transfers", "total": "in all", "distinct": "different other addresses", "share": "percent with addresses labelled", "top_share": "percent with one single address"}


class Window(_Strict):
    field: Literal["window"]
    measure: Literal["count", "total", "distinct", "share", "top_share"]
    hours: int = Field(ge=1, le=24 * WINDOW_DAYS)
    direction: Literal["in", "out", "any"] = "any"
    value: str = Field(max_length=40)
    asset: str | None = Field(default=None, min_length=1, max_length=130, pattern=r"^\S+$")
    category: str | None = None

    @model_validator(mode="after")
    def complete(self):
        d = _number(self.value)
        if d is None or d <= 0 or (self.measure in ("count", "distinct") and d != d.to_integral_value()) or (self.measure in ("share", "top_share") and d > 100):
            raise ValueError("Enter a whole number above zero, or a share from 1 to 100" if self.measure != "total" else "Enter an amount above zero")
        if self.measure == "total" and not self.asset:
            raise ValueError("Name the asset whose amounts are added up")
        if (self.measure == "share") != (self.category in CATEGORIES):
            raise ValueError("Choose a listed label category for a share, and only for a share")
        self.value = format(d.normalize(), "f")
        return self


Condition = Annotated[Union[Direction, Amount, Asset, Label, NewCounterparty, Window], Field(discriminator="field")]


class Rule(_Strict):
    name: str = Field(min_length=3, max_length=80)
    enabled: bool = True
    severity: Literal["medium", "high"] = "medium"
    groups: list[Annotated[list[Condition], Field(min_length=1, max_length=6)]] = Field(min_length=1, max_length=5)

    @field_validator("name")
    @classmethod
    def tidy(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 3:
            raise ValueError("Give the rule a name")
        return v


class RulesIn(_Strict):
    rules: list[Rule] = Field(max_length=MAX_RULES)


def _number(value) -> Decimal | None:
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def ensure_table(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_custom_rules (
        watch_id TEXT NOT NULL, position INTEGER NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL, enabled INTEGER NOT NULL,
        groups_json TEXT NOT NULL, updated_by TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (watch_id, position))""")
    if "severity" not in {r[1] for r in db.execute("PRAGMA table_info(monitor_custom_rules)")}:
        db.execute("ALTER TABLE monitor_custom_rules ADD COLUMN severity TEXT NOT NULL DEFAULT 'medium'")


def load(db, watch_id: str) -> list[dict]:
    return [{"id": r["id"], "name": r["name"], "enabled": bool(r["enabled"]), "severity": r["severity"], "groups": json.loads(r["groups_json"])}
            for r in db.execute("SELECT * FROM monitor_custom_rules WHERE watch_id=? ORDER BY position", (watch_id,))]


class Flow:
    """The dated transfers of one wallet, as monitor_behaviour stores them, and the sourced label categories of the other addresses."""

    def __init__(self, rows: list[dict], categories=lambda _address: set()):
        self.rows, self.categories = sorted(rows, key=lambda r: (r["at"], r["key"])), categories

    def _measure(self, c: dict, rows: list[dict]) -> Decimal | None:
        if c["measure"] == "count":
            return Decimal(len({r["tx_hash"] for r in rows}))
        if c["measure"] == "distinct":
            return Decimal(len({r["counterparty"] for r in rows if r["counterparty"]}))
        total = sum((r["amount"] for r in rows), Decimal(0))
        if c["measure"] == "total":
            return total
        per: dict[str, Decimal] = {}
        for r in rows:
            per[r["counterparty"]] = per.get(r["counterparty"], Decimal(0)) + r["amount"]
        if len(rows) < MIN_SHARE_TRANSFERS or (c["measure"] == "top_share" and len(per) < MIN_SHARE_ADDRESSES):
            return None
        part = max(per.values()) if c["measure"] == "top_share" else sum((v for a, v in per.items() if c["category"] in self.categories(a)), Decimal(0))
        return part * 100 / total

    def crosses(self, c: dict, this: dict | None) -> bool:
        """Does this transfer carry a window that holds it over the limit?"""
        if this is None or c["direction"] not in ("any", this["direction"]):
            return False
        _, asset, contract = json.loads(this["asset_key"])
        if c.get("asset") and c["asset"].lower() not in {str(asset or "").lower(), str(contract or "").lower()} - {""}:
            return False
        one_asset = c["measure"] in ("total", "share", "top_share")
        fits = [r for r in self.rows if c["direction"] in ("any", r["direction"]) and (not one_asset and not c.get("asset") or r["asset_key"] == this["asset_key"])]
        span, limit = timedelta(hours=c["hours"]), Decimal(c["value"])
        for end in sorted({this["at"], *(r["at"] for r in fits if this["at"] < r["at"] < this["at"] + span)}):
            inside = [r for r in fits if end - span < r["at"] <= end]
            reached, before = self._measure(c, inside), self._measure(c, [r for r in inside if r["key"] != this["key"]])
            if reached is not None and reached >= limit and (before is None or before < limit):
                return True
        return False


def _holds(c: dict, transfer: dict, labels: list[dict], is_new: bool, flow: Flow | None = None, row: dict | None = None) -> bool:
    field, value = c["field"], c["value"]
    if field == "window":
        return flow is not None and flow.crosses(c, row)
    if field == "direction":
        return transfer.get("direction") == value
    if field == "amount":
        amount = _number(transfer.get("amount"))
        if amount is None:
            return False
        return amount >= Decimal(value) if c["op"] == "at_least" else amount <= Decimal(value)
    if field == "asset":
        return value.lower() in {str(transfer.get(k) or "").lower() for k in ("asset", "contract")} - {""}
    if field == "label":
        return any(x.get("category") == value and x.get("classification") in LABEL_EVIDENCE for x in labels)
    return field == "new_counterparty" and is_new is value


def describe(c: dict) -> str:
    if c["field"] == "direction":
        return "incoming" if c["value"] == "in" else "outgoing"
    if c["field"] == "amount":
        return f"amount {'at least' if c['op'] == 'at_least' else 'at most'} {c['value']}"
    if c["field"] == "asset":
        return f"asset {c['value']}"
    if c["field"] == "label":
        return f"other address labelled {c['value']}"
    if c["field"] == "window":
        hours, way = c["hours"], {"in": "incoming ", "out": "outgoing ", "any": ""}[c["direction"]]
        what = {"count": f"{c['value']} {way}transfers", "total": f"{c['value']} {c.get('asset')} {way.strip() or 'moved'} in all", "distinct": f"{c['value']} different other addresses ({way.strip() or 'in or out'})",
                "share": f"{c['value']}% of the {way}amount with addresses labelled {c.get('category')}", "top_share": f"{c['value']}% of the {way}amount with one single address"}[c["measure"]]
        return f"at least {what} within {hours // 24 if hours % 24 == 0 else hours} {'day' if hours % 24 == 0 else 'hour'}{'' if hours in (1, 24) else 's'}"
    return "new counterparty" if c["value"] else "known counterparty"


def matches(rules: list[dict], transfer: dict, labels: list[dict], is_new: bool, flow: Flow | None = None, row: dict | None = None) -> list[dict]:
    out = []
    for rule in rules:
        if not rule["enabled"]:
            continue
        group = next((g for g in rule["groups"] if all(_holds(c, transfer, labels, is_new, flow, row) for c in g)), None)
        if group:
            out.append({"id": rule["id"], "name": rule["name"], "severity": rule.get("severity", "medium"), "matched": [describe(c) for c in group]})
    return out


@router.get("/watches/{watch_id}/custom-rules")
def get_rules(watch_id: str, user=Depends(get_current_user)):
    from app.intel import monitoring
    with connect() as db:
        monitoring.ensure_schema(db)
        monitoring._own_watch(db, watch_id, user)
        return {"rules": load(db, watch_id), "max_rules": MAX_RULES, "categories": CATEGORIES,
                "note": "Conditions joined by AND must all hold; OR starts a new group. A missing amount never matches. Windows count the transfers that AMLPro saw since this wallet is watched, for at most 30 days."}


@router.put("/watches/{watch_id}/custom-rules")
def put_rules(watch_id: str, payload: RulesIn, user=Depends(get_current_user)):
    """Replace the wallet's rules as a whole, so the saved set is always the one the investigator saw."""
    from app.intel import monitoring
    if len({r.name.casefold() for r in payload.rules}) != len(payload.rules):
        raise HTTPException(status_code=422, detail="Give each rule its own name")
    stamp = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        monitoring.ensure_schema(db)
        monitoring._own_watch(db, watch_id, user)
        before = {r["name"]: r["id"] for r in load(db, watch_id)}
        db.execute("DELETE FROM monitor_custom_rules WHERE watch_id=?", (watch_id,))
        db.executemany("INSERT INTO monitor_custom_rules VALUES (?,?,?,?,?,?,?,?,?)",
                       [(watch_id, i, before.get(r.name) or str(uuid.uuid4()), r.name, int(r.enabled),
                         json.dumps([[c.model_dump() for c in g] for g in r.groups]), user["email"], stamp, r.severity) for i, r in enumerate(payload.rules)])
        audit.record(db, "monitoring.custom_rules_saved", actor=user, target_type="watch", target_id=watch_id,
                     details={"rules": [r.model_dump() for r in payload.rules]})
        return {"rules": load(db, watch_id)}


def categories_of(db, network: str, tenant_id: str):
    """Sourced label categories of an address, read once each."""
    from app.intel.labels import labels_for
    known: dict[str, set] = {}

    def of(address: str) -> set:
        if address not in known:
            known[address] = {x.get("category") for x in labels_for(db, network, [address], tenant_id).get(address, []) if x.get("classification") in LABEL_EVIDENCE}
        return known[address]
    return of


PREVIEW_TRANSFERS = 1000


@router.post("/watches/{watch_id}/custom-rules/preview")
def preview(watch_id: str, payload: RulesIn, user=Depends(get_current_user)):
    """M02-10: how many alerts these rules would have raised on the transfers that are stored for this wallet, in the order of their own times. Nothing is saved."""
    from app.intel import monitor_behaviour, monitoring
    from app.intel.labels import labels_for
    with connect() as db:
        monitoring.ensure_schema(db)
        monitor_behaviour.ensure_schema(db)
        watch = monitoring._own_watch(db, watch_id, user)
        rows = sorted(monitor_behaviour._stored_flow(db, watch_id).values(), key=lambda r: (r["at"], r["key"]))[-PREVIEW_TRANSFERS:]
        of, rules = categories_of(db, watch["network"], watch["tenant_id"]), [{**r.model_dump(), "id": r.name} for r in payload.rules]
        found, met = {r["name"]: [] for r in rules}, set()
        for i, row in enumerate(rows):
            kind, asset, contract = json.loads(row["asset_key"])
            transfer = {"direction": row["direction"], "amount": str(row["amount"]), "asset": asset, "contract": contract, "kind": kind}
            labels = labels_for(db, watch["network"], [row["counterparty"]], watch["tenant_id"]).get(row["counterparty"], [])
            for m in matches(rules, transfer, labels, row["counterparty"] not in met, Flow(rows[:i + 1], of), row):
                found[m["name"]].append(row["tx_hash"])
            met.add(row["counterparty"])
    every = {tx for txs in found.values() for tx in txs}
    return {"transfers": len(rows), "from": rows[0]["at"].isoformat() if rows else None, "to": rows[-1]["at"].isoformat() if rows else None, "alerts": len(every),
            "rules": [{"name": name, "enabled": next(r["enabled"] for r in rules if r["name"] == name), "alerts": len(txs), "transactions": txs[:10]} for name, txs in found.items()],
            "note": "Worked out from the dated transfers that AMLPro stored since this wallet is watched, at most 30 days and 1,000 transfers. An address counts as new at its first transfer in them. "
                    "Later labels are used as they are today."}
