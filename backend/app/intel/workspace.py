"""Personal investigation workspace: saved investigations, bookmarks and
watchlists with re-screening. Public searches never create cases."""
import hashlib
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_recent_authentication, require_roles
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel import sanctions
from app.retention import retention_deadline, retention_expired
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/workspace", tags=["Personal workspace"])


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS watchlist (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL, network TEXT NOT NULL,
        address TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'watch',
        created_at TEXT NOT NULL, last_screened_at TEXT, last_result TEXT, alert INTEGER NOT NULL DEFAULT 0,
        UNIQUE(owner_user_id, network, address, kind))""")
    db.execute("""CREATE TABLE IF NOT EXISTS investigations (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL, title TEXT NOT NULL,
        network TEXT, address TEXT, notes TEXT NOT NULL DEFAULT '', snapshot_json TEXT NOT NULL DEFAULT '{}',
        graph_json TEXT NOT NULL DEFAULT '{}', snapshot_sha256 TEXT, case_id TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        retention_until TEXT, legal_hold INTEGER NOT NULL DEFAULT 0,
        deletion_requested_at TEXT, deletion_requested_by TEXT)""")
    columns = {row["name"] for row in db.execute("PRAGMA table_info(investigations)")}
    migrations = {
        "retention_until": "TEXT",
        "legal_hold": "INTEGER NOT NULL DEFAULT 0",
        "deletion_requested_at": "TEXT",
        "deletion_requested_by": "TEXT",
    }
    for name, declaration in migrations.items():
        if name not in columns:
            db.execute(f"ALTER TABLE investigations ADD COLUMN {name} {declaration}")
    for row in db.execute("SELECT id, created_at FROM investigations WHERE retention_until IS NULL OR retention_until=''").fetchall():
        try:
            deadline = retention_deadline(row["created_at"])
        except (TypeError, ValueError, OverflowError):
            deadline = retention_deadline(now())
        db.execute("UPDATE investigations SET retention_until=? WHERE id=?", (deadline, row["id"]))


class WatchIn(BaseModel):
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(min_length=2, max_length=130)
    note: str = Field(default="", max_length=1000)
    kind: str = Field(default="watch", pattern="^(watch|bookmark)$")


class InvestigationIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    network: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=130)
    notes: str = Field(default="", max_length=20000)
    snapshot: dict = Field(default_factory=dict)
    graph: dict = Field(default_factory=dict)
    case_id: str | None = Field(default=None, max_length=80)


class LegalHoldUpdate(BaseModel):
    legal_hold: bool


class InvestigationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    notes: str | None = Field(default=None, max_length=20000)
    graph: dict | None = None
    snapshot: dict | None = None


def _screen_row(db, row) -> dict:
    result = sanctions.screen_address(db, row["network"], row["address"])
    alert = result["classification"] in ("Confirmed sanctions address match", "Potential match")
    changed = row["last_result"] != result["classification"]
    db.execute("UPDATE watchlist SET last_screened_at=?, last_result=?, alert=? WHERE id=?",
               (now(), result["classification"], int(alert), row["id"]))
    return {"id": row["id"], "network": row["network"], "address": row["address"], "classification": result["classification"],
            "alert": alert, "changed": changed and row["last_result"] is not None}


def rescreen_watchlists(owner: str | None = None) -> dict:
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT * FROM watchlist" + (" WHERE owner_user_id=?" if owner else ""), ((owner,) if owner else ())).fetchall()
        results = [_screen_row(db, r) for r in rows]
        audit.record(db, "watchlist.rescreened", actor={"email": "system:rescreen"}, details={
            "addresses": len(results), "alerts": sum(r["alert"] for r in results), "changed": sum(r["changed"] for r in results)})
    return {"screened": len(results), "alerts": sum(r["alert"] for r in results), "changed": [r for r in results if r["changed"]]}


@router.get("/watchlist")
def list_watchlist(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT * FROM watchlist WHERE owner_user_id=? ORDER BY alert DESC, created_at DESC", (user["id"],)).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/watchlist", status_code=201)
def add_watch(payload: WatchIn, user=Depends(get_current_user)):
    if payload.network not in ORDER:
        raise HTTPException(status_code=422, detail="Unsupported network")
    try:
        address = validate(payload.network, payload.address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with connect() as db:
        ensure_schema(db)
        if db.execute("SELECT 1 FROM watchlist WHERE owner_user_id=? AND network=? AND address=? AND kind=?",
                      (user["id"], payload.network, address, payload.kind)).fetchone():
            raise HTTPException(status_code=409, detail="Already in your list")
        wid = str(uuid.uuid4())
        db.execute("INSERT INTO watchlist (id,tenant_id,owner_user_id,network,address,note,kind,created_at) VALUES (?,?,?,?,?,?,?,?)",
                   (wid, user.get("tenant_id", "default"), user["id"], payload.network, address, payload.note, payload.kind, now()))
        row = db.execute("SELECT * FROM watchlist WHERE id=?", (wid,)).fetchone()
        result = _screen_row(db, row)
        audit.record(db, "watchlist.added", actor=user, target_type="address", target_id=f"{payload.network}:{address}",
                     details={"kind": payload.kind, "screening": result["classification"]})
        return dict(db.execute("SELECT * FROM watchlist WHERE id=?", (wid,)).fetchone())


@router.delete("/watchlist/{item_id}")
def remove_watch(item_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        if db.execute("DELETE FROM watchlist WHERE id=? AND owner_user_id=?", (item_id, user["id"])).rowcount == 0:
            raise HTTPException(status_code=404, detail="Not found")
        audit.record(db, "watchlist.removed", actor=user, target_type="watchlist", target_id=item_id)
    return {"status": "removed"}


@router.post("/watchlist/rescreen")
def rescreen_mine(user=Depends(get_current_user)):
    return rescreen_watchlists(user["id"])


def _snapshot_hash(snapshot: dict) -> str:
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, default=str).encode()).hexdigest()


def investigation_summary(db, user, q=None, limit=200):
    scope = "owner_user_id=? AND tenant_id=?"
    params = [user["id"], user.get("tenant_id", "default")]
    if q:
        scope += " AND (title LIKE ? OR address LIKE ? OR notes LIKE ?)"
        params += [f"%{q}%"] * 3
    total = db.execute(f"SELECT COUNT(*) FROM investigations WHERE {scope}", params).fetchone()[0]
    rows = db.execute(
        f"SELECT id,title,network,address,case_id,snapshot_sha256,created_at,updated_at,retention_until,legal_hold,deletion_requested_at "
        f"FROM investigations WHERE {scope} ORDER BY updated_at DESC, id DESC LIMIT ?", (*params, limit)).fetchall()
    return {"total": total, "items": [{**dict(r), "legal_hold": bool(r["legal_hold"])} for r in rows]}


@router.get("/investigations")
def list_investigations(q: str | None = Query(default=None, max_length=100), user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        return investigation_summary(db, user, q)


@router.post("/investigations", status_code=201)
def save_investigation(payload: InvestigationIn, user=Depends(get_current_user)):
    iid = "INV-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:8].upper()
    ts = now()
    with connect() as db:
        ensure_schema(db)
        db.execute("""INSERT INTO investigations (id,tenant_id,owner_user_id,title,network,address,notes,snapshot_json,graph_json,
                      snapshot_sha256,case_id,created_at,updated_at,retention_until,legal_hold)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
                   (iid, user.get("tenant_id", "default"), user["id"], payload.title, payload.network, payload.address, payload.notes,
                    json.dumps(payload.snapshot, default=str), json.dumps(payload.graph, default=str), _snapshot_hash(payload.snapshot),
                    payload.case_id, ts, ts, retention_deadline(ts)))
        audit.record(db, "investigation.saved", actor=user, target_type="investigation", target_id=iid,
                     details={"network": payload.network, "address": payload.address})
    return get_investigation(iid, user)


