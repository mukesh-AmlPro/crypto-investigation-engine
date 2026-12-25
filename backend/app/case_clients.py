"""Client workspace access (roadmap S1.12.02).

A professional investigator often works a case for a client (a victim, a company, a law firm). The case owner or a
Super Admin can give a named client account from the same workspace a client view of one case. A client sees only:
the case title, status, priority and dates, plus updates the investigator explicitly wrote for the client. Clients
never see notes, evidence, addresses, findings, events or other cases: the full case routes still go through
case_management.ensure_case, which does not admit clients. Granting, revoking and every client update are recorded
as case events and in the audit log.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import release_gate
from app.auth import get_current_user
from app.db import connect
from app.intel.reports import canonical_hash
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
client_router = APIRouter(prefix="/api/v1/client/cases", tags=["Client workspace"])
CLIENT_FIELDS = ("id", "title", "status", "priority", "created_at", "updated_at", "closed_at")


def _now():
    return datetime.now(timezone.utc).isoformat()


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_clients (
        case_id TEXT NOT NULL, user_id TEXT NOT NULL, added_by TEXT NOT NULL, added_at TEXT NOT NULL,
        PRIMARY KEY (case_id, user_id))""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_case_clients_user ON case_clients(user_id)")
    db.execute("""CREATE TABLE IF NOT EXISTS case_client_updates (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, body TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_client_updates_no_edit BEFORE UPDATE ON case_client_updates
        BEGIN SELECT RAISE(ABORT, 'client updates cannot be edited; post a correction instead'); END""")


def _owner_case(db, case_id, user):
    from app.case_management import ensure_case
    row = ensure_case(db, case_id, user, allow_reviewer=True)
    if user["role"] != SUPER_ADMIN and user["id"] != row["owner_user_id"]:
        raise HTTPException(status_code=403, detail="Only the case owner or a Super Admin can manage client access")
    return row


def _clients(db, case_id):
    return [dict(r) for r in db.execute("""SELECT c.user_id, u.email, c.added_by, c.added_at FROM case_clients c
        JOIN users u ON u.id=c.user_id WHERE c.case_id=? ORDER BY u.email""", (case_id,))]


def _updates(db, case_id):
    return [dict(r) for r in db.execute("SELECT id, body, created_by, created_at FROM case_client_updates WHERE case_id=? "
                                        "ORDER BY created_at DESC LIMIT 200", (case_id,))]


class ClientIn(BaseModel):
    model_config = {"extra": "forbid"}
    email: str = Field(min_length=3, max_length=254)


class UpdateIn(BaseModel):
    model_config = {"extra": "forbid"}
    body: str = Field(min_length=3, max_length=5000)


@router.get("/{case_id}/clients")
def list_clients(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        row = ensure_case(db, case_id, user, allow_reviewer=True)
        return {"items": _clients(db, case_id), "updates": _updates(db, case_id),
                "can_manage": user["role"] == SUPER_ADMIN or user["id"] == row["owner_user_id"]}


@router.post("/{case_id}/clients", status_code=201)
def add_client(case_id: str, payload: ClientIn, user=Depends(get_current_user)):
    from app.case_management import record_event, resolve_assignee
    with connect() as db:
        ensure_schema(db)
        row = _owner_case(db, case_id, user)
        client = resolve_assignee(db, payload.email.strip(), row["tenant_id"], role_name="Client")
        if client is None:
            raise HTTPException(status_code=422, detail="Enter the client's account email")
        db.execute("INSERT OR IGNORE INTO case_clients VALUES (?,?,?,?)", (case_id, client["id"], user["email"], _now()))
        record_event(db, case_id, "client_access_granted", user["email"], {"client": client["email"]}, user)
        return {"items": _clients(db, case_id)}


@router.delete("/{case_id}/clients/{client_user_id}")
def remove_client(case_id: str, client_user_id: str, user=Depends(get_current_user)):
    from app.case_management import record_event
    with connect() as db:
        ensure_schema(db)
        _owner_case(db, case_id, user)
        row = db.execute("SELECT u.email FROM case_clients c JOIN users u ON u.id=c.user_id WHERE c.case_id=? AND c.user_id=?",
                         (case_id, client_user_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="This account has no client access to the case")
        db.execute("DELETE FROM case_clients WHERE case_id=? AND user_id=?", (case_id, client_user_id))
        record_event(db, case_id, "client_access_revoked", user["email"], {"client": row[0]}, user)
        return {"items": _clients(db, case_id)}


@router.post("/{case_id}/client-updates", status_code=201)
def post_update(case_id: str, payload: UpdateIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        case = ensure_case(db, case_id, user)       # owner, assignee, editor or Super Admin
        release_gate.gate(db, user, "client_update", case_id, payload.body.strip(), title=case["title"], case_id=case_id)
        uid = str(uuid.uuid4())
        db.execute("INSERT INTO case_client_updates VALUES (?,?,?,?,?)", (uid, case_id, payload.body.strip(), user["email"], _now()))
        record_event(db, case_id, "client_update_posted", user["email"], {"update_id": uid, "characters": len(payload.body)}, user)
        return {"updates": _updates(db, case_id)}


def _client_rows(db, user):
    ensure_schema(db)
    return db.execute("""SELECT cs.* FROM cases cs JOIN case_clients c ON c.case_id=cs.id
                         WHERE c.user_id=? AND cs.tenant_id=? ORDER BY cs.updated_at DESC""",
                      (user["id"], user.get("tenant_id", "default"))).fetchall()


@client_router.get("")
def my_client_cases(user=Depends(get_current_user)):
    with connect() as db:
        return {"items": [{k: r[k] for k in CLIENT_FIELDS} for r in _client_rows(db, user)]}


@client_router.get("/{case_id}")
def my_client_case(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        row = next((r for r in _client_rows(db, user) if r["id"] == case_id), None)
        if row is None:
            raise HTTPException(status_code=404, detail="Investigation case not found")
        from app.case_tasks import ensure_schema as ensure_tasks
        ensure_tasks(db)
        counts = {r[0]: r[1] for r in db.execute("SELECT status, COUNT(*) FROM case_tasks WHERE case_id=? GROUP BY status", (case_id,))}
        progress = {"tasks_done": counts.get("done", 0), "tasks_open": counts.get("open", 0),
                    "note": "Counts only; task details stay internal to the investigation team."}
        updates = [u for u in _updates(db, case_id) if release_gate.may_leave(db, row["tenant_id"], "client_update", case_id, canonical_hash(u["body"]))]
        return {**{k: row[k] for k in CLIENT_FIELDS}, "updates": updates, "progress": progress,
                "note": "This is the client view. It shows only updates your investigator wrote for you."}
