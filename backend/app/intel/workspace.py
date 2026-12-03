"""Personal investigation workspace: saved investigations, bookmarks and
watchlists with re-screening. Public searches never create cases."""
import hashlib
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel import sanctions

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
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")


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


@router.get("/investigations")
def list_investigations(q: str | None = Query(default=None, max_length=100), user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        sql = "SELECT id,title,network,address,case_id,snapshot_sha256,created_at,updated_at FROM investigations WHERE owner_user_id=?"
        params = [user["id"]]
        if q:
            sql += " AND (title LIKE ? OR address LIKE ? OR notes LIKE ?)"
            params += [f"%{q}%"] * 3
        rows = db.execute(sql + " ORDER BY updated_at DESC LIMIT 200", params).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/investigations", status_code=201)
def save_investigation(payload: InvestigationIn, user=Depends(get_current_user)):
    iid = "INV-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:8].upper()
    ts = now()
    with connect() as db:
        ensure_schema(db)
        db.execute("""INSERT INTO investigations (id,tenant_id,owner_user_id,title,network,address,notes,snapshot_json,graph_json,
                      snapshot_sha256,case_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (iid, user.get("tenant_id", "default"), user["id"], payload.title, payload.network, payload.address, payload.notes,
                    json.dumps(payload.snapshot, default=str), json.dumps(payload.graph, default=str), _snapshot_hash(payload.snapshot),
                    payload.case_id, ts, ts))
        audit.record(db, "investigation.saved", actor=user, target_type="investigation", target_id=iid,
                     details={"network": payload.network, "address": payload.address})
    return get_investigation(iid, user)


def _load(db, iid, user):
    ensure_schema(db)
    row = db.execute("SELECT * FROM investigations WHERE id=? AND owner_user_id=?", (iid, user["id"])).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return row


@router.get("/investigations/{iid}")
def get_investigation(iid: str, user=Depends(get_current_user)):
    with connect() as db:
        row = _load(db, iid, user)
    item = dict(row)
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


@router.delete("/investigations/{iid}")
def delete_investigation(iid: str, user=Depends(get_current_user)):
    with connect() as db:
        _load(db, iid, user)
        db.execute("DELETE FROM investigations WHERE id=?", (iid,))
        audit.record(db, "investigation.deleted", actor=user, target_type="investigation", target_id=iid)
    return {"status": "deleted"}
