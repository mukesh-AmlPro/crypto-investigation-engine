"""Commercial-ready plan entitlements and monthly search metering.

Free access is the default until billing is enabled. Quotas are enforced by the
API, not by the browser. Reservations are atomic so concurrent requests cannot
overspend a monthly allowance; unsuccessful provider requests release them.
"""
import json
import os
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_recent_authentication, require_roles
from app.db import connect
from app.request_context import work_case_var
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/entitlements", tags=["Plans and usage"])
admin_router = APIRouter(prefix="/api/v1/admin/entitlements", tags=["Plan administration"])

# Owner decision 2026-12-17: only Free and Pro are offered until the system is ready for larger customers.
PLANS = ("free", "pro")
# What each plan can see and do (owner decision 2026-12-19). Shown to the Super Admin in full; each user sees only their own.
CAPABILITIES = {
    "free": {"search_and_view_results": True, "downloads_and_reports": False, "browse_datasets": False,
             "dataset_labels": "only for an address the user looks up"},
    "pro": {"search_and_view_results": True, "downloads_and_reports": True, "browse_datasets": False,
            "dataset_labels": "only for an address the user looks up"},
}
RETIRED_PLANS = ("business", "enterprise")
METRICS = ("wallet_searches", "transaction_searches")


# A search reserves its allowance first and settles it when the request ends. A request cut off by a restart or a
# deploy never settles, so its reservation is released after this long; no search is allowed to run this long.
STALE_RESERVATION = timedelta(hours=1)


def release_stale_reservations(db) -> int:
    cutoff = (datetime.now(timezone.utc) - STALE_RESERVATION).isoformat()
    cur = db.execute("UPDATE search_usage SET status='released', completed_at=? WHERE status='reserved' AND created_at<?",
                     (datetime.now(timezone.utc).isoformat(), cutoff))
    return cur.rowcount


