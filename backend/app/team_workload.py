"""Investigator workload for the Super Admin (roadmap S11.5.01).

Counts open work per active user from AMLPro's own records, so work can be shared out. It is not a performance measure: it does not
rate people, compare speed or read what anyone wrote. A case with an assignee counts for the assignee, otherwise for its owner; the
same rule applies to alerts. Work held by people who can no longer sign in is listed as unattended.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends

from app.auth import require_roles
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin", tags=["Super Admin control centre"])
FIELDS = ("open_cases", "pending_review", "high_priority_cases", "open_tasks", "overdue_tasks", "open_alerts", "overdue_alerts")
NOTE = "Open work counted from AMLPro's records. This shows who holds the work now; it does not measure performance."


def build(db, tenant: str, today: date | None = None) -> dict:
    from app.case_tasks import ensure_schema as ensure_tasks
    from app.intel import alert_escalation, monitoring
    ensure_tasks(db)
    monitoring.ensure_schema(db)
    people = {r["id"]: {"email": r["email"], "name": r["display_name"], "role": r["role"], "active": bool(r["is_active"]), **dict.fromkeys(FIELDS, 0)}
              for r in db.execute("SELECT id,email,display_name,role,is_active FROM users WHERE tenant_id=?", (tenant,))}
    unassigned = dict.fromkeys(FIELDS, 0)

    def add(sql: str, params: tuple):
        for r in db.execute(sql, params):
            row = people.get(r["who"], unassigned)
            for field in FIELDS:
                if field in r.keys():
                    row[field] += r[field] or 0
    add("""SELECT COALESCE(NULLIF(assigned_user_id,''),owner_user_id) AS who, COUNT(*) AS open_cases, SUM(status='pending_review') AS pending_review,
                  SUM(priority IN ('high','critical')) AS high_priority_cases FROM cases WHERE tenant_id=? AND status<>'closed' GROUP BY who""", (tenant,))
    add("""SELECT t.assignee_user_id AS who, COUNT(*) AS open_tasks, SUM(t.due_date<>'' AND t.due_date<?) AS overdue_tasks FROM case_tasks t
           JOIN cases c ON c.id=t.case_id WHERE c.tenant_id=? AND c.status<>'closed' AND t.status='open' GROUP BY who""",
        ((today or date.today()).isoformat(), tenant))
    late, params = alert_escalation.overdue_clause()
    add(f"""SELECT COALESCE(NULLIF(assigned_user_id,''),owner_user_id) AS who, COUNT(*) AS open_alerts, SUM(CASE WHEN {late} THEN 1 ELSE 0 END) AS overdue_alerts
            FROM monitor_alerts WHERE tenant_id=? AND status<>'resolved' GROUP BY who""", (*params, tenant))
    rows = sorted(people.values(), key=lambda p: (-(p["overdue_alerts"] + p["overdue_tasks"]), -(p["open_cases"] + p["open_tasks"] + p["open_alerts"]), p["email"]))
    holds = lambda p: any(p[f] for f in FIELDS)  # noqa: E731
    return {"people": [p for p in rows if p["active"]], "unattended": [p for p in rows if not p["active"] and holds(p)],
            "unassigned": unassigned if holds(unassigned) else None, "note": NOTE}


@router.get("/workload")
def workload(user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        return build(db, user.get("tenant_id", "default"))
