"""Membership comparison and first-run onboarding (roadmap S12.19).

GET /api/v1/public/plans: the plans AMLPro offers today with their live monthly limits, read from the same table the
limits are enforced from. Both plans include the same tools; they differ only in monthly search allowances. There is
no checkout, price or trial timer: plans are assigned by the operator, and the page says so.

GET /api/v1/onboarding: the signed-in user's first-run checklist, each step marked done from their own records
(two-step sign-in, first wallet search, first case, first watched address, first report). Nothing is sent anywhere.
"""
from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.db import connect

public_router = APIRouter(prefix="/api/v1/public", tags=["Public website"])
router = APIRouter(prefix="/api/v1/onboarding", tags=["Onboarding"])
SHARED = ["Wallet and transaction investigation on the supported networks", "Sanctions screening (US OFAC and UK lists)",
          "Fund tracing and graph", "Cases, evidence vault and signed reports", "Monitoring and alerts", "OSINT lookups"]


@public_router.get("/plans")
def plans():
    from app.entitlements import PLANS, ensure_schema
    with connect() as db:
        ensure_schema(db)
        rows = {r["plan"]: dict(r) for r in db.execute("SELECT plan, wallet_searches, transaction_searches FROM plan_entitlements")}
    items = [{"plan": p, "name": p.capitalize(), "monthly_wallet_searches": rows.get(p, {}).get("wallet_searches"),
              "monthly_transaction_searches": rows.get(p, {}).get("transaction_searches"), "includes": SHARED} for p in PLANS]
    return {"plans": items, "checkout": False,
            "note": "Both plans include the same tools and differ only in monthly search allowances, which reset on the first "
                    "day of each month. There is no online payment: the Pro plan is assigned by the operator. Results are "
                    "investigative leads, not proof."}


def _t(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None


@router.get("")
def onboarding(user=Depends(get_current_user)):
    from app import mfa
    uid, tenant = user["id"], user.get("tenant_id", "default")
    with connect() as db:
        steps = [
            ("mfa", "Turn on two-step sign-in", bool(mfa.is_enabled(db, uid)), "#account"),
            ("search", "Investigate a wallet", _t(db, "search_usage") and bool(db.execute(
                "SELECT 1 FROM search_usage WHERE user_id=? AND status='consumed' LIMIT 1", (uid,)).fetchone()), "#investigate"),
            ("case", "Open your first case", bool(db.execute(
                "SELECT 1 FROM cases WHERE owner_user_id=? AND tenant_id=? LIMIT 1", (uid, tenant)).fetchone()) if _t(db, "cases") else False, "#cases"),
            ("watch", "Watch an address for new activity", _t(db, "watchlist") and bool(db.execute(
                "SELECT 1 FROM watchlist WHERE owner_user_id=? AND kind='watch' LIMIT 1", (uid,)).fetchone()), "#monitoring"),
            ("report", "Export a case report", _t(db, "case_events") and bool(db.execute(
                "SELECT 1 FROM case_events WHERE event_type='report_generated' AND actor=? LIMIT 1", (user["email"],)).fetchone()), "#cases"),
        ]
    items = [{"step": k, "title": t, "done": bool(d), "link": l} for k, t, d, l in steps]
    return {"steps": items, "done": sum(i["done"] for i in items), "total": len(items)}