def _load(db, iid, user, *, allow_admin: bool = False):
    ensure_schema(db)
    if allow_admin and user.get("role") == SUPER_ADMIN:
        row = db.execute("SELECT * FROM investigations WHERE id=? AND tenant_id=?",
                         (iid, user.get("tenant_id", "default"))).fetchone()
    else:
        row = db.execute("SELECT * FROM investigations WHERE id=? AND owner_user_id=? AND tenant_id=?",
                         (iid, user["id"], user.get("tenant_id", "default"))).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return row


@router.get("/investigations/{iid}")
def get_investigation(iid: str, user=Depends(get_current_user)):
    with connect() as db:
        row = _load(db, iid, user)
    item = dict(row)
    item["legal_hold"] = bool(item.get("legal_hold"))
    item["snapshot"] = json.loads(item.pop("snapshot_json"))
    item["graph"] = json.loads(item.pop("graph_json"))
    item["snapshot_integrity"] = "intact" if _snapshot_hash(item["snapshot"]) == item["snapshot_sha256"] else "modified"
    return item


@router.patch("/investigations/{iid}")
def update_investigation(iid: str, payload: InvestigationUpdate, user=Depends(get_current_user)):
    with connect() as db:
        _load(db, iid, user)
        changes = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
        sets, values = [], []
        for k, v in changes.items():
            if k in ("graph", "snapshot"):
                sets.append(f"{k}_json=?")
                values.append(json.dumps(v, default=str))
                if k == "snapshot":
                    sets.append("snapshot_sha256=?")
                    values.append(_snapshot_hash(v))
            else:
                sets.append(f"{k}=?")
                values.append(v)
        if sets:
            db.execute(f"UPDATE investigations SET {', '.join(sets)}, updated_at=? WHERE id=?", (*values, now(), iid))
            audit.record(db, "investigation.updated", actor=user, target_type="investigation", target_id=iid,
                         details={"fields": sorted(changes)})
    return get_investigation(iid, user)