def period_key():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def ensure_schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS plan_entitlements (
      plan TEXT PRIMARY KEY CHECK(plan IN ('free','pro')),
      wallet_searches INTEGER NOT NULL CHECK(wallet_searches >= 0),
      transaction_searches INTEGER NOT NULL CHECK(transaction_searches >= 0),
      updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS report_rights (
      holder TEXT NOT NULL, report TEXT NOT NULL CHECK(report IN ('quick','advanced')), allowed INTEGER NOT NULL CHECK(allowed IN (0,1)),
      updated_at TEXT NOT NULL, updated_by TEXT NOT NULL, PRIMARY KEY(holder, report)
    );
    CREATE TABLE IF NOT EXISTS user_plan_assignments (
      user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      plan TEXT NOT NULL REFERENCES plan_entitlements(plan),
      updated_at TEXT NOT NULL,
      updated_by TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS search_usage (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      tenant_id TEXT NOT NULL,
      period TEXT NOT NULL,
      metric TEXT NOT NULL CHECK(metric IN ('wallet_searches','transaction_searches')),
      reservation_id TEXT NOT NULL UNIQUE,
      status TEXT NOT NULL CHECK(status IN ('reserved','consumed','released')),
      created_at TEXT NOT NULL,
      completed_at TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_search_usage_period ON search_usage(tenant_id,user_id,period,metric,status);
    """)
    if "case_id" not in {r[1] for r in db.execute("PRAGMA table_info(search_usage)")}:
        try:
            db.execute("ALTER TABLE search_usage ADD COLUMN case_id TEXT")  # the case the search was made for (S1.18.06)
        except sqlite3.OperationalError as exc:  # another request added it between the check and this line
            if "duplicate column" not in str(exc):
                raise
    db.execute("CREATE INDEX IF NOT EXISTS idx_search_usage_case ON search_usage(case_id,status) WHERE case_id IS NOT NULL")
    now = datetime.now(timezone.utc).isoformat()
    defaults = {
      "free": (int(os.getenv("AMLPRO_FREE_WALLET_SEARCHES", "10")), int(os.getenv("AMLPRO_FREE_TRANSACTION_SEARCHES", "20"))),
      "pro": (int(os.getenv("AMLPRO_PRO_WALLET_SEARCHES", "500")), int(os.getenv("AMLPRO_PRO_TRANSACTION_SEARCHES", "1000"))),
    }
    for plan, (wallet, tx) in defaults.items():
        db.execute("INSERT OR IGNORE INTO plan_entitlements VALUES (?,?,?,?)", (plan,wallet,tx,now))


def retire_unoffered_plans(db) -> list[dict]:
    """Move investigators on a retired plan to Pro (audited) and drop the retired plan rows.

    Databases created before 2026-12-17 still allow the old plan names in their CHECK constraint; this
    keeps them in step with PLANS without rebuilding the tables."""
    moved = [dict(r) for r in db.execute(
        "SELECT a.user_id, a.plan, u.email, u.tenant_id FROM user_plan_assignments a LEFT JOIN users u ON u.id=a.user_id "
        f"WHERE a.plan IN ({','.join('?' * len(RETIRED_PLANS))})", RETIRED_PLANS)]
    now = datetime.now(timezone.utc).isoformat()
    for row in moved:
        db.execute("UPDATE user_plan_assignments SET plan='pro', updated_at=?, updated_by='system: plan retired' WHERE user_id=?",
                   (now, row["user_id"]))
        audit.record(db, "entitlements.user_plan_assigned", target_type="user", target_id=row["user_id"],
                     tenant_id=row.get("tenant_id") or "default",
                     details={"email": row.get("email"), "from": row["plan"], "to": "pro",
                              "reason": "Business and Enterprise plans are not offered (owner decision 2026-12-17)"})
    db.execute(f"DELETE FROM plan_entitlements WHERE plan IN ({','.join('?' * len(RETIRED_PLANS))})", RETIRED_PLANS)
    return moved


def initialize_entitlements():
    """Create plan and usage tables during application startup and retire plans that are no longer offered."""
    with connect() as db:
        ensure_schema(db)
        retire_unoffered_plans(db)
        release_stale_reservations(db)


def _assigned_plan(db, user_id: str) -> str:
    row = db.execute("SELECT plan FROM user_plan_assignments WHERE user_id=?", (user_id,)).fetchone()
    plan = row["plan"] if row else "free"
    # Match the startup migration only for explicitly retired plans.
    if plan in RETIRED_PLANS:
        return "pro"
    return plan if plan in PLANS else "free"


def reserve(user: dict, metric: str, case_id: str | None = None) -> str:
    """case_id: the case that starts the search itself. Otherwise the case named by the request counts, when the person may work on it."""
    if metric not in METRICS:
        raise ValueError("Unknown usage metric")
    named = None if case_id else work_case_var.get()
    case_id = case_id or named or None
    reservation = str(uuid.uuid4())
    period = period_key()
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_schema(db)
        if case_id:
            from app import case_quota
            from app.case_management import ensure_case
            case_quota.ensure_schema(db)
            try:
                ensure_case(db, case_id, user)
            except HTTPException:
                if not named:
                    raise
                raise HTTPException(status_code=409, detail="The case your searches count towards cannot be worked on from this account. Stop counting "
                                                            "towards it, or choose another case. No search was made.")
        db.commit()  # schema seeding may open a transaction; close it before the atomic reservation
        db.execute("BEGIN IMMEDIATE")
        release_stale_reservations(db)
        plan = _assigned_plan(db, user["id"])
        limit_col = metric
        limit_row = db.execute(f"SELECT {limit_col} AS quota FROM plan_entitlements WHERE plan=?", (plan,)).fetchone()
        used = db.execute("SELECT COUNT(*) FROM search_usage WHERE tenant_id=? AND user_id=? AND period=? AND metric=? AND status IN ('reserved','consumed')",
                          (user.get("tenant_id","default"),user["id"],period,metric)).fetchone()[0]
        limit = int(limit_row["quota"])
        # Super Admins run the service: their searches are recorded but never blocked by a plan limit.
        if used >= limit and user.get("role") != SUPER_ADMIN:
            raise HTTPException(status_code=429, detail={
                "code":"monthly_search_limit_reached", "metric":metric, "plan":plan,
                "limit":limit, "used":used, "period":period,
                "message":f"Monthly {metric.replace('_',' ')} limit reached. Resets on the first day of next month."
            })
        if case_id:
            case_quota.check(db, case_id)
        db.execute("INSERT INTO search_usage(user_id,tenant_id,period,metric,reservation_id,status,created_at,case_id) VALUES(?,?,?,?,?,'reserved',?,?)",
                   (user["id"],user.get("tenant_id","default"),period,metric,reservation,now,case_id))
    return reservation


def finish(reservation_id: str, success: bool):
    with connect() as db:
        db.execute("UPDATE search_usage SET status=?, completed_at=? WHERE reservation_id=? AND status='reserved'",
                   ("consumed" if success else "released", datetime.now(timezone.utc).isoformat(), reservation_id))


def snapshot(user: dict):
    now = datetime.now(timezone.utc).isoformat()
    period = period_key()
    with connect() as db:
        ensure_schema(db)
        release_stale_reservations(db)
        plan, reports = _assigned_plan(db, user["id"]), report_rights(db, user)
        limits = db.execute("SELECT * FROM plan_entitlements WHERE plan=?", (plan,)).fetchone()
        usage = {}
        for metric in METRICS:
            used = db.execute("SELECT COUNT(*) FROM search_usage WHERE tenant_id=? AND user_id=? AND period=? AND metric=? AND status='consumed'",
                              (user.get("tenant_id","default"),user["id"],period,metric)).fetchone()[0]
            reserved = db.execute("SELECT COUNT(*) FROM search_usage WHERE tenant_id=? AND user_id=? AND period=? AND metric=? AND status='reserved'",
                                  (user.get("tenant_id","default"),user["id"],period,metric)).fetchone()[0]
            limit = int(limits[metric])
            usage[metric] = {"limit":limit,"used":used,"reserved":reserved,"remaining":max(0,limit-used-reserved)}
    if user.get("role") == SUPER_ADMIN:
        for metric in METRICS:
            usage[metric]["remaining"] = None
            usage[metric]["unlimited"] = True
        return {"plan": plan, "period": period, "usage": usage, "billing_enabled": False, "unlimited": True,
                "capabilities": {**CAPABILITIES["pro"], "browse_datasets": True}, "reports": reports,
                "message": "Super Admin: searches are recorded but not limited."}
    capabilities = CAPABILITIES[plan]
    message = ("Free access is active." if plan == "free" else
               f"{plan.capitalize()} plan assigned by your administrator.")
    return {"plan":plan,"period":period,"usage":usage,"billing_enabled":False,"capabilities":capabilities,"reports":reports,
            "message":message + " Paid plan checkout is not enabled."}


# The two screening reports are two rights (S7.21.17). A plan gives its default, and the Super Admin can set another one for a plan or for one person. A right
# decides who may download a report. It never hides a finding: score, sanctions match, freeze and every warning stand on the screen for everybody.
REPORTS = {"quick": "Quick Screening Report", "advanced": "Advanced Investigation Report"}


def report_rights(db, user: dict) -> dict[str, bool]:
    ensure_schema(db)
    if user.get("role") == SUPER_ADMIN:
        return dict.fromkeys(REPORTS, True)
    plan = _assigned_plan(db, user["id"])
    rights = dict.fromkeys(REPORTS, plan == "pro")
    for holder in (f"plan:{plan}", f"user:{user['id']}"):                       # the person's own right is read last, so it wins
        rights |= {r["report"]: bool(r["allowed"]) for r in db.execute("SELECT report, allowed FROM report_rights WHERE holder=?", (holder,))}
    return rights


def require_report(user: dict, report: str) -> None:
    if os.getenv("AMLPRO_TEST_ALLOW_FREE_DOWNLOADS") == "1" and os.getenv("ENVIRONMENT", "production") in ("development", "test"):
        return                                                                  # test suite only; never honoured in production
    with connect() as db:
        if report_rights(db, user)[report]:
            return
    raise HTTPException(status_code=402, detail=f"The {REPORTS[report]} is not part of your access. The result on the screen shows every finding. Ask your administrator to add the report.")


class ReportRights(BaseModel):
    """None: this person or plan follows the default again."""
    quick: bool | None = None
    advanced: bool | None = None


class PlanLimits(BaseModel):
    wallet_searches: int = Field(ge=0, le=10000000)
    transaction_searches: int = Field(ge=0, le=10000000)


class UserPlan(BaseModel):
    plan: str = Field(pattern="^(free|pro)$")


@router.get("/me")
def my_entitlements(user=Depends(get_current_user)):
    return snapshot(user)


@admin_router.get("")
def list_entitlements(user=Depends(require_roles(SUPER_ADMIN))):
    """Plans with their limits and the capability matrix (what users on each plan can and cannot see or download)."""
    with connect() as db:
        ensure_schema(db)
        plans = [dict(r) for r in db.execute("SELECT * FROM plan_entitlements ORDER BY CASE plan WHEN 'free' THEN 0 ELSE 1 END")]
        rights: dict[str, dict] = {}
        for r in db.execute("SELECT r.holder, r.report, r.allowed FROM report_rights r LEFT JOIN users u ON r.holder='user:'||u.id WHERE r.holder LIKE 'plan:%' OR u.tenant_id=?", (user.get("tenant_id", "default"),)):
            rights.setdefault(r["holder"], {})[r["report"]] = bool(r["allowed"])
        assignments = [dict(r) for r in db.execute(
            "SELECT a.user_id,u.email,a.plan,a.updated_at,a.updated_by FROM user_plan_assignments a "
            "JOIN users u ON u.id=a.user_id WHERE u.tenant_id=? ORDER BY u.email",
            (user.get("tenant_id", "default"),))]
    for p in plans:
        p["capabilities"] = CAPABILITIES.get(p["plan"], {})
        p["reports"] = dict.fromkeys(REPORTS, p["plan"] == "pro") | rights.get(f"plan:{p['plan']}", {})
    return {"plans":plans,"assignments":assignments,"report_titles": REPORTS, "user_reports": {k.removeprefix("user:"): v for k, v in rights.items() if k.startswith("user:")},"billing_enabled":False,
            "visibility_note": "Investigators never browse the imported datasets; they see dataset labels only for an address they "
                               "look up. Downloads and reports need the Pro plan. The Super Admin sees and downloads everything."}


# What happens when a plan changes (roadmap S1.18.04). There is no payment: the Super Admin changes it and it holds at once.
LIFECYCLE = {"limits": "The limits of the new plan hold from the next search. Searches of this month stay counted, so nothing is left until next month when more were used than the new plan allows.",
             "running": "A search that is already running is finished and counted. It is not stopped.",
             "downloads": "Downloads and reports follow the new plan at once.",
             "kept": "Cases, evidence, watches, share links that are already open and saved work stay. Nothing is deleted."}


def _member(db, user_id: str, admin: dict):
    row = db.execute("SELECT id, email, tenant_id, role FROM users WHERE id=? AND tenant_id=? AND role='investigator'", (user_id, admin.get("tenant_id", "default"))).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")
    return dict(row)


def plan_history(db, user_id: str) -> list[dict]:
    """Every change of one person's plan, newest first, from the audit trail, which is never edited."""
    audit.ensure_audit_schema(db)
    rows = db.execute("SELECT created_at, actor_email, details_json FROM audit_log WHERE action='entitlements.user_plan_assigned' AND target_id=? AND outcome='success' ORDER BY seq DESC LIMIT 100", (user_id,))
    return [{"at": r["created_at"], "from": d.get("from"), "to": d.get("to"), "by": r["actor_email"] or "system", "reason": d.get("reason")} for r in rows for d in (json.loads(r["details_json"] or "{}"),)]


@router.get("/me/history")
def my_plan_history(user=Depends(get_current_user)):
    with connect() as db:
        return {"items": [{k: i[k] for k in ("at", "from", "to")} for i in plan_history(db, user["id"])], "what_happens": LIFECYCLE}


@admin_router.get("/users/{user_id}/change")
def preview_plan_change(user_id: str, plan: str = Query(pattern="^(free|pro)$"), user=Depends(require_roles(SUPER_ADMIN))):
    """What a change to this plan would mean for this person today. Nothing is changed."""
    with connect() as db:
        ensure_schema(db)
        member = _member(db, user_id, user)
        now_plan, limits = _assigned_plan(db, user_id), db.execute("SELECT * FROM plan_entitlements WHERE plan=?", (plan,)).fetchone()
        history = plan_history(db, user_id)
    usage = snapshot(member)["usage"]
    after = {m: {"used": usage[m]["used"], "running": usage[m]["reserved"], "left_now": usage[m]["remaining"], "limit_after": limits[m],
                 "left_after": max(0, limits[m] - usage[m]["used"] - usage[m]["reserved"])} for m in METRICS}
    return {"email": member["email"], "from": now_plan, "to": plan, "change": "none" if plan == now_plan else "upgrade" if PLANS.index(plan) > PLANS.index(now_plan) else "downgrade", "usage": after,
            "downloads_now": CAPABILITIES[now_plan]["downloads_and_reports"], "downloads_after": CAPABILITIES[plan]["downloads_and_reports"], "what_happens": LIFECYCLE, "history": history}


@admin_router.put("/reports/{kind}/{holder}")
def set_report_rights(payload: ReportRights, kind: str = Path(pattern="^(plan|user)$"), holder: str = Path(min_length=1, max_length=64), user=Depends(require_roles(SUPER_ADMIN)), _step_up=Depends(require_recent_authentication)):
    """Sets which of the two reports a plan or one person may download. No price and no payment belongs to it."""
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_schema(db)
        if kind == "plan" and holder not in PLANS:
            raise HTTPException(status_code=404, detail="Unknown plan")
        if kind == "user":
            _member(db, holder, user)
        key = f"{kind}:{holder}"
        before = {r["report"]: bool(r["allowed"]) for r in db.execute("SELECT report, allowed FROM report_rights WHERE holder=?", (key,))}
        for report, allowed in payload.model_dump().items():
            if allowed is None:
                db.execute("DELETE FROM report_rights WHERE holder=? AND report=?", (key, report))
            else:
                db.execute("INSERT INTO report_rights VALUES (?,?,?,?,?) ON CONFLICT(holder, report) DO UPDATE SET allowed=excluded.allowed, updated_at=excluded.updated_at, updated_by=excluded.updated_by", (key, report, int(allowed), now, user["email"]))
        audit.record(db, "entitlements.report_rights_updated", actor=user, target_type=kind, target_id=holder, details={"from": before, "to": payload.model_dump()})
    return {"kind": kind, "holder": holder, **payload.model_dump(), "updated_at": now}


@admin_router.put("/{plan}")
def update_plan(plan: str, payload: PlanLimits, user=Depends(require_roles(SUPER_ADMIN)),
                _step_up=Depends(require_recent_authentication)):
    if plan not in PLANS:
        raise HTTPException(status_code=404, detail="Unknown plan")
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_schema(db)
        previous = db.execute("SELECT wallet_searches,transaction_searches FROM plan_entitlements WHERE plan=?",
                               (plan,)).fetchone()
        db.execute("UPDATE plan_entitlements SET wallet_searches=?,transaction_searches=?,updated_at=? WHERE plan=?",
                   (payload.wallet_searches,payload.transaction_searches,now,plan))
        audit.record(db, "entitlements.plan_updated", actor=user, target_type="plan", target_id=plan,
                     details={"from": dict(previous), "to": {
                         "wallet_searches": payload.wallet_searches,
                         "transaction_searches": payload.transaction_searches,
                     }})
    return {"plan":plan,"wallet_searches":payload.wallet_searches,
            "transaction_searches":payload.transaction_searches,"updated_at":now}


@admin_router.put("/users/{user_id}")
def assign_user_plan(user_id: str, payload: UserPlan, user=Depends(require_roles(SUPER_ADMIN)),
                    _step_up=Depends(require_recent_authentication)):
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_schema(db)
        target = db.execute("SELECT email,tenant_id FROM users WHERE id=? AND tenant_id=? AND role='investigator'",
                             (user_id, user.get("tenant_id", "default"))).fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")
        previous = db.execute("SELECT plan FROM user_plan_assignments WHERE user_id=?", (user_id,)).fetchone()
        db.execute("""INSERT INTO user_plan_assignments(user_id,plan,updated_at,updated_by) VALUES(?,?,?,?)
                      ON CONFLICT(user_id) DO UPDATE SET plan=excluded.plan,updated_at=excluded.updated_at,updated_by=excluded.updated_by""",
                   (user_id,payload.plan,now,user["email"]))
        audit.record(db, "entitlements.user_plan_assigned", actor=user, target_type="user", target_id=user_id,
                     details={"email": target["email"], "from": previous["plan"] if previous else "free",
                              "to": payload.plan})
    return {"user_id":user_id,"plan":payload.plan,"updated_at":now}


# Owner decision 2026-12-19: downloads and reports (PDF, CSV, Excel, JSON, GraphML, STIX, signed manifests and every
# browser-side export) need a paid plan. Free users can still search and see results on screen. The Super Admin is
# never blocked. Enforced on the server, so a modified browser cannot download either.
PLAN_REQUIRED = ("Downloads and reports are part of the Pro plan. You can still search and view results on screen. "
                 "Ask your administrator to move your account to Pro.")


def current_plan(user: dict) -> str:
    with connect() as db:
        ensure_schema(db)
        return _assigned_plan(db, user["id"])


def can_download(user: dict) -> bool:
    if os.getenv("AMLPRO_TEST_ALLOW_FREE_DOWNLOADS") == "1" and os.getenv("ENVIRONMENT", "production") in ("development", "test"):
        return True  # test suite only; never honoured in production
    return user.get("role") == SUPER_ADMIN or current_plan(user) == "pro"


def require_download_plan(user: dict) -> None:
    if not can_download(user):
        raise HTTPException(status_code=402, detail=PLAN_REQUIRED)


def download_user(user=Depends(get_current_user)):
    """Dependency for download endpoints: the signed-in user, refused with 402 unless their plan allows downloads."""
    require_download_plan(user)
    return user
