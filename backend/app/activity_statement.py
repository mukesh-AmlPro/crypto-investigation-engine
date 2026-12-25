"""What the organisation did on the platform in one month (roadmap S11.9.04).

Counted from AMLPro's own records, with the figures of the analytics page where it has them. No money, no hours saved and no other estimate.
A month that began before the first record is not shown as zero activity, and the running month is marked as unfinished. Counts have no names.
"""
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import require_roles
from app.db import connect
from app.intel import analytics
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin", tags=["Super Admin control centre"])
NOTE = ("Counted from AMLPro's own records, in UTC. The statement says what was done, not what it was worth: it has no money, no time saved and no comparison with other organisations. "
        "Alerts handled are alerts that a person closed; alerts that AMLPro closed itself are left out.")
# audit action -> line of the statement
FILES = {"report.generated": "Case and wallet reports, previews included", "forensic_report.created": "Signed forensic reports", "screening.report_exported": "Screening reports", "screening.breach_report_exported": "Policy breach reports",
         "history.exported": "History downloads", "investigation.exported": "Saved investigations exported", "treasury.reconciliation_exported": "Treasury reconciliations"}


def _next(month: str) -> str:
    y, m = map(int, month.split("-"))
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def build(db, tenant: str, month: str, now: datetime | None = None) -> dict:
    from app.intel import monitoring
    now = now or datetime.now(timezone.utc)
    since, until = month + "-01", _next(month) + "-01"
    first = db.execute("SELECT MIN(created_at) FROM audit_log WHERE tenant_id=?", (tenant,)).fetchone()[0]
    base = {"month": month, "generated_at": now.isoformat(), "first_record_at": first, "unfinished": month == now.strftime("%Y-%m"), "note": NOTE}
    if first is None or first[:7] > month:
        return {**base, "available": False, "partly_recorded": False, "lines": []}
    count = lambda sql, *p: db.execute(sql, p).fetchone()[0]  # noqa: E731
    audited = dict(db.execute("SELECT action, COUNT(*) FROM audit_log WHERE tenant_id=? AND outcome='success' AND created_at>=? AND created_at<? GROUP BY action", (tenant, since, until)).fetchall())
    searches = analytics._searches(db, tenant, None, since, until).values()
    screening, cases = analytics._screening(db, tenant, None, since, until), analytics._cases(db, tenant, None, since, until)
    monitoring.ensure_schema(db)
    muted = "json_extract(details_json,'$.muted.muted_until') IS NULL"
    closed = count(f"SELECT COUNT(*) FROM monitor_alerts WHERE tenant_id=? AND status='resolved' AND resolved_at>=? AND resolved_at<? AND {muted} AND alert_type<>'coverage_gap'", tenant, since, until)
    raised = count(f"SELECT COUNT(*) FROM monitor_alerts WHERE tenant_id=? AND created_at>=? AND created_at<? AND {muted}", tenant, since, until)
    bundles = sum(json.loads(r[0]).get("format") == "offline-bundle" for r in db.execute(
        "SELECT details_json FROM audit_log WHERE tenant_id=? AND action='case.report_generated' AND created_at>=? AND created_at<?", (tenant, since, until)))
    lines = [("Searches", "Wallet searches", sum(s["wallet"] for s in searches)), ("Searches", "Transaction searches", sum(s["transaction"] for s in searches)),
             ("Screenings", "Results of address and transaction screenings", screening["total"]), ("Screenings", "of these, flagged", sum(screening["by_status"].get(k, 0) for k in analytics.RISKY)),
             ("Screenings", "of these, not enough data for a result", screening["by_status"].get("Insufficient Data", 0)),
             ("Screenings", "Deposits and withdrawals screened", audited.get("screening.deposit_run", 0) + audited.get("screening.withdrawal_run", 0)),
             ("Cases", "Cases opened", cases["opened"]), ("Cases", "Cases closed", cases["closed"]), ("Cases", "Evidence items added", audited.get("case.evidence_added", 0) + audited.get("case.evidence_file_uploaded", 0)),
             *(("Reports and files", label, audited.get(action, 0)) for action, label in FILES.items()), ("Reports and files", "Offline case bundles", bundles),
             ("Alerts", "Alerts raised", raised), ("Alerts", "Alerts handled", closed)]
    return {**base, "available": True, "partly_recorded": first[:7] == month and first[8:10] != "01", "lines": [{"group": g, "name": n, "count": c} for g, n, c in lines]}


@router.get("/monthly-statement")
def monthly_statement(month: str = Query(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$"), user=Depends(require_roles(SUPER_ADMIN))):
    now = datetime.now(timezone.utc)
    if month > now.strftime("%Y-%m"):
        raise HTTPException(status_code=422, detail="This month has not begun")
    from app.audit import ensure_audit_schema
    with connect() as db:
        ensure_audit_schema(db)
        return build(db, user.get("tenant_id", "default"), month, now)
