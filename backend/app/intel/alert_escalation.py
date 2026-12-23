"""Alert acknowledgement deadlines and escalation (roadmap S6.18.01).

A critical alert should be acknowledged within 4 hours and a high alert within 24 (AMLPRO_ALERT_DUE_CRITICAL_HOURS,
AMLPRO_ALERT_DUE_HIGH_HOURS). An open alert past its deadline is shown as overdue and escalated once: the escalation is audited,
and the alert's owner, its assignee and the organisation's Super Admins get one reminder e-mail between them per run, if they turned
alert e-mail on. Anyone who can see an open alert can also escalate it by hand with a reason. Escalation never changes the alert's
status, severity or any risk score, and reopening does not start a second automatic escalation.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.roles import SUPER_ADMIN

log = logging.getLogger("amlpro.monitoring")
router = APIRouter(prefix="/monitoring", tags=["monitoring"])
DEFAULT_HOURS = {"critical": 4.0, "high": 24.0}
LOOKBACK = timedelta(days=14)       # an old backlog is shown as overdue but does not cause a burst of e-mail
BATCH = 200


def due_hours(severity: str) -> float | None:
    if severity not in DEFAULT_HOURS:
        return None
    try:
        hours = float(os.getenv(f"AMLPRO_ALERT_DUE_{severity.upper()}_HOURS", ""))
    except ValueError:
        return DEFAULT_HOURS[severity]
    return hours if 0.25 <= hours <= 720 else DEFAULT_HOURS[severity]


def ensure_table(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_escalations (
        alert_id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('overdue','manual')), reason TEXT NOT NULL,
        escalated_by TEXT NOT NULL, escalated_at TEXT NOT NULL)""")


def state(alert: dict, escalation: dict | None = None, now: datetime | None = None) -> dict:
    """Deadline of one alert. Only open high and critical alerts can be overdue."""
    hours, now = due_hours(alert["severity"]), now or datetime.now(timezone.utc)
    due = datetime.fromisoformat(alert["created_at"]) + timedelta(hours=hours) if hours else None
    waiting = due is not None and alert["status"] == "open"
    return {"due_at": due.isoformat() if waiting else None, "overdue": bool(waiting and now >= due),
            "escalated_at": escalation["escalated_at"] if escalation else None, "kind": escalation["kind"] if escalation else None,
            "reason": escalation["reason"] if escalation else None, "by": escalation["escalated_by"] if escalation else None}


def for_alerts(db, alerts: list[dict]) -> dict:
    marks = ",".join("?" * len(alerts))
    found = {r["alert_id"]: dict(r) for r in db.execute(f"SELECT * FROM monitor_escalations WHERE alert_id IN ({marks})",
                                                       [a["id"] for a in alerts])} if alerts else {}
    return {a["id"]: state(a, found.get(a["id"])) for a in alerts}


def overdue_clause(now: datetime | None = None) -> tuple[str, list]:
    now = now or datetime.now(timezone.utc)
    parts, params = [], []
    for severity in DEFAULT_HOURS:
        parts.append("(severity=? AND created_at<=?)")
        params += [severity, (now - timedelta(hours=due_hours(severity))).isoformat()]
    return "status='open' AND (" + " OR ".join(parts) + ")", params


def _recipients(db, alert) -> list[str]:
    """People who should act and who turned alert e-mail on at this severity."""
    from app.intel.monitoring import SEVERITY
    rows = db.execute("""SELECT u.email, p.min_severity FROM users u JOIN notification_prefs p ON p.user_id=u.id
                         WHERE u.is_active=1 AND u.tenant_id=? AND p.email_enabled=1 AND (u.id IN (?,?) OR u.role=?)""",
                      (alert["tenant_id"], alert["owner_user_id"], alert["assigned_user_id"], SUPER_ADMIN)).fetchall()
    return sorted({r["email"] for r in rows if SEVERITY[alert["severity"]] >= SEVERITY[r["min_severity"]]})


