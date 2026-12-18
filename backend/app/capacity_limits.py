"""Capacity limits register (roadmap S11.6.02).

One Super Admin view of every limit that keeps AMLPro inside free-tier capacity: the effective value (read from the
same functions the code enforces, so the register cannot drift from behaviour), the environment variable that
changes it, and current usage where it is cheap and exact to measure. Nothing here changes a limit.
"""
from fastapi import APIRouter, Depends

from app.auth import require_roles
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin/capacity-limits", tags=["Control centre"])
NETWORK_CAP = 40   # owner decision 2026-12-17: at most 40 supported networks


def register(tenant_id: str = "default") -> list[dict]:
    from app import admission, auth, evidence_vault, public_site, shared_rate_limit
    from app.backup_ops import max_total_bytes
    from app.chains.base import provider_call_budget_limit
    from app.chains.registry import ORDER
    from app.hardening import api_rate_limit
    from app.intel.monitor_scheduler import settings as monitor_settings

    def item(area, name, value, unit, env, *, used=None, note=""):
        out = {"area": area, "limit": name, "value": value, "unit": unit, "env": env, "used": used, "note": note}
        if used is not None and isinstance(value, (int, float)) and value > 0:
            out["used_percent"] = round(100 * used / value, 1)
        return out

    rate = api_rate_limit()
    mon = monitor_settings()
    items = [
        item("API", "Requests per client per minute", rate or "off", "requests", "AMLPRO_API_RATE_LIMIT_PER_MINUTE",
             note="Shared across workers" if shared_rate_limit.enabled() else "Counted per worker (AMLPRO_RATE_LIMIT_SHARED off)"),
        item("API", "Heavy requests running at once", admission.limit(), "requests", "AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS"),
        item("API", "Heavy request queue wait", admission.queue_seconds(), "seconds", "AMLPRO_HEAVY_QUEUE_SECONDS"),
        item("Providers", "Provider calls per request", provider_call_budget_limit(), "calls", "AMLPRO_PROVIDER_CALL_BUDGET_PER_REQUEST"),
        item("Monitoring", "Checks per network per cycle", mon["max_checks_per_network"], "checks", "AMLPRO_MONITOR_MAX_CHECKS_PER_NETWORK"),
        item("Monitoring", "Quiet wallet check interval", mon["quiet_interval_minutes"], "minutes", "AMLPRO_MONITOR_QUIET_INTERVAL_MINUTES"),
        item("Evidence", "Largest evidence upload", evidence_vault.max_upload_bytes(), "bytes", "AMLPRO_EVIDENCE_MAX_BYTES"),
        item("Backups", "Total backup space", max_total_bytes(), "bytes", "AMLPRO_BACKUP_MAX_TOTAL_BYTES"),
        item("Sign-in", "Failed sign-ins before lock", auth.LOGIN_FAILURE_LIMIT, "attempts", "AMLPRO_LOGIN_FAILURE_LIMIT"),
        item("Public forms", "Public reports per connection per hour", public_site.HOURLY_LIMIT, "reports", "",
             note="Scam reports and attribution corrections, counted separately"),
        _disk_item(item),
        item("Networks", "Supported networks", NETWORK_CAP, "networks", "", used=len(ORDER), note="Owner cap; not configurable"),
    ]
    with connect() as db:
        has_files = db.execute("SELECT 1 FROM sqlite_master WHERE name='evidence_files'").fetchone()
        items.insert(7, item("Evidence", "Evidence storage for this organisation", evidence_vault.tenant_storage_limit_bytes(),
                             "bytes", "AMLPRO_EVIDENCE_TENANT_MAX_BYTES",
                             used=evidence_vault.tenant_storage_used(db, tenant_id) if has_files else 0))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='plan_entitlements'").fetchone():
            for r in db.execute("SELECT plan, wallet_searches, transaction_searches FROM plan_entitlements ORDER BY plan"):
                items.append(item("Plans", f"{r['plan'].title()} plan monthly wallet searches", r["wallet_searches"], "searches", "",
                                  note="Changed in Control centre > Plans"))
                items.append(item("Plans", f"{r['plan'].title()} plan monthly transaction searches", r["transaction_searches"], "searches", ""))
    return items


def _disk_item(item):
    """Measured size and use of the disk (volume) holding the database."""
    import shutil
    from app.db import database_path
    try:
        u = shutil.disk_usage(database_path().parent)
        db_bytes = database_path().stat().st_size if database_path().exists() else 0
        return item("Storage", "Server disk (volume) holding the database", u.total, "bytes", "", used=u.used,
                    note=f"Free {round(u.free / 1048576)} MB; database file {round(db_bytes / 1048576)} MB")
    except OSError:
        return item("Storage", "Server disk (volume) holding the database", "unknown", "bytes", "")


@router.get("")
def capacity_limits(user=Depends(require_roles(SUPER_ADMIN))):
    return {"items": register(user.get("tenant_id", "default")),
            "note": "Effective values read from the code that enforces them. Change a limit through its environment "
                    "variable on the host and redeploy; nothing here changes a limit."}
