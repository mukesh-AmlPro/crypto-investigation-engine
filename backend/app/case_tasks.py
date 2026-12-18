"""Case tasks, deadlines and legal deadlines (roadmap S8.17.03 and S8.17.07).

A task belongs to one case: title, optional assignee (an active user of the same workspace), due date, kind
('task' or 'legal_deadline' such as a reporting or court date the team must meet) and status (open, done,
cancelled). Anyone who can edit the case manages its tasks; anyone who can open it sees them. The deadline list shows
the signed-in user's open tasks and legal deadlines across every case they can open, overdue first. Dates are
reminders the team sets: AMLPro does not calculate legal deadlines. Changes are case events.
"""
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
deadlines_router = APIRouter(prefix="/api/v1/case-deadlines", tags=["Case Management"])


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_tasks (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('task','legal_deadline')),
        assignee_user_id TEXT, assignee_email TEXT, due_date TEXT, status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','done','cancelled')),
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_case_tasks_case ON case_tasks(case_id, status)")


class TaskIn(BaseModel):
    model_config = {"extra": "forbid"}
    title: str = Field(min_length=3, max_length=300)
    kind: str = Field(default="task", pattern="^(task|legal_deadline)$")
    assignee_email: str = Field(default="", max_length=254)
    due_date: str = Field(default="", pattern=r"^(|\d{4}-\d{2}-\d{2})$")


class TaskUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    status: str | None = Field(default=None, pattern="^(open|done|cancelled)$")
    due_date: str | None = Field(default=None, pattern=r"^(|\d{4}-\d{2}-\d{2})$")
    assignee_email: str | None = Field(default=None, max_length=254)


def _date_ok(value: str):
    if value:
        try:
            date.fromisoformat(value)
        except ValueError:
            raise HTTPException(status_code=422, detail="Due date must be a real date (YYYY-MM-DD)")


def _overdue(row) -> bool:
    return row["status"] == "open" and bool(row["due_date"]) and row["due_date"] < date.today().isoformat()


def _pub(row) -> dict:
    return dict(row) | {"overdue": _overdue(row)}


@router.get("/{case_id}/tasks")
def list_tasks(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        rows = db.execute("SELECT * FROM case_tasks WHERE case_id=? ORDER BY status='open' DESC, coalesce(due_date,'9999'), created_at",
                          (case_id,)).fetchall()
    return {"items": [_pub(r) for r in rows]}


@router.post("/{case_id}/tasks", status_code=201)
def add_task(case_id: str, payload: TaskIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event, resolve_assignee
    _date_ok(payload.due_date)
    with connect() as db:
        ensure_schema(db)
        case = ensure_case(db, case_id, user)
        assignee = resolve_assignee(db, payload.assignee_email, case["tenant_id"]) if payload.assignee_email.strip() else None
        tid, now = str(uuid.uuid4()), datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO case_tasks VALUES (?,?,?,?,?,?,?,'open',?,?,?)",
                   (tid, case_id, payload.title.strip(), payload.kind, assignee["id"] if assignee else None,
                    assignee["email"] if assignee else None, payload.due_date or None, user["email"], now, now))
        record_event(db, case_id, "task_added", user["email"], {"task_id": tid, "kind": payload.kind, "due_date": payload.due_date or None}, user)
        return _pub(db.execute("SELECT * FROM case_tasks WHERE id=?", (tid,)).fetchone())


@router.patch("/{case_id}/tasks/{task_id}")
def update_task(case_id: str, task_id: str, payload: TaskUpdate, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event, resolve_assignee
    changes = payload.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Nothing to change")
    with connect() as db:
        ensure_schema(db)
        case = ensure_case(db, case_id, user)
        if not db.execute("SELECT 1 FROM case_tasks WHERE id=? AND case_id=?", (task_id, case_id)).fetchone():
            raise HTTPException(status_code=404, detail="Task not found")
        sets = {}
        if "status" in changes:
            sets["status"] = changes["status"]
        if "due_date" in changes:
            _date_ok(changes["due_date"])
            sets["due_date"] = changes["due_date"] or None
        if "assignee_email" in changes:
            a = resolve_assignee(db, changes["assignee_email"], case["tenant_id"]) if changes["assignee_email"].strip() else None
            sets["assignee_user_id"], sets["assignee_email"] = (a["id"], a["email"]) if a else (None, None)
        sets["updated_at"] = datetime.now(timezone.utc).isoformat()
        db.execute(f"UPDATE case_tasks SET {', '.join(k + '=?' for k in sets)} WHERE id=?", (*sets.values(), task_id))
        record_event(db, case_id, "task_updated", user["email"], {"task_id": task_id, **{k: v for k, v in sets.items() if k != 'updated_at'}}, user)
        return _pub(db.execute("SELECT * FROM case_tasks WHERE id=?", (task_id,)).fetchone())


@deadlines_router.get("")
def my_deadlines(mine_only: bool = True, user=Depends(get_current_user)):
    """Open tasks and legal deadlines across every case the user can open (overdue first)."""
    from app.case_members import ensure_schema as ensure_members
    from app.workspace_search import _case_scope
    with connect() as db:
        ensure_schema(db)
        ensure_members(db)
        scope, params = _case_scope(user)
        extra, extra_p = (" AND t.assignee_user_id=?", [user["id"]]) if mine_only else ("", [])
        rows = db.execute(f"""SELECT t.*, c.title AS case_title FROM case_tasks t JOIN cases c ON c.id=t.case_id
                              WHERE {scope} AND t.status='open'{extra} ORDER BY coalesce(t.due_date,'9999'), t.created_at LIMIT 200""",
                          (*params, *extra_p)).fetchall()
    items = [_pub(r) for r in rows]
    items.sort(key=lambda x: (not x["overdue"], x["due_date"] or "9999"))
    return {"items": items, "overdue": sum(1 for i in items if i["overdue"]),
            "note": "Deadlines are dates your team entered; AMLPro does not calculate legal deadlines."}
