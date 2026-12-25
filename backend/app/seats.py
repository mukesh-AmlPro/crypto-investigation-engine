"""An optional number of seats for an organisation, set by the Super Admin (roadmap S1.18.02). Off by default; no price and no payment.

A seat is an active investigator account; the Super Admin has none. At the limit no account can be created, approved or switched on again.
Lowering the number never switches anybody off: the page shows how many are too many. Every change is a new dated row.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import require_recent_authentication, require_roles
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin/seats", tags=["Plan administration"])
NOTE = "A seat is an active investigator account. Without a number there is no limit. A lower number switches nobody off; it only stops new accounts."


def ensure_schema(db):
    db.execute("CREATE TABLE IF NOT EXISTS organisation_seats (seq INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL, seats INTEGER CHECK(seats IS NULL OR seats >= 1), set_by TEXT NOT NULL, set_at TEXT NOT NULL)")
    for op in ("UPDATE", "DELETE"):
        db.execute(f"CREATE TRIGGER IF NOT EXISTS organisation_seats_no_{op.lower()} BEFORE {op} ON organisation_seats BEGIN SELECT RAISE(ABORT, 'seat history is append-only'); END")


def state(db, tenant: str) -> dict:
    ensure_schema(db)
    history = [dict(r) for r in db.execute("SELECT seats, set_by, set_at FROM organisation_seats WHERE tenant_id=? ORDER BY seq DESC LIMIT 50", (tenant,))]
    seats = history[0]["seats"] if history else None
    used = db.execute("SELECT COUNT(*) FROM users WHERE tenant_id=? AND is_active=1 AND role='investigator'", (tenant,)).fetchone()[0]
    return {"seats": seats, "used": used, "free": None if seats is None else max(0, seats - used), "over": seats is not None and used > seats, "history": history, "note": NOTE}


def take(db, tenant: str) -> None:
    """Call before one more account becomes active, in the transaction that does it."""
    ensure_schema(db)
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")  # two approvals at once cannot both take the last seat
    s = state(db, tenant)
    if s["seats"] is not None and s["used"] >= s["seats"]:
        raise HTTPException(status_code=409, detail=f"All {s['seats']} seats of the organisation are in use. Switch off an account or raise the number of seats first.")


class SeatsIn(BaseModel):
    model_config = {"extra": "forbid"}
    seats: int | None = Field(ge=1, le=100000)


@router.get("")
def get_seats(user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        return state(db, user.get("tenant_id", "default"))


@router.put("")
def set_seats(payload: SeatsIn, user=Depends(require_roles(SUPER_ADMIN)), _step_up=Depends(require_recent_authentication)):
    from app.case_management import utc_now
    tenant = user.get("tenant_id", "default")
    with connect() as db:
        before = state(db, tenant)["seats"]
        if before != payload.seats:
            db.execute("INSERT INTO organisation_seats (tenant_id,seats,set_by,set_at) VALUES (?,?,?,?)", (tenant, payload.seats, user["email"], utc_now()))
            audit.record(db, "entitlements.seats_changed", actor=user, target_type="organisation", target_id=tenant, details={"from": before, "to": payload.seats})
        return state(db, tenant)