def _linked_case_policy(db, row, user) -> tuple[str | None, bool, str | None]:
    case_id = row["case_id"]
    if not case_id:
        return None, False, None
    # Apply the same tenant and owner/assignee/Super Admin authorization as
    # case reads. A saved investigation's arbitrary case_id must not become a
    # side channel for another investigator's retention or hold state.
    from app.case_management import ensure_case
    case = ensure_case(db, case_id, user)
    return case["retention_until"], bool(case["legal_hold"]), case["status"]


@router.patch("/investigations/{iid}/legal-hold")
def set_investigation_legal_hold(iid: str, payload: LegalHoldUpdate,
                                 user=Depends(require_roles(SUPER_ADMIN)),
                                 _step_up=Depends(require_recent_authentication)):
    with connect() as db:
        _load(db, iid, user, allow_admin=True)
        db.execute("UPDATE investigations SET legal_hold=? WHERE id=?", (int(payload.legal_hold), iid))
        audit.record(db, "investigation.legal_hold_changed", actor=user, target_type="investigation",
                     target_id=iid, details={"legal_hold": payload.legal_hold})
    return {"id": iid, "legal_hold": payload.legal_hold}


@router.delete("/investigations/{iid}", status_code=202)
def delete_investigation(iid: str, user=Depends(get_current_user)):
    with connect() as db:
        row = _load(db, iid, user)
        if row["legal_hold"]:
            raise HTTPException(status_code=409, detail="Investigation is under legal hold")
        if not row["retention_until"] or not retention_expired(row["retention_until"]):
            raise HTTPException(status_code=409, detail="Investigation is still within its retention period")
        linked_deadline, linked_hold, linked_status = _linked_case_policy(db, row, user)
        if linked_hold:
            raise HTTPException(status_code=409, detail="Linked case is under legal hold")
        if linked_status and linked_status != "closed":
            raise HTTPException(status_code=409, detail="Linked case must be closed before deletion can be requested")
        if linked_deadline and not retention_expired(linked_deadline):
            raise HTTPException(status_code=409, detail="Linked case is still within its retention period")
        if row["deletion_requested_at"]:
            raise HTTPException(status_code=409, detail="A deletion request is already pending")
        requested_at = now()
        db.execute("UPDATE investigations SET deletion_requested_at=?, deletion_requested_by=?, updated_at=? WHERE id=?",
                   (requested_at, user["id"], requested_at, iid))
        audit.record(db, "investigation.deletion_requested", actor=user, target_type="investigation", target_id=iid,
                     details={"physical_deletion": False, "retention_until": row["retention_until"]})
    return {"status": "deletion_requested", "physical_deletion": False, "investigation": get_investigation(iid, user)}
