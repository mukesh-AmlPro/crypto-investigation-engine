"""Investigator-written alert rules for a watched wallet (roadmap S6.16.01 rule builder, S6.16.02 AND/OR combinations).

A rule is a list of groups: every condition in a group must hold (AND), and one matching group is enough (OR). Conditions look
at one new transfer only: direction, amount, asset, the sourced label category of the other address, and whether that address is
new to the wallet. A value the source did not provide never matches, so a missing amount cannot trigger or satisfy a limit.

All rules that match one transfer are listed in a single medium alert (custom_rule). Rules never change a risk score.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal, Union

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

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


Condition = Annotated[Union[Direction, Amount, Asset, Label, NewCounterparty], Field(discriminator="field")]


class Rule(_Strict):
    name: str = Field(min_length=3, max_length=80)
    enabled: bool = True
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


def load(db, watch_id: str) -> list[dict]:
    return [{"id": r["id"], "name": r["name"], "enabled": bool(r["enabled"]), "groups": json.loads(r["groups_json"])}
            for r in db.execute("SELECT * FROM monitor_custom_rules WHERE watch_id=? ORDER BY position", (watch_id,))]


def _holds(c: dict, transfer: dict, labels: list[dict], is_new: bool) -> bool:
    field, value = c["field"], c["value"]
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
    return "new counterparty" if c["value"] else "known counterparty"


def matches(rules: list[dict], transfer: dict, labels: list[dict], is_new: bool) -> list[dict]:
    out = []
    for rule in rules:
        if not rule["enabled"]:
            continue
        group = next((g for g in rule["groups"] if all(_holds(c, transfer, labels, is_new) for c in g)), None)
        if group:
            out.append({"id": rule["id"], "name": rule["name"], "matched": [describe(c) for c in group]})
    return out


@router.get("/watches/{watch_id}/custom-rules")
def get_rules(watch_id: str, user=Depends(get_current_user)):
    from app.intel import monitoring
    with connect() as db:
        monitoring.ensure_schema(db)
        monitoring._own_watch(db, watch_id, user)
        return {"rules": load(db, watch_id), "max_rules": MAX_RULES, "categories": CATEGORIES,
                "note": "Conditions joined by AND must all hold; OR starts a new group. A missing amount never matches."}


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
        db.executemany("INSERT INTO monitor_custom_rules VALUES (?,?,?,?,?,?,?,?)",
                       [(watch_id, i, before.get(r.name) or str(uuid.uuid4()), r.name, int(r.enabled),
                         json.dumps([[c.model_dump() for c in g] for g in r.groups]), user["email"], stamp) for i, r in enumerate(payload.rules)])
        audit.record(db, "monitoring.custom_rules_saved", actor=user, target_type="watch", target_id=watch_id,
                     details={"rules": [r.model_dump() for r in payload.rules]})
        return {"rules": load(db, watch_id)}
