"""Super Admin control centre (master prompt section 30).

One read-only overview for the Super Admin: accounts, usage, security events,
networks, sanctions data, monitoring, quotas, backups, retention, errors and
configuration health. Every figure is counted from AMLPro's own database and
audit trail; nothing is estimated. Changes are made on the existing pages
(Users, Limits, Network centre, Sanctions data, Audit trail).
"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends

from app import platform_settings
from app.auth import SESSION_HOURS, idle_timeout_minutes, require_roles
from app.db import connect, database_path
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin", tags=["Super Admin control centre"])

SECURITY_ACTIONS = ("auth.login", "auth.mfa_verify", "authz.denied", "security.csrf_rejected", "share.view_denied",
                    "auth.step_up", "mfa.disabled", "mfa.reset_by_admin", "user.super_admin_recovered_offline",
                    "auth.password_recovery_requested", "auth.password_recovery_throttled", "case.access_denied")
USAGE_PATHS = {"wallet_lookups": "/api/v1/intel/wallet/", "transaction_lookups": "/api/v1/intel/tx/",
               "traces": "/api/v1/intel/trace", "canvas_expansions": "/api/v1/intel/flow/",
               "cross_chain_checks": "/api/v1/intel/crosschain"}
USAGE_ACTIONS = {"history_downloads": "history.exported", "history_previews": "history.previewed",
                 "pdf_reports": "report.generated", "shares_created": "share.created", "share_views": "share.viewed",
                 "alerts_raised": "monitoring.alert_raised", "cases_created": "case.case_created"}


def ensure_error_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS error_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, request_id TEXT NOT NULL DEFAULT '',
        method TEXT NOT NULL DEFAULT '', path TEXT NOT NULL DEFAULT '', error_type TEXT NOT NULL DEFAULT '')""")


def record_error(request_id: str, method: str, path: str, error_type: str):
    """Called by the request middleware for unhandled errors. Best effort: never raises.
    Only the error type is stored (no message), so no data from the request can leak into it."""
    try:
        with connect() as db:
            ensure_error_schema(db)
            db.execute("INSERT INTO error_events (created_at, request_id, method, path, error_type) VALUES (?,?,?,?,?)",
                       (datetime.now(timezone.utc).isoformat(), request_id, method, path[:200], error_type[:80]))
            db.execute("DELETE FROM error_events WHERE id <= (SELECT MAX(id) - 5000 FROM error_events)")
    except Exception:
        pass


def backup_dir() -> Path:
    configured = os.getenv("AMLPRO_BACKUP_DIR", "").strip()
    if configured:
        return Path(configured)
    container = Path("/var/lib/amlpro/backups")
    return container if container.exists() else database_path().parent / "backups"


def backup_status() -> dict:
    folder = backup_dir()
    items = []
    if folder.exists():
        for d in sorted(folder.glob("amlpro-backup-*"), reverse=True)[:10]:
            manifest = d / "manifest.json"
            try:
                m = json.loads(manifest.read_text())
                items.append({"name": d.name, "created_at": m.get("created_at"), "integrity": m.get("sqlite_integrity_check"),
                              "audit_chain_valid": (m.get("audit_chain") or {}).get("valid"), "files": len(m.get("files", {}))})
            except (OSError, ValueError):
                items.append({"name": d.name, "created_at": None, "integrity": "manifest missing or unreadable"})
    latest = items[0] if items else None
    age_days = None
    if latest and latest.get("created_at"):
        age_days = (datetime.now(timezone.utc) - datetime.fromisoformat(latest["created_at"])).days
    return {"folder": str(folder), "found": len(items), "latest": latest, "recent": items, "latest_age_days": age_days,
            "warning": None if latest and age_days is not None and age_days <= 7 else
                       "No backup in the last 7 days. Run: py start_amlpro.py backup",
            "note": "Encryption keys are never included in backups; keep them separately."}


def _provider_limits() -> dict:
    from app import provider_limits
    try:
        return provider_limits.summary()
    except Exception as exc:  # the overview must still load
        return {"window_hours": 24, "hosts": [], "alerts": [], "error": type(exc).__name__}


def _rule_effectiveness(tenant: str) -> dict:
    from app.intel.alert_outcomes import register
    try:
        with connect() as db:
            return register(db, tenant, 90)
    except Exception as exc:  # the overview must still load
        return {"days": 90, "items": [], "error": type(exc).__name__}


