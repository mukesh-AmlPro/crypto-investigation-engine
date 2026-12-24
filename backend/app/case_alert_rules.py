"""Case-specific alert deadlines and escalation person (roadmap S6.18.02).

A case can have its own acknowledgement deadline, the lowest alert severity it covers, and one person to tell when a linked alert is not
acknowledged in time. Alerts below that severity keep the organisation's default deadlines (S6.18.01). The deadline counts from when the
alert was raised. The person must be an active member of the same organisation who can open the case; this is checked when they are chosen
and again before each escalation, so someone who has lost access is told nothing. Escalation uses the existing reminder e-mail only, and
only for people who turned alert e-mail on. A closed case does not escalate. People on the case can acknowledge its alerts here.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.base import now_iso
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
MAX_ALERTS = 100
NOTE = ("The deadline counts from when an alert was raised. Alerts added to this case stay open until someone acknowledges them. Reminders go "
        "by e-mail only to people who turned alert e-mail on at that severity; every escalation is shown here and in the audit log. "
        "An alert escalates automatically once, and a closed case does not escalate.")


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS case_alert_rules (
        case_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, ack_hours REAL NOT NULL,
        min_severity TEXT NOT NULL CHECK(min_severity IN ('low','medium','high','critical')),
        person_user_id TEXT, updated_by TEXT NOT NULL, updated_at TEXT NOT NULL)""")


def for_cases(db, case_ids: set[str]) -> dict[str, dict]:
    """Rule and state of each case: {"closed": bool, "ack_hours": None or hours, ...}."""
    ensure_schema(db)
    marks = ",".join("?" * len(case_ids))
    return {r["id"]: {**dict(r), "closed": r["status"] == "closed"} for r in db.execute(
        f"""SELECT c.*, r.ack_hours, r.min_severity, r.person_user_id FROM cases c LEFT JOIN case_alert_rules r ON r.case_id=c.id
            WHERE c.id IN ({marks})""", tuple(case_ids))} if case_ids else {}


def covers(severity: str, case: dict | None) -> bool:
    return bool(case and case["ack_hours"] and not case["closed"] and RANK[severity] >= RANK[case["min_severity"]])


def hours_for(severity: str, case: dict | None) -> float | None:
    from app.intel.alert_escalation import due_hours
    if case and case["closed"]:
        return None
    return case["ack_hours"] if covers(severity, case) else due_hours(severity)


def _candidates(db, case) -> list:
    """Active members of the case's organisation who can open it: owner, assignee, reviewer, people it is shared with, Super Admins."""
    from app.case_members import ensure_schema as ensure_members
    ensure_members(db)
    return db.execute("""SELECT id, email FROM users WHERE tenant_id=? AND is_active=1 AND (id IN (?,?,?) OR role=?
                         OR id IN (SELECT user_id FROM case_members WHERE case_id=?)) ORDER BY lower(email)""",
                      (case["tenant_id"], case["owner_user_id"], case["assigned_user_id"], case["reviewer_user_id"], SUPER_ADMIN, case["id"])).fetchall()


def person(db, case: dict | None):
    """The escalation person, if they may still be told about this case."""
    return next((u for u in _candidates(db, case) if u["id"] == case["person_user_id"]), None) if case and case["person_user_id"] else None


class RuleIn(BaseModel):
    model_config = {"extra": "forbid"}
    ack_hours: float = Field(ge=0.25, le=168, allow_inf_nan=False)   # well inside the 14 days that automatic escalation looks back
    min_severity: Literal["low", "medium", "high", "critical"] = "high"
    person_email: str = Field(default="", max_length=254)


def _view(db, case_id: str, user: dict) -> dict:
    from app.case_management import can_edit_case
    from app.intel import alert_escalation, monitoring
    monitoring.ensure_schema(db)
    case = for_cases(db, {case_id})[case_id]
    saved = db.execute("SELECT r.*, u.email FROM case_alert_rules r LEFT JOIN users u ON u.id=r.person_user_id WHERE r.case_id=?", (case_id,)).fetchone()
    people = _candidates(db, case)
    ids, editor = {u["id"] for u in people}, can_edit_case(case, user)
    rows = [dict(r) for r in db.execute("""SELECT id, title, severity, status, network, address, created_at, case_id FROM monitor_alerts
        WHERE case_id=? AND tenant_id=? ORDER BY status='open' DESC, created_at DESC, id LIMIT ?""", (case_id, case["tenant_id"], MAX_ALERTS + 1))]
    states = alert_escalation.for_alerts(db, rows[:MAX_ALERTS])
    return {"case_id": case_id, "closed": case["closed"], "can_edit": editor and not case["closed"],
            "can_acknowledge": not case["closed"] and (editor or bool(saved and saved["person_user_id"] == user["id"])),
            "rule": saved and {"ack_hours": saved["ack_hours"], "min_severity": saved["min_severity"], "person_email": saved["email"],
                               "person_can_open": saved["person_user_id"] in ids if saved["person_user_id"] else None,
                               "updated_by": saved["updated_by"], "updated_at": saved["updated_at"]},
            "defaults": {s: alert_escalation.due_hours(s) for s in alert_escalation.DEFAULT_HOURS},
            "people": [u["email"] for u in people] if editor else [],
            "alerts": [{**r, "escalation": states[r["id"]]} for r in rows[:MAX_ALERTS]], "more_alerts": len(rows) > MAX_ALERTS, "note": NOTE}


