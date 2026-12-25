"""An optional limit of searches for one case, set by the case owner or the Super Admin (roadmap S1.18.06).

A search counts for a case when the case itself starts it (pursuit, on-chain check of a loss) or when the person works on that case and the
browser names it in X-AMLPro-Case. The limit is checked in the same transaction that reserves the search, before any provider is asked, and
holds for everyone, the Super Admin included, until it is changed. Failed searches are given back, as for the monthly plan. No limit is set
by default. A search that nobody assigned to a case cannot be recognised as work for it, so it is not counted; the page says so.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.case_management import ensure_case, record_event, utc_now
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
NOTE = ("Counted: searches started inside the case, and searches made while you count your work towards it. Searches made without choosing the case, "
        "downloads and automatic monitoring are not counted. Monthly plan limits stay in force.")


def ensure_schema(db):
    from app.entitlements import ensure_schema as ensure_usage
    ensure_usage(db)
    db.execute("""CREATE TABLE IF NOT EXISTS case_search_limits (
        case_id TEXT PRIMARY KEY, max_searches INTEGER NOT NULL CHECK(max_searches >= 1), set_by TEXT NOT NULL, set_at TEXT NOT NULL)""")


def used(db, case_id: str) -> dict:
    rows = dict(db.execute("SELECT status, COUNT(*) FROM search_usage WHERE case_id=? AND status IN ('reserved','consumed') GROUP BY status", (case_id,)).fetchall())
    return {"used": rows.get("consumed", 0), "running": rows.get("reserved", 0)}


def check(db, case_id: str) -> None:
    """Refuse the next search when the case has reached its limit. The caller holds the write lock."""
    row = db.execute("SELECT max_searches FROM case_search_limits WHERE case_id=?", (case_id,)).fetchone()
    if row is None:
        return
    count = sum(used(db, case_id).values())
    if count >= row["max_searches"]:
        raise HTTPException(status_code=429, detail={"code": "case_search_limit_reached", "case_id": case_id, "limit": row["max_searches"], "used": count,
                                                     "message": f"This case has reached its limit of {row['max_searches']} search{'' if row['max_searches'] == 1 else 'es'}. The case owner or the Super Admin can change it."})


def state(db, row, user: dict) -> dict:
    limit = db.execute("SELECT * FROM case_search_limits WHERE case_id=?", (row["id"],)).fetchone()
    count = used(db, row["id"])
    return {"case_id": row["id"], "limit": limit["max_searches"] if limit else None, "set_by": limit["set_by"] if limit else None, "set_at": limit["set_at"] if limit else None,
            **count, "remaining": max(0, limit["max_searches"] - sum(count.values())) if limit else None,
            "can_set": user["role"] == SUPER_ADMIN or user["id"] == row["owner_user_id"], "note": NOTE}


class LimitIn(BaseModel):
    model_config = {"extra": "forbid"}
    max_searches: int | None = Field(ge=1, le=100000)


@router.get("/{case_id}/search-limit")
def get_limit(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        return state(db, ensure_case(db, case_id, user, allow_reviewer=True), user)


@router.put("/{case_id}/search-limit")
def set_limit(case_id: str, payload: LimitIn, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        row = ensure_case(db, case_id, user, allow_reviewer=True)
        if user["role"] != SUPER_ADMIN and user["id"] != row["owner_user_id"]:
            raise HTTPException(status_code=403, detail="Only the case owner or the Super Admin can set the search limit")
        old = db.execute("SELECT max_searches FROM case_search_limits WHERE case_id=?", (case_id,)).fetchone()
        if payload.max_searches is None:
            db.execute("DELETE FROM case_search_limits WHERE case_id=?", (case_id,))
        else:
            db.execute("""INSERT INTO case_search_limits VALUES (?,?,?,?) ON CONFLICT(case_id) DO UPDATE SET max_searches=excluded.max_searches,
                          set_by=excluded.set_by, set_at=excluded.set_at""", (case_id, payload.max_searches, user["email"], utc_now()))
        record_event(db, case_id, "search_limit_changed", user["email"], {"from": old["max_searches"] if old else None, "to": payload.max_searches}, user)
        return state(db, row, user)