def _capacity_register(tenant: str) -> list:
    from app.capacity_limits import register
    try:
        return register(tenant)
    except Exception:  # the overview must still load
        return []


def _notices() -> list[dict]:
    from app import operator_notice
    try:
        with connect() as db:
            return operator_notice.open_notices(db)
    except Exception:
        return []


def _failed_deliveries(tenant: str) -> dict | None:
    from app.intel import alert_channels, monitoring
    try:
        with connect() as db:
            monitoring.ensure_schema(db)
            return alert_channels.failed(db, tenant, 25)
    except Exception:
        return None


def _alert_latency(tenant: str) -> dict:
    from app.intel import alert_latency
    try:
        with connect() as db:
            return alert_latency.summary(db, tenant)
    except Exception as exc:  # the overview must still load
        return {"window_days": 7, "networks": [], "error": type(exc).__name__}


def _capacity() -> dict:
    from app import admission
    return admission.status()


@router.get("/provider-limits")
def provider_limit_alerts(user=Depends(require_roles(SUPER_ADMIN))):
    """Free-tier quota exhaustion, paused hosts and per-request ceilings in the last 24 hours (S11.7.01)."""
    return _provider_limits() | {"capacity": _capacity()}


@router.get("/overview")
def overview(user=Depends(require_roles(SUPER_ADMIN))):
    from app import hardening
    from app.chains import health
    from app.chains.registry import ORDER
    from app.evidence_vault import retention_days
    from app.intel import monitoring, sanctions

    tenant = user.get("tenant_id", "default")
    now = datetime.now(timezone.utc)
    since30, since7 = (now - timedelta(days=30)).isoformat(), (now - timedelta(days=7)).isoformat()
    with connect() as db:
        ensure_error_schema(db)
        monitoring.ensure_schema(db)
        q = lambda sql, *p: db.execute(sql, p).fetchone()[0]
        accounts = {
            "users": q("SELECT COUNT(*) FROM users WHERE tenant_id=?", tenant),
            "active": q("SELECT COUNT(*) FROM users WHERE tenant_id=? AND is_active=1", tenant),
            "suspended": q("SELECT COUNT(*) FROM users WHERE tenant_id=? AND is_active=0", tenant),
            "investigators": q("SELECT COUNT(*) FROM users WHERE tenant_id=? AND role='investigator'", tenant),
            "super_admins": q("SELECT COUNT(*) FROM users WHERE role='super_admin'"),
            "mfa_enabled": q("SELECT COUNT(*) FROM users u JOIN user_mfa m ON m.user_id=u.id WHERE u.tenant_id=? "
                             "AND m.enabled_at IS NOT NULL", tenant),
            "active_sessions": q("SELECT COUNT(*) FROM auth_sessions s JOIN users u ON u.id=s.user_id WHERE u.tenant_id=? "
                                 "AND s.revoked_at IS NULL AND s.expires_at>?", tenant, now.isoformat()),
            "single_super_admin_enforced": True,
        }
        usage = {k: q("SELECT COUNT(*) FROM audit_log WHERE tenant_id=? AND action='investigation.api_access' "
                      "AND target_id LIKE ? AND created_at>=?", tenant, f"api:{prefix}%", since30)
                 for k, prefix in USAGE_PATHS.items()}
        usage.update({k: q("SELECT COUNT(*) FROM audit_log WHERE tenant_id=? AND action=? AND outcome='success' "
                           "AND created_at>=?", tenant, action, since30) for k, action in USAGE_ACTIONS.items()})
        # Quota metering is the authoritative monthly counter; audit request totals
        # above are operational activity and may include non-billable/failed calls.
        quota_period = now.strftime("%Y-%m")
        quota_rows = db.execute(
            """SELECT metric, status, COUNT(*) AS n FROM search_usage
               WHERE tenant_id=? AND period=? AND status IN ('consumed','reserved')
               GROUP BY metric, status""", (tenant, quota_period)).fetchall()
        quota_usage = {metric: {"consumed": 0, "reserved": 0} for metric in
                       ("wallet_searches", "transaction_searches")}
        for row in quota_rows:
            quota_usage[row["metric"]][row["status"]] = row["n"]
        top_users = [dict(r) for r in db.execute(
            """SELECT actor_email AS email, COUNT(*) AS requests FROM audit_log WHERE tenant_id=? AND action='investigation.api_access'
               AND created_at>=? GROUP BY actor_email ORDER BY requests DESC LIMIT 10""", (tenant, since30))]
        marks = ",".join("?" for _ in SECURITY_ACTIONS)
        sec_rows = db.execute(f"""SELECT action, outcome, COUNT(*) AS n FROM audit_log WHERE tenant_id=? AND created_at>=?
                                  AND action IN ({marks}) AND outcome IN ('failure','denied') GROUP BY action, outcome""",
                              (tenant, since7, *SECURITY_ACTIONS)).fetchall()
        recent_security = [dict(r) for r in db.execute(
            f"""SELECT created_at, action, outcome, actor_email, ip, target_type, target_id FROM audit_log WHERE tenant_id=?
                AND action IN ({marks}) AND outcome IN ('failure','denied') ORDER BY seq DESC LIMIT 25""",
            (tenant, *SECURITY_ACTIONS))]
        alerts = dict(db.execute("SELECT status, COUNT(*) FROM monitor_alerts WHERE tenant_id=? GROUP BY status", (tenant,)).fetchall())
        errors7 = q("SELECT COUNT(*) FROM error_events WHERE created_at>=?", since7)
        recent_errors = [dict(r) for r in db.execute("SELECT created_at, request_id, method, path, error_type FROM error_events "
                                                     "ORDER BY id DESC LIMIT 20")]
        audit_entries = q("SELECT COUNT(*) FROM audit_log")
        last_checkpoint = db.execute("SELECT created_at FROM audit_checkpoints ORDER BY id DESC LIMIT 1").fetchone()
        super_mfa = q("SELECT COUNT(*) FROM users u JOIN user_mfa m ON m.user_id=u.id WHERE u.role='super_admin' "
                      "AND m.enabled_at IS NOT NULL")
    net = health.load()
    by_status = {}
    for n in ORDER:
        s = (net.get(n) or {}).get("status", "NOT CHECKED")
        by_status[s] = by_status.get(s, 0) + 1
    checked = [v.get("checked_at") for v in net.values() if v.get("checked_at")]
    sanc = sanctions.status()
    config = hardening.validate_runtime_config()
    return {
        "generated_at": now.isoformat(),
        "accounts": {**accounts, "super_admin_mfa": bool(super_mfa)},
        "usage_last_30_days": usage, "top_users_last_30_days": top_users,
        "monthly_quota_usage": {"period": quota_period, "metrics": quota_usage},
        "security_last_7_days": {"counts": [dict(r) for r in sec_rows], "recent": recent_security},
        "networks": {"total": len(ORDER), "by_status": by_status, "last_checked_at": max(checked) if checked else None},
        "sanctions": {"active_addresses": sanc["active_addresses"], "stale": sanc["stale"],
                      "last_successful_update": (sanc["last_successful_update"] or {}).get("retrieved_at")},
        "monitoring": {"interval_minutes": monitoring.interval_minutes(), "last_run_at": monitoring.STATE["last_run_at"],
                       "alerts": alerts},
        "quotas_and_limits": platform_settings.all_settings(),
        "backups": backup_status(),
        "retention": {"evidence_retention_days": retention_days(), "session_hours": SESSION_HOURS,
                      "session_idle_minutes": idle_timeout_minutes(),
                      "audit_trail": "Append-only and hash-chained; entries are never deleted by AMLPro.",
                      "error_log": "Last 5,000 error events kept (type and path only)."},
        "errors_last_7_days": {"count": errors7, "recent": recent_errors},
        "provider_limits": _provider_limits(),
        "capacity": _capacity(),
        "alert_latency": _alert_latency(tenant), "failed_deliveries": _failed_deliveries(tenant), "notices": _notices(),
        "capacity_register": _capacity_register(tenant),
        "rule_effectiveness": _rule_effectiveness(tenant),
        "audit": {"entries": audit_entries, "last_checkpoint_at": last_checkpoint[0] if last_checkpoint else None},
        "configuration": {"environment": os.getenv("ENVIRONMENT", "development"), "errors": config["errors"],
                          "warnings": config["warnings"]},
        "statement": "All figures are counted from AMLPro's own records. No estimates, no outside statistics.",
    }
