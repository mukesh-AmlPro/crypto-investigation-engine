"""A copy of the signed-in person's own account records (roadmap S1.18.03). JSON, behind a fresh password or code check.

Only what the person gave or typed, or what records their own use. Secrets are never read, because each table names the columns it gives.
The saved analysis itself (snapshots, graphs, case content) stays with the existing downloads, and "not_included" says so.
"""
import json

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from app import audit
from app.auth import get_current_user, require_recent_authentication
from app.chains.base import now_iso
from app.db import connect

router = APIRouter(prefix="/account", tags=["Account"])
MAX_ROWS = 5000
TABLES = {  # table: (who, columns, newest first by)
    "users": ("id", "id,email,display_name,role,organization,is_active,created_at,updated_at,email_verified_at,terms_accepted_at,terms_version", "created_at"),
    "auth_sessions": ("user_id", "created_at,expires_at,revoked_at,last_seen_at,ip,user_agent,mfa_method", "created_at"),
    "account_security_events": ("user_id", "created_at,signals_json,network,device,acknowledged_at", "created_at"),
    "user_plan_assignments": ("user_id", "plan,updated_at", "updated_at"),
    "search_usage": ("user_id", "period,metric,status,created_at,completed_at", "created_at"),
    "notification_prefs": ("user_id", "email_enabled,min_severity,updated_at", "updated_at"),
    "watchlist": ("owner_user_id", "network,address,note,kind,created_at,last_screened_at,last_result", "created_at"),
    "domain_watches": ("owner_user_id", "domain,note,created_at,last_checked_at,active", "created_at"),
    "monitor_mutes": ("owner_user_id", "alert_type,reason,created_at,muted_until", "created_at"),
    "monitor_alert_comments": ("user_id", "alert_id,body,created_at", "created_at"),
    "saved_queries": ("owner_user_id", "name,query_json,created_at", "created_at"),
    "investigations": ("owner_user_id", "id,title,network,address,notes,case_id,created_at,updated_at", "created_at"),
    "cases": ("owner_user_id", "id,title,status,priority,created_at,closed_at", "created_at"),
}
NOT_INCLUDED = [
    "Passwords, sign-in codes, recovery codes, MFA secrets and API tokens. They are stored only as hashes or encrypted.",
    "The analysis in saved investigations, and the content of cases. Use their own downloads.",
    "Case notes, evidence and tasks: they belong to the organisation's case record.",
    "Audit records about this account. The organisation's administrator keeps them.",
]


def build(db, user: dict) -> dict:
    records, cut = {}, []
    for table, (who, columns, newest) in TABLES.items():
        have = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}  # sign-up and other modules add tables and columns when first used
        columns = ",".join(c for c in columns.split(",") if c in have)
        if not columns:
            records[table] = []
            continue
        tenant = " AND tenant_id=?" if who == "owner_user_id" else ""
        rows = db.execute(f"SELECT {columns} FROM {table} WHERE {who}=?{tenant} ORDER BY {newest} DESC LIMIT ?",
                          (user["id"], *([user.get("tenant_id", "default")] if tenant else []), MAX_ROWS + 1)).fetchall()
        if len(rows) > MAX_ROWS:
            cut.append(f"{table}: only the newest {MAX_ROWS} records")
        records[table] = [dict(r) for r in rows[:MAX_ROWS]]
    return {"type": "amlpro_account_copy", "version": 1, "created_at": now_iso(), "account": user["email"], "records": records,
            "cut_short": cut, "not_included": NOT_INCLUDED}


@router.get("/export")
def export_account(user=Depends(get_current_user), _step_up=Depends(require_recent_authentication)):
    with connect() as db:
        data = build(db, user)
        audit.record(db, "account.data_exported", actor=user, target_type="user", target_id=user["id"],
                     details={"records": {k: len(v) for k, v in data["records"].items() if v}})
    return Response(json.dumps(data, indent=2, default=str), media_type="application/json", headers={
        "Content-Disposition": 'attachment; filename="amlpro-my-account.json"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