def _send(letters: dict[str, list[dict]]) -> int:
    from app.auth import _send_email, smtp_configured
    from app.intel.monitoring import dashboard_url
    if not letters or not smtp_configured():
        return 0
    sent, base = 0, dashboard_url()
    for email, alerts in letters.items():
        lines = [f"- [{a['severity']}] {a['title']} ({a['network']} {a['address']}), raised {a['created_at'][:16]} UTC. {a['reason']}"
                 + (f"\n  {base}?alert={a['id']}#watchlist" if base else "") for a in alerts[:20]]
        if len(alerts) > 20:
            lines.append(f"- and {len(alerts) - 20} more")
        try:
            _send_email(email, f"AMLPro: {len(alerts)} alert(s) need attention",
                        "These alerts are still open and were escalated:\n" + "\n".join(lines) +
                        "\n\nAcknowledge an alert to show that someone is looking at it. An alert is a lead to check, not a finding.")
            sent += 1
        except Exception as exc:  # noqa: BLE001  e-mail is best effort; the alert stays marked in the app
            log.warning("escalation email failed: %s", type(exc).__name__)
    return sent


def escalate_overdue(now: datetime | None = None) -> dict:
    """Escalate each overdue alert once. Runs after every monitoring cycle."""
    from app.intel import monitoring
    now = now or datetime.now(timezone.utc)
    letters: dict[str, list[dict]] = {}
    clause, params = overdue_clause(now)
    with connect() as db:
        monitoring.ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        rows = [dict(r) for r in db.execute(f"""SELECT * FROM monitor_alerts WHERE {clause} AND created_at>=?
                    AND id NOT IN (SELECT alert_id FROM monitor_escalations) ORDER BY created_at LIMIT ?""",
                    (*params, (now - LOOKBACK).isoformat(), BATCH))]
        for a in rows:
            a["reason"] = f"Not acknowledged within {due_hours(a['severity']):g} hours."
            db.execute("INSERT INTO monitor_escalations VALUES (?,?,?,?,?)", (a["id"], "overdue", a["reason"], "system:monitoring", now.isoformat()))
            audit.record(db, "monitoring.alert_escalated", actor={"email": "system:monitoring"}, tenant_id=a["tenant_id"], target_type="alert",
                         target_id=a["id"], details={"kind": "overdue", "severity": a["severity"]})
            for email in _recipients(db, a):
                letters.setdefault(email, []).append(a)
    return {"escalated": len(rows), "emails": _send(letters)}


class EscalateIn(BaseModel):
    model_config = {"extra": "forbid"}
    reason: str = Field(min_length=5, max_length=300)


@router.post("/alerts/{alert_id}/escalate")
def escalate(alert_id: str, payload: EscalateIn, user=Depends(get_current_user)):
    from app.intel import monitoring
    reason = " ".join(payload.reason.split())
    if len(reason) < 5:
        raise HTTPException(status_code=422, detail="Say why this alert needs attention")
    stamp = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        monitoring.ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        alert = dict(monitoring._get_alert(db, alert_id, user))
        if alert["status"] == "resolved":
            raise HTTPException(status_code=409, detail="Reopen the alert before escalating it")
        earlier = db.execute("SELECT kind FROM monitor_escalations WHERE alert_id=?", (alert_id,)).fetchone()
        if earlier and earlier["kind"] == "manual":
            raise HTTPException(status_code=409, detail="This alert is already escalated")
        db.execute("INSERT OR REPLACE INTO monitor_escalations VALUES (?,?,?,?,?)", (alert_id, "manual", reason, user["email"], stamp))
        audit.record(db, "monitoring.alert_escalated", actor=user, target_type="alert", target_id=alert_id, details={"kind": "manual", "reason": reason})
        alert["reason"] = f"Escalated by {user['email']}: {reason}"
        letters = {email: [alert] for email in _recipients(db, alert) if email != user["email"]}
        result = for_alerts(db, [alert])[alert_id]
    return {"alert_id": alert_id, "escalation": result, "emails": _send(letters)}
