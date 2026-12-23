"""Time-limited mutes for noisy Monitor alerts (roadmap S6.9.04).

A mute covers one alert type on one watched wallet, needs a reason and ends by itself. Muted alerts are still recorded, as
resolved with the mute attached, so nothing disappears from the history; only the notification and the open item are skipped.
High and critical alerts and coverage gaps cannot be muted.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/monitoring", tags=["monitoring"])
MAX_DAYS = 30
MUTEABLE_SEVERITIES = ("low", "medium")
NEVER_MUTED = ("coverage_gap", "domain_changed")   # domain watches have their own lifecycle


def ensure_table(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_mutes (
        watch_id TEXT NOT NULL, alert_type TEXT NOT NULL, tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
        reason TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL, muted_until TEXT NOT NULL,
        PRIMARY KEY (watch_id, alert_type))""")


def can_mute(alert_type: str, severity: str) -> bool:
    return severity in MUTEABLE_SEVERITIES and alert_type not in NEVER_MUTED


def active(db, watch_id: str, alert_type: str, severity: str, now: datetime | None = None) -> dict | None:
    """The mute that applies right now. Severity is checked again, in case a type became more serious after muting."""
    if not can_mute(alert_type, severity):
        return None
    row = db.execute("SELECT reason, muted_until, created_by FROM monitor_mutes WHERE watch_id=? AND alert_type=? AND muted_until>?",
                     (watch_id, alert_type, (now or datetime.now(timezone.utc)).isoformat())).fetchone()
    return dict(row) if row else None


class MuteIn(BaseModel):
    model_config = {"extra": "forbid"}
    days: int = Field(ge=1, le=MAX_DAYS)
    reason: str = Field(min_length=5, max_length=500)


def _authorise(owner_user_id: str, tenant_id: str, user: dict) -> None:
    if tenant_id != user.get("tenant_id", "default") or (owner_user_id != user["id"] and user["role"] != SUPER_ADMIN):
        raise HTTPException(status_code=403, detail="Only the owner of the watched wallet or a Super Admin can mute its alerts")


@router.put("/alerts/{alert_id}/mute")
def mute_alert_type(alert_id: str, payload: MuteIn, user=Depends(get_current_user)):
    from app.intel import monitoring
    reason = payload.reason.strip()
    if len(reason) < 5:
        raise HTTPException(status_code=422, detail="Give a reason for the mute")
    now = datetime.now(timezone.utc)
    until = (now + timedelta(days=payload.days)).isoformat()
    with connect() as db:
        monitoring.ensure_schema(db)
        alert = monitoring._get_alert(db, alert_id, user)
        _authorise(alert["owner_user_id"], alert["tenant_id"], user)
        if not can_mute(alert["alert_type"], monitoring.ALERT_TYPES.get(alert["alert_type"], "high")):
            raise HTTPException(status_code=422, detail="High and critical alerts, coverage gaps and domain changes cannot be muted")
        db.execute("INSERT OR REPLACE INTO monitor_mutes VALUES (?,?,?,?,?,?,?,?)",
                   (alert["watch_id"], alert["alert_type"], alert["tenant_id"], alert["owner_user_id"], reason,
                    user.get("email") or user["id"], now.isoformat(), until))
        audit.record(db, "monitoring.alert_type_muted", actor=user, target_type="alert", target_id=alert_id,
                     details={"watch_id": alert["watch_id"], "alert_type": alert["alert_type"], "muted_until": until, "reason": reason})
    return {"watch_id": alert["watch_id"], "alert_type": alert["alert_type"], "muted_until": until, "reason": reason}


@router.get("/mutes")
def list_mutes(user=Depends(get_current_user)):
    from app.intel import monitoring
    with connect() as db:
        monitoring.ensure_schema(db)
        rows = db.execute("""SELECT m.watch_id, m.alert_type, m.reason, m.created_by, m.created_at, m.muted_until, w.network, w.address,
                (SELECT COUNT(*) FROM monitor_alerts a WHERE a.watch_id=m.watch_id AND a.alert_type=m.alert_type
                 AND a.created_at>=m.created_at AND json_extract(a.details_json,'$.muted.muted_until') IS NOT NULL) AS muted_alerts
            FROM monitor_mutes m JOIN watchlist w ON w.id=m.watch_id
            WHERE m.tenant_id=? AND (m.owner_user_id=? OR ?) AND m.muted_until>? ORDER BY m.muted_until LIMIT 200""",
                          (user.get("tenant_id", "default"), user["id"], user["role"] == SUPER_ADMIN,
                           datetime.now(timezone.utc).isoformat())).fetchall()
    return {"items": [dict(r) for r in rows], "max_days": MAX_DAYS,
            "note": "Muted alerts are recorded as resolved and send no notification. High and critical alerts are never muted."}


@router.delete("/mutes/{watch_id}/{alert_type}")
def remove_mute(watch_id: str, alert_type: str, user=Depends(get_current_user)):
    from app.intel import monitoring
    with connect() as db:
        monitoring.ensure_schema(db)
        row = db.execute("SELECT * FROM monitor_mutes WHERE watch_id=? AND alert_type=? AND tenant_id=?",
                         (watch_id, alert_type, user.get("tenant_id", "default"))).fetchone()
        if row is None or (row["owner_user_id"] != user["id"] and user["role"] != SUPER_ADMIN):
            raise HTTPException(status_code=404, detail="Mute not found")
        db.execute("DELETE FROM monitor_mutes WHERE watch_id=? AND alert_type=?", (watch_id, alert_type))
        audit.record(db, "monitoring.alert_type_unmuted", actor=user, target_type="watch", target_id=watch_id,
                     details={"alert_type": alert_type, "muted_until": row["muted_until"]})
    return {"watch_id": watch_id, "alert_type": alert_type, "muted": False}
