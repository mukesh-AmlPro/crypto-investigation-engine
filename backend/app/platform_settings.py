"""Platform settings the Super Admin can change at runtime (quotas, limits).

Values are stored in SQLite, validated against a fixed schema, and every change
is written to the tamper-evident audit trail. Unknown keys are rejected.
"""
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import audit
from app.auth import require_recent_authentication, require_roles
from app.chains.base import now_iso
from app.db import connect
from app.roles import SUPER_ADMIN

# key -> (default, minimum, maximum, description)
SETTINGS = {
    "history_downloads_per_month": (3, 0, 10_000,
                                    "Successful wallet-history downloads each Investigator may make per calendar month (UTC)."),
    "history_max_addresses_per_request": (5, 1, 50,
                                          "Maximum unique wallet addresses in one history preview or download."),
    "history_max_pages_per_address": (10, 1, 40,
                                      "History pages (about 50 transfers each) retrieved per address for a download."),
    "share_max_days": (30, 0, 90, "Longest lifetime of a read-only investigation share link, in days. 0 turns sharing off."),
}

router = APIRouter(prefix="/api/v1/admin/settings", tags=["Super Admin settings"])


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS platform_settings (
        key TEXT PRIMARY KEY,
        value_json TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        updated_by TEXT NOT NULL
    )""")


def get(key: str, db=None) -> int:
    if key not in SETTINGS:
        raise KeyError(key)
    owns = db is None
    db = db or connect()
    try:
        ensure_schema(db)
        row = db.execute("SELECT value_json FROM platform_settings WHERE key=?", (key,)).fetchone()
    finally:
        if owns:
            db.close()
    return json.loads(row[0]) if row else SETTINGS[key][0]


def all_settings(db=None) -> list[dict]:
    owns = db is None
    db = db or connect()
    try:
        ensure_schema(db)
        stored = {r[0]: r for r in db.execute("SELECT key, value_json, updated_at, updated_by FROM platform_settings")}
    finally:
        if owns:
            db.close()
    out = []
    for key, (default, low, high, text) in SETTINGS.items():
        row = stored.get(key)
        out.append({"key": key, "value": json.loads(row[1]) if row else default, "default": default,
                    "minimum": low, "maximum": high, "description": text,
                    "updated_at": row[2] if row else None, "updated_by": row[3] if row else None})
    return out


class SettingsUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    values: dict[str, int]


@router.get("")
def read_settings(user=Depends(require_roles(SUPER_ADMIN))):
    return {"items": all_settings()}


@router.put("")
def update_settings(payload: SettingsUpdate, user=Depends(require_roles(SUPER_ADMIN)),
                    _step_up=Depends(require_recent_authentication)):
    if not payload.values:
        raise HTTPException(status_code=400, detail="No settings supplied")
    for key, value in payload.values.items():
        if key not in SETTINGS:
            raise HTTPException(status_code=422, detail=f"Unknown setting: {key}")
        _, low, high, _ = SETTINGS[key]
        if isinstance(value, bool) or not low <= value <= high:
            raise HTTPException(status_code=422, detail=f"{key} must be between {low} and {high}")
    with connect() as db:
        ensure_schema(db)
        before = {s["key"]: s["value"] for s in all_settings(db)}
        timestamp = now_iso()
        for key, value in payload.values.items():
            db.execute("""INSERT INTO platform_settings (key, value_json, updated_at, updated_by) VALUES (?,?,?,?)
                          ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,
                          updated_at=excluded.updated_at, updated_by=excluded.updated_by""",
                       (key, json.dumps(value), timestamp, user["email"]))
        audit.record(db, "settings.updated", actor=user, target_type="platform", target_id="settings",
                     details={"changes": {k: {"from": before.get(k), "to": v} for k, v in payload.values.items()}})
        items = all_settings(db)
    return {"items": items}
