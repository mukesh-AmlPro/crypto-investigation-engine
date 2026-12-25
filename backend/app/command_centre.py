"""One entry point for the Super Admin: a live line for each administration area and the way to it (roadmap S12.21.10).

Every figure comes from the module that owns it. A part that cannot be read says so and is never shown as zero or as good. Nothing is
changed here, and each linked page checks the role again on the server.
"""
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends

from app.auth import require_roles
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin", tags=["Super Admin control centre"])
log = logging.getLogger("amlpro.command_centre")


def _one(db, sql: str, *params):
    return db.execute(sql, params).fetchone()[0]


def _table(db, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _central(db, tenant, now):
    from app import central_intel
    snap = central_intel.latest(db)
    labels = _one(db, "SELECT COUNT(*) FROM address_labels WHERE active=1") if _table(db, "address_labels") else 0
    return [("Active label records", labels), ("Last full count", snap["computed_at"] if snap else None)], ([] if snap else ["No full count has been made yet"])


def _users(db, tenant, now):
    from app import seats
    from app.signup import PENDING, ensure_schema
    ensure_schema(db)
    s = seats.state(db, tenant)
    waiting = _one(db, "SELECT COUNT(*) FROM users WHERE tenant_id=? AND signup_status=?", tenant, PENDING)
    return ([("Active investigators", s["used"]), ("Seats", s["seats"] if s["seats"] is not None else "no limit"), ("Sign-ups waiting", waiting)],
            [*([f"{waiting} sign-up(s) wait for a decision"] if waiting else []), *([f"{s['used'] - s['seats']} more active investigator(s) than seats"] if s["over"] else [])])


def _plans(db, tenant, now):
    from app.entitlements import ensure_schema, period_key
    ensure_schema(db)
    pro = _one(db, "SELECT COUNT(*) FROM users u JOIN user_plan_assignments a ON a.user_id=u.id WHERE u.tenant_id=? AND u.is_active=1 AND u.role='investigator' AND a.plan<>'free'", tenant)
    everyone = _one(db, "SELECT COUNT(*) FROM users WHERE tenant_id=? AND is_active=1 AND role='investigator'", tenant)
    used = _one(db, "SELECT COUNT(*) FROM search_usage WHERE tenant_id=? AND period=? AND status='consumed'", tenant, period_key())
    return [("Pro", pro), ("Free", everyone - pro), ("Searches this month", used)], []


def _backups(db, tenant, now):
    from app.control_centre import backup_status
    b = backup_status()
    return [("Backups found", b["found"]), ("Latest", (b["latest"] or {}).get("created_at"))], [b["warning"]] if b["warning"] else []


def _datasets(db, tenant, now):
    from app.intel.licence_policy import freshness
    rows = freshness(db, now)
    old = [r["dataset"] for r in rows if r["out_of_date"]]
    return [("Lists", len(rows)), ("Out of date", len(old))], [f"Out of date: {name}" for name in old[:3]] + ([f"and {len(old) - 3} more"] if len(old) > 3 else [])


def _health(db, tenant, now):
    from app.chains import health
    from app.chains.registry import ORDER
    from app.control_centre import ensure_error_schema
    ensure_error_schema(db)
    net = health.load()
    live = sum((net.get(n) or {}).get("status") == "LIVE" for n in ORDER)
    errors = _one(db, "SELECT COUNT(*) FROM error_events WHERE created_at>=?", (now - timedelta(days=1)).isoformat())
    return [("Networks live at the last check", f"{live} of {len(ORDER)}"), ("Errors in 24 hours", errors)], [*([f"{errors} unhandled error(s) in 24 hours"] if errors else []), *([] if net else ["No network check is recorded"])]


def _audit(db, tenant, now):
    failed = _one(db, "SELECT COUNT(*) FROM audit_log WHERE tenant_id=? AND created_at>=? AND outcome IN ('failure','denied')", tenant, (now - timedelta(days=1)).isoformat())
    return [("Entries", _one(db, "SELECT COUNT(*) FROM audit_log WHERE tenant_id=?", tenant)), ("Refused or failed in 24 hours", failed)], []


def _requests(db, tenant, now):
    from app import release_gate, support_desk
    support_desk.ensure_schema(db)
    release_gate.ensure_schema(db)
    asked = _one(db, "SELECT COUNT(*) FROM support_requests WHERE tenant_id=? AND status='waiting'", tenant)
    releases = _one(db, "SELECT COUNT(*) FROM release_requests r WHERE tenant_id=? AND NOT EXISTS (SELECT 1 FROM release_decisions d WHERE d.request_id=r.id)", tenant)
    return [("Support requests waiting", asked), ("Releases waiting", releases)], [*([f"{asked} support request(s) wait for an answer"] if asked else []), *([f"{releases} release(s) wait for a decision"] if releases else [])]


# key, title, links (label, page, element on that page), reader
AREAS = (("central", "Central intelligence", (("Open", "central", ""),), _central), ("users", "Users and seats", (("Open", "userAdmin", ""),), _users), ("plans", "Plans and usage", (("Open", "control", "ccPlans"),), _plans),
         ("backups", "Backups", (("Open", "control", "ccBackup"),), _backups), ("datasets", "Datasets", (("Data sources", "data", ""), ("Sanctions", "sanctions", "")), _datasets),
         ("health", "Platform health", (("Networks", "networks", ""), ("Errors", "control", "ccErrors")), _health), ("audit", "Audit trail", (("Open", "auditAdmin", ""),), _audit),
         ("requests", "Waiting for you", (("Support", "control", "suaList"), ("Releases", "cases", "relCard")), _requests))


@router.get("/command-centre")
def command_centre(user=Depends(require_roles(SUPER_ADMIN))):
    now, tenant, areas = datetime.now(timezone.utc), user.get("tenant_id", "default"), []
    for key, title, links, read in AREAS:
        area = {"key": key, "title": title, "links": [{"label": a, "page": p, "element": el} for a, p, el in links]}
        try:
            with connect() as db:  # one part that fails must not stop the others
                figures, attention = read(db, tenant, now)
            area |= {"available": True, "figures": [{"name": n, "value": v} for n, v in figures], "attention": attention}
        except Exception:
            log.exception("Command centre part %s failed", key)
            area |= {"available": False, "figures": [], "attention": ["This part could not be read, so its state is unknown"]}
        areas.append(area)
    return {"generated_at": now.isoformat(), "areas": areas, "attention_count": sum(len(a["attention"]) for a in areas), "note": "Read now from AMLPro's own records. A part that cannot be read is unknown, not good."}
