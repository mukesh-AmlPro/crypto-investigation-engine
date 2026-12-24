"""Investigator home (roadmap S11.9).

One summary for the signed-in user, built only from their own visible work: open cases by status, recently updated
cases, open and overdue tasks/legal deadlines, open alerts by severity, saved searches and this month's plan usage.
Counts come straight from AMLPro's records; nothing is estimated. No provider is called.
"""
from datetime import date

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/home", tags=["Investigator home"])


def _table(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None


@router.get("")
def home(user=Depends(get_current_user)):
    from app.case_members import ensure_schema as ensure_members
    from app.workspace_search import _case_scope
    out: dict = {}
    with connect() as db:
        ensure_members(db)
        scope, params = _case_scope(user)
        out["cases_by_status"] = {r[0]: r[1] for r in db.execute(f"SELECT c.status, COUNT(*) FROM cases c WHERE {scope} GROUP BY c.status", params)}
        out["recent_cases"] = [dict(r) for r in db.execute(
            f"SELECT c.id, c.title, c.status, c.priority, c.updated_at FROM cases c WHERE {scope} ORDER BY c.updated_at DESC LIMIT 5", params)]
        if _table(db, "case_tasks"):
            rows = db.execute(f"""SELECT t.due_date FROM case_tasks t JOIN cases c ON c.id=t.case_id WHERE {scope}
                                  AND t.status='open' AND t.assignee_user_id=?""", (*params, user["id"])).fetchall()
            today = date.today().isoformat()
            out["my_open_tasks"] = len(rows)
            out["my_overdue_tasks"] = sum(1 for r in rows if r[0] and r[0] < today)
        if _table(db, "monitor_alerts"):
            from app.intel.monitoring import _alert_scope
            where, ap = _alert_scope(user)
            out["open_alerts_by_severity"] = {r[0]: r[1] for r in db.execute(
                f"SELECT severity, COUNT(*) FROM monitor_alerts WHERE {where} AND status<>'resolved' GROUP BY severity", ap)}
        from app.intel.workspace import ensure_schema as ensure_workspace, investigation_summary
        ensure_workspace(db)
        investigations = investigation_summary(db, user, limit=5)
        out["saved_investigations_count"] = investigations["total"]
        out["recent_investigations"] = investigations["items"]
        if _table(db, "saved_queries"):
            out["saved_searches"] = [dict(r) for r in db.execute(
                "SELECT id, name FROM saved_queries WHERE owner_user_id=? ORDER BY name LIMIT 10", (user["id"],))]
    try:
        from app.entitlements import snapshot
        out["plan_usage"] = snapshot(user)
    except Exception:  # usage must never break the home page
        out["plan_usage"] = None
    out["note"] = "Counted from your own records; nothing is estimated."
    return out
