"""Feature switches per module (roadmap S11.4).

The Super Admin can turn optional modules off for the organisation, for example while a module is being reviewed,
when a provider it depends on is down, or when the organisation does not want it. Core investigation (wallet,
transaction, tracing, screening, sanctions, cases, audit, sign-in, administration) cannot be turned off.

* Enforced on the server: every route of a module that is off answers 403 with code "module_disabled".
  Hiding the menu item in the dashboard is only a convenience.
* AMLPRO_DISABLED_MODULES (comma-separated module keys) turns modules off for everyone, whatever the setting
  says; the dashboard shows those as "off by server configuration" and they cannot be turned on there.
* Every change is written to the audit trail, needs a recent sign-in, and keeps who changed it and when.
"""
from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_recent_authentication, require_roles
from app.chains.base import now_iso
from app.db import connect
from app.roles import SUPER_ADMIN

MODULES: dict[str, dict] = {
    "osint": {"name": "OSINT: public sources", "page": "osint",
              "about": "Website records, public wallet mentions and authorised document comparisons."},
    "customers": {"name": "Customers", "page": "customers", "about": "Group and screen a customer's addresses."},
    "analytics": {"name": "Analytics", "page": "analytics", "about": "Charts of screening, searches, alerts and cases."},
    "case_ai": {"name": "Case assistant (LLM)", "page": None, "about": "AI summary of a case's findings."},
    "risk_rules": {"name": "Custom risk rules", "page": None, "about": "Organisation rules added to screening results."},
    "alert_channels": {"name": "Alert channels", "page": None, "about": "Slack, Discord, Telegram and webhook delivery."},
    "safe_monitor": {"name": "Safe multisig monitor", "page": "safe", "about": "Read-only Safe owners, queue and review."},
    "scam_network": {"name": "Scam network analysis", "page": "scam", "about": "Shared destinations of several victims."},
    "playbooks": {"name": "Investigation playbooks", "page": "playbooks", "about": "Step-by-step investigation guides."},
    "defi": {"name": "DeFi intelligence", "page": None, "about": "Swap, liquidity and pool decoding."},
    "canvas_export": {"name": "Fund-flow canvas PDF export", "page": None, "about": "Server-side PDF of the canvas."},
}
router = APIRouter(tags=["Feature switches"])


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS feature_flags (
        tenant_id TEXT NOT NULL, module TEXT NOT NULL, enabled INTEGER NOT NULL,
        updated_by TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (tenant_id, module))""")


def server_disabled() -> set[str]:
    return {m.strip() for m in os.getenv("AMLPRO_DISABLED_MODULES", "").split(",") if m.strip() in MODULES}


def states(db, tenant_id: str) -> dict[str, dict]:
    ensure_schema(db)
    rows = {r["module"]: r for r in db.execute("SELECT * FROM feature_flags WHERE tenant_id=?", (tenant_id,)).fetchall()}
    forced = server_disabled()
    out = {}
    for key, meta in MODULES.items():
        r = rows.get(key)
        setting = bool(r["enabled"]) if r else True
        out[key] = {**meta, "key": key, "enabled": setting and key not in forced, "setting": setting,
                    "server_disabled": key in forced, "updated_by": r["updated_by"] if r else None,
                    "updated_at": r["updated_at"] if r else None}
    return out


def is_enabled(db, tenant_id: str, module: str) -> bool:
    if module in server_disabled():
        return False
    ensure_schema(db)
    r = db.execute("SELECT enabled FROM feature_flags WHERE tenant_id=? AND module=?", (tenant_id, module)).fetchone()
    return bool(r["enabled"]) if r else True


def module_guard(module: str):
    """Router dependency: 403 for every route of the module while it is off for the caller's organisation."""
    if module not in MODULES:
        raise ValueError(module)

    def check(user=Depends(get_current_user)):
        with connect() as db:
            if not is_enabled(db, user.get("tenant_id", "default"), module):
                raise HTTPException(status_code=403, detail={
                    "code": "module_disabled", "module": module,
                    "message": f"{MODULES[module]['name']} is turned off by your administrator."})
        return True
    return Depends(check)


@router.get("/api/v1/features")
def list_features(user=Depends(get_current_user)):
    """Which optional modules are on, for the signed-in user's organisation (used to hide menu items)."""
    with connect() as db:
        s = states(db, user.get("tenant_id", "default"))
    if user.get("role") == SUPER_ADMIN:
        return {"modules": list(s.values())}
    return {"modules": [{k: v[k] for k in ("key", "name", "page", "enabled")} for v in s.values()]}


class FlagIn(BaseModel):
    model_config = {"extra": "forbid"}
    enabled: bool
    reason: str = Field(default="", max_length=300)


@router.put("/api/v1/admin/features/{module}")
def set_feature(module: str, payload: FlagIn, user=Depends(require_roles(SUPER_ADMIN)),
                _step_up=Depends(require_recent_authentication)):
    if module not in MODULES:
        raise HTTPException(status_code=404, detail="Unknown module")
    tenant = user.get("tenant_id", "default")
    with connect() as db:
        ensure_schema(db)
        db.execute("""INSERT INTO feature_flags (tenant_id,module,enabled,updated_by,updated_at) VALUES (?,?,?,?,?)
                      ON CONFLICT(tenant_id,module) DO UPDATE SET enabled=excluded.enabled, updated_by=excluded.updated_by,
                      updated_at=excluded.updated_at""", (tenant, module, int(payload.enabled), user["email"], now_iso()))
        audit.record(db, "features.updated", actor=user, target_type="module", target_id=module,
                     details={"enabled": payload.enabled, "reason": payload.reason})
        return states(db, tenant)[module]