def _editable(db, case_id: str, user: dict):
    """The case, locked for a change, or 404/409 like the other case routes."""
    from app.case_management import ensure_case
    from app.intel import monitoring
    monitoring.ensure_schema(db)
    db.commit()
    ensure_case(db, case_id, user)
    db.execute("BEGIN IMMEDIATE")
    case = ensure_case(db, case_id, user)
    if case["status"] == "closed":
        raise HTTPException(status_code=409, detail="Closed cases must be reopened before editing")
    return case


@router.get("/{case_id}/alert-rule")
def get_rule(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        return _view(db, case_id, user)


@router.put("/{case_id}/alert-rule")
def put_rule(case_id: str, payload: RuleIn, user=Depends(get_current_user)):
    from app.case_management import record_event
    with connect() as db:
        case = _editable(db, case_id, user)
        email = payload.person_email.strip().lower()
        chosen = next((u for u in _candidates(db, case) if u["email"].lower() == email), None) if email else None
        if email and chosen is None:   # the same answer for unknown, inactive, other-organisation and no-access people
            raise HTTPException(status_code=422, detail="Choose an active member of your organisation who can open this case")
        old = db.execute("SELECT ack_hours, min_severity, person_user_id FROM case_alert_rules WHERE case_id=?", (case_id,)).fetchone()
        db.execute("INSERT OR REPLACE INTO case_alert_rules VALUES (?,?,?,?,?,?,?)", (
            case_id, case["tenant_id"], payload.ack_hours, payload.min_severity, chosen and chosen["id"], user["email"], now_iso()))
        record_event(db, case_id, "alert_rule_saved", user["email"], {
            "ack_hours": payload.ack_hours, "min_severity": payload.min_severity, "person_user_id": chosen and chosen["id"],
            "previous": dict(old) if old else None}, user=user)
        return _view(db, case_id, user)


@router.delete("/{case_id}/alert-rule")
def delete_rule(case_id: str, user=Depends(get_current_user)):
    """Back to the organisation's default deadlines."""
    from app.case_management import record_event
    with connect() as db:
        _editable(db, case_id, user)
        old = db.execute("SELECT ack_hours, min_severity, person_user_id FROM case_alert_rules WHERE case_id=?", (case_id,)).fetchone()
        if old is None:
            raise HTTPException(status_code=404, detail="This case has no alert rule of its own")
        db.execute("DELETE FROM case_alert_rules WHERE case_id=?", (case_id,))
        record_event(db, case_id, "alert_rule_removed", user["email"], {"previous": dict(old)}, user=user)
        return _view(db, case_id, user)


@router.post("/{case_id}/alerts/{alert_id}/acknowledge")
def acknowledge(case_id: str, alert_id: str, user=Depends(get_current_user)):
    """Acknowledge an alert in this case: anyone who can edit the case, or its escalation person while they can open it."""
    from app.case_management import ensure_case, record_event
    from app.intel import monitoring
    with connect() as db:
        monitoring.ensure_schema(db)
        db.commit()
        ensure_case(db, case_id, user, allow_reviewer=True)
        db.execute("BEGIN IMMEDIATE")
        view = _view(db, case_id, user)
        if view["closed"]:
            raise HTTPException(status_code=409, detail="Closed cases must be reopened before editing")
        if not view["can_acknowledge"]:
            raise HTTPException(status_code=403, detail="Only people who can edit this case, or its escalation person, can acknowledge its alerts")
        row = db.execute("SELECT status FROM monitor_alerts WHERE id=? AND case_id=? AND tenant_id=?",
                         (alert_id, case_id, user.get("tenant_id", "default"))).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        if row["status"] != "open":
            raise HTTPException(status_code=409, detail="This alert is no longer open")
        db.execute("UPDATE monitor_alerts SET status='acknowledged', updated_at=? WHERE id=?", (now_iso(), alert_id))
        record_event(db, case_id, "alert_acknowledged", user["email"], {"alert_id": alert_id}, user=user)
        audit.record(db, "monitoring.alert_updated", actor=user, target_type="alert", target_id=alert_id,
                     details={"status": "acknowledged", "case_id": case_id})
        return _view(db, case_id, user)
