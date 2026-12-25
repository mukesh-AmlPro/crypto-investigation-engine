"""Commercial-ready plan entitlements and monthly search metering.

Free access is the default until billing is enabled. Quotas are enforced by the
API, not by the browser. Reservations are atomic so concurrent requests cannot
overspend a monthly allowance; unsuccessful provider requests release them.
"""
import os
import sqlite3
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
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
        plan = _assigned_plan(db, user["id"])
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
                "capabilities": {**CAPABILITIES["pro"], "browse_datasets": True},
                "message": "Super Admin: searches are recorded but not limited."}
    capabilities = CAPABILITIES[plan]
    message = ("Free access is active." if plan == "free" else
               f"{plan.capitalize()} plan assigned by your administrator.")
    return {"plan":plan,"period":period,"usage":usage,"billing_enabled":False,"capabilities":capabilities,
            "message":message + " Paid plan checkout is not enabled."}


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
        assignments = [dict(r) for r in db.execute(
            "SELECT a.user_id,u.email,a.plan,a.updated_at,a.updated_by FROM user_plan_assignments a "
            "JOIN users u ON u.id=a.user_id WHERE u.tenant_id=? ORDER BY u.email",
            (user.get("tenant_id", "default"),))]
    for p in plans:
        p["capabilities"] = CAPABILITIES.get(p["plan"], {})
    return {"plans":plans,"assignments":assignments,"billing_enabled":False,
            "visibility_note": "Investigators never browse the imported datasets; they see dataset labels only for an address they "
                               "look up. Downloads and reports need the Pro plan. The Super Admin sees and downloads everything."}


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
