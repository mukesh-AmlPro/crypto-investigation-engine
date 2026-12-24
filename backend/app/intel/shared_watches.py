"""Shared team watchlists (roadmap S6.13.04): view-only access to a teammate's watched wallets.

An investigator may let a named active user of the same workspace see their watched wallets, including ones added later. The teammate
sees network, address, last check and the wallet's alerts by type, severity, status, time and transaction. They cannot change rules,
acknowledge alerts or stop monitoring. Personal notes, bookmarks, rules and alert details are not shared, because details can name the
owner's own cases. Access is read from the share on every request, so removing it takes effect at once. Changes are audited.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/monitoring/shares", tags=["Monitoring and alerts"])
MAX_MEMBERS, MAX_WATCHES, RECENT = 25, 500, 5
NOTE = "View only. Notes, bookmarks, rules and alert details stay with the owner. Ask the owner to act on an alert or assign it to you."


class ShareIn(BaseModel):
    model_config = {"extra": "forbid"}
    email: str = Field(min_length=3, max_length=254)


def ensure_schema(db) -> None:
    from app.intel import monitoring
    monitoring.ensure_schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS watchlist_shares (tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL, member_user_id TEXT NOT NULL,
                  created_at TEXT NOT NULL, PRIMARY KEY (owner_user_id, member_user_id))""")


def _tenant(user: dict) -> str:
    return user.get("tenant_id", "default")


def _members(db, user: dict) -> list[dict]:
    return [dict(r) for r in db.execute("""SELECT u.id, u.email, u.display_name AS name, u.is_active AS active, s.created_at FROM watchlist_shares s
        JOIN users u ON u.id=s.member_user_id WHERE s.owner_user_id=? AND s.tenant_id=? ORDER BY u.email""", (user["id"], _tenant(user)))]


@router.get("")
def shares(user=Depends(get_current_user)):
    """Who can see my list, and the lists others share with me."""
    tenant = _tenant(user)
    with connect() as db:
        ensure_schema(db)
        watches = [dict(r) for r in db.execute("""SELECT w.id, w.network, w.address, o.email AS owner_email, r.last_checked_at, COALESCE(r.enabled,1) AS monitoring_on
            FROM watchlist_shares s JOIN users o ON o.id=s.owner_user_id AND o.tenant_id=s.tenant_id
            JOIN watchlist w ON w.owner_user_id=s.owner_user_id AND w.tenant_id=s.tenant_id AND w.kind='watch'
            LEFT JOIN monitor_rules r ON r.watch_id=w.id
            WHERE s.member_user_id=? AND s.tenant_id=? ORDER BY o.email, w.created_at DESC, w.id LIMIT ?""", (user["id"], tenant, MAX_WATCHES + 1))]
        more, watches = len(watches) > MAX_WATCHES, watches[:MAX_WATCHES]
        for w in watches:
            w["monitoring_on"] = bool(w["monitoring_on"])
            w["open_alerts"] = db.execute("SELECT COUNT(*) FROM monitor_alerts WHERE watch_id=? AND tenant_id=? AND status<>'resolved'", (w["id"], tenant)).fetchone()[0]
            w["recent_alerts"] = [dict(r) for r in db.execute("""SELECT alert_type, severity, status, tx_hash, created_at FROM monitor_alerts
                WHERE watch_id=? AND tenant_id=? ORDER BY created_at DESC, id DESC LIMIT ?""", (w["id"], tenant, RECENT))]
        return {"shared_with": _members(db, user), "shared_with_me": watches, "more_available": more, "note": NOTE}


@router.post("", status_code=201)
def share(payload: ShareIn, user=Depends(get_current_user)):
    from app.case_management import resolve_assignee
    with connect() as db:
        ensure_schema(db)
        member = resolve_assignee(db, payload.email, _tenant(user), role_name="Teammate")
        if member is None or member["id"] == user["id"]:
            raise HTTPException(status_code=422, detail="Enter the email of another person in your team")
        members = _members(db, user)
        if any(m["id"] == member["id"] for m in members):
            raise HTTPException(status_code=409, detail="Your watchlist is already shared with this person")
        if len(members) >= MAX_MEMBERS:
            raise HTTPException(status_code=409, detail=f"A watchlist can be shared with at most {MAX_MEMBERS} people")
        db.execute("INSERT INTO watchlist_shares VALUES (?,?,?,?)", (_tenant(user), user["id"], member["id"], datetime.now(timezone.utc).isoformat()))
        audit.record(db, "watchlist.shared", actor=user, target_type="user", target_id=member["id"], details={"access": "view"})
        return {"shared_with": _members(db, user)}


@router.delete("/{member_user_id}")
def unshare(member_user_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        if not db.execute("DELETE FROM watchlist_shares WHERE owner_user_id=? AND member_user_id=? AND tenant_id=?", (user["id"], member_user_id, _tenant(user))).rowcount:
            raise HTTPException(status_code=404, detail="Your watchlist is not shared with this person")
        audit.record(db, "watchlist.unshared", actor=user, target_type="user", target_id=member_user_id)
        return {"shared_with": _members(db, user)}
