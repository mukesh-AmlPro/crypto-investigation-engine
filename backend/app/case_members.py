"""Case-level permissions: share a case with named teammates only (roadmap S1.12.01).

Without a share, a case is visible to its owner, assignee, reviewer and the Super Admin (unchanged). The owner
(or a Super Admin) may add named teammates from the same tenant as 'viewer' (read the case, its evidence and
events) or 'editor' (also change it). Every check stays server-side in case_management.ensure_case; removed
members lose access on their next request. Shares and removals are recorded as case events and in the audit log.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
ACCESS = ("viewer", "editor")
MAX_MEMBERS = 25


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_members (
        case_id TEXT NOT NULL, user_id TEXT NOT NULL, access TEXT NOT NULL CHECK(access IN ('viewer','editor')),
        added_by TEXT NOT NULL, added_at TEXT NOT NULL, PRIMARY KEY (case_id, user_id))""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_case_members_user ON case_members(user_id)")


def member_access(db, case_id: str, user_id: str) -> str | None:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='case_members'").fetchone():
        return None
    row = db.execute("SELECT access FROM case_members WHERE case_id=? AND user_id=?", (case_id, user_id)).fetchone()
    return row[0] if row else None


def member_access_standalone(case_id: str, user_id: str) -> str | None:
    with connect() as db:
        return member_access(db, case_id, user_id)


class MemberIn(BaseModel):
    model_config = {"extra": "forbid"}
    email: str = Field(min_length=3, max_length=254)
    access: str = Field(pattern="^(viewer|editor)$")


def _owner_case(db, case_id: str, user: dict):
    from app.case_management import ensure_case
    row = ensure_case(db, case_id, user, allow_reviewer=True)
    if user["role"] != SUPER_ADMIN and user["id"] != row["owner_user_id"]:
        raise HTTPException(status_code=403, detail="Only the case owner or a Super Admin can change who the case is shared with")
    return row


def _list(db, case_id):
    return [dict(r) for r in db.execute("""SELECT m.user_id, u.email, m.access, m.added_by, m.added_at FROM case_members m
        JOIN users u ON u.id=m.user_id WHERE m.case_id=? ORDER BY u.email""", (case_id,))]


@router.get("/{case_id}/members")
def list_members(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        row = ensure_case(db, case_id, user, allow_reviewer=True)
        return {"case_id": case_id, "owner_user_id": row["owner_user_id"], "items": _list(db, case_id),
                "can_manage": user["role"] == SUPER_ADMIN or user["id"] == row["owner_user_id"]}


@router.post("/{case_id}/members", status_code=201)
def add_member(case_id: str, payload: MemberIn, user=Depends(get_current_user)):
    from app.case_management import record_event, resolve_assignee
    with connect() as db:
        ensure_schema(db)
        row = _owner_case(db, case_id, user)
        member = resolve_assignee(db, payload.email.strip(), row["tenant_id"], role_name="Teammate")
        if member is None:
            raise HTTPException(status_code=422, detail="No active teammate with that email in this workspace")
        if member["id"] == row["owner_user_id"]:
            raise HTTPException(status_code=422, detail="The owner already has full access")
        exists = member_access(db, case_id, member["id"])
        if exists is None and db.execute("SELECT COUNT(*) FROM case_members WHERE case_id=?", (case_id,)).fetchone()[0] >= MAX_MEMBERS:
            raise HTTPException(status_code=409, detail=f"A case can be shared with at most {MAX_MEMBERS} teammates")
        db.execute("""INSERT INTO case_members (case_id,user_id,access,added_by,added_at) VALUES (?,?,?,?,?)
                      ON CONFLICT(case_id,user_id) DO UPDATE SET access=excluded.access""",
                   (case_id, member["id"], payload.access, user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "member_shared" if exists is None else "member_access_changed", user["email"],
                     {"member": member["email"], "access": payload.access, "previous": exists}, user)
        return {"case_id": case_id, "items": _list(db, case_id)}


@router.delete("/{case_id}/members/{member_user_id}")
def remove_member(case_id: str, member_user_id: str, user=Depends(get_current_user)):
    from app.case_management import record_event
    with connect() as db:
        ensure_schema(db)
        _owner_case(db, case_id, user)
        row = db.execute("SELECT u.email FROM case_members m JOIN users u ON u.id=m.user_id WHERE m.case_id=? AND m.user_id=?",
                         (case_id, member_user_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="This teammate does not have shared access")
        db.execute("DELETE FROM case_members WHERE case_id=? AND user_id=?", (case_id, member_user_id))
        record_event(db, case_id, "member_removed", user["email"], {"member": row[0]}, user)
        return {"case_id": case_id, "items": _list(db, case_id)}
