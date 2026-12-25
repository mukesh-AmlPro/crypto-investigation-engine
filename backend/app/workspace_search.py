"""Advanced search and saved queries across the user's own work (roadmap S13.4).

One search over what the signed-in user may already open: cases (title, description, subject address, network,
status, priority, dates), their case notes, saved investigations, plus address labels for an exact address. Filters:
text, network, case status, created-from/to dates and result types. Case visibility uses the same rule as the case
list (owner, assignee, reviewer, shared member, or Super Admin within the tenant). Queries can be saved per user and
re-run; a saved query stores only the filters, never results. No provider is called.
"""
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/search", tags=["Search"])
TYPES = ("cases", "notes", "investigations", "labels")
LIMIT = 50


class Query(BaseModel):
    model_config = {"extra": "forbid"}
    text: str = Field(default="", max_length=200)
    network: str = Field(default="", max_length=40)
    case_status: str = Field(default="", pattern="^(|open|in_progress|pending_review|closed)$")
    date_from: str = Field(default="", max_length=10)
    date_to: str = Field(default="", max_length=10)
    types: list[str] = Field(default_factory=lambda: list(TYPES), max_length=4)


def _case_scope(user) -> tuple[str, list]:
    tenant = user.get("tenant_id", "default")
    if user["role"] == SUPER_ADMIN:
        return "c.tenant_id=?", [tenant]
    return ("c.tenant_id=? AND (c.owner_user_id=? OR c.assigned_user_id=? OR c.reviewer_user_id=? OR c.id IN "
            "(SELECT case_id FROM case_members WHERE user_id=?))"), [tenant] + [user["id"]] * 4


def run(db, q: Query, user) -> dict:
    from app.case_members import ensure_schema as ensure_members
    ensure_members(db)
    bad = set(q.types) - set(TYPES)
    if bad:
        raise HTTPException(status_code=422, detail=f"Unknown result types: {', '.join(sorted(bad))}")
    like = f"%{q.text.strip().lower()}%"
    scope, params = _case_scope(user)
    extra, extra_p = "", []
    if q.network:
        extra += " AND c.network=?"; extra_p.append(q.network)
    if q.case_status:
        extra += " AND c.status=?"; extra_p.append(q.case_status)
    if q.date_from:
        extra += " AND c.created_at>=?"; extra_p.append(q.date_from)
    if q.date_to:
        extra += " AND c.created_at<?"; extra_p.append(q.date_to + "T99")
    out: dict = {}
    if "cases" in q.types:
        out["cases"] = [dict(r) for r in db.execute(
            f"""SELECT c.id, c.title, c.status, c.priority, c.network, c.subject_address, c.created_at, c.updated_at FROM cases c
                WHERE {scope}{extra} AND (lower(c.title) LIKE ? OR lower(c.description) LIKE ? OR lower(c.subject_address) LIKE ?)
                ORDER BY c.updated_at DESC LIMIT ?""", (*params, *extra_p, like, like, like, LIMIT))]
    if "notes" in q.types and q.text.strip():
        out["notes"] = [dict(r) for r in db.execute(
            f"""SELECT n.id, n.case_id, c.title AS case_title, substr(n.body,1,240) AS excerpt, n.author, n.created_at
                FROM case_notes n JOIN cases c ON c.id=n.case_id WHERE {scope}{extra} AND lower(n.body) LIKE ?
                ORDER BY n.created_at DESC LIMIT ?""", (*params, *extra_p, like, LIMIT))]
    if "investigations" in q.types and db.execute("SELECT 1 FROM sqlite_master WHERE name='investigations'").fetchone():
        inv_p = [user.get("tenant_id", "default"), user["id"], like, like]
        net = ""
        if q.network:
            net = " AND network=?"; inv_p.append(q.network)
        out["investigations"] = [dict(r) for r in db.execute(
            f"""SELECT id, title, network, address, case_id, updated_at FROM investigations WHERE tenant_id=? AND owner_user_id=?
                AND (lower(title) LIKE ? OR lower(coalesce(address,'')) LIKE ?){net} ORDER BY updated_at DESC LIMIT ?""", (*inv_p, LIMIT))]
    if "labels" in q.types and len(q.text.strip()) >= 20 and db.execute("SELECT 1 FROM sqlite_master WHERE name='address_labels'").fetchone():
        from app.intel.burn_addresses import is_burn
        from app.intel.labels import norm
        text = q.text.strip()
        rows = db.execute("""SELECT network, address, label, category, classification, source FROM address_labels
                             WHERE active=1 AND review_status='approved' AND (tenant_id IS NULL OR tenant_id=?) AND address IN (?,?)
                             LIMIT ?""", (user.get("tenant_id", "default"), text, text.lower(), LIMIT)).fetchall()
        out["labels"] = [dict(r) for r in rows if (not q.network or r["network"] == q.network) and not is_burn(r["network"], r["address"])]
    return {"query": q.model_dump(), "results": out, "counts": {k: len(v) for k, v in out.items()},
            "note": f"At most {LIMIT} results per type. Only work you can already open is searched. Labels are matched by exact address."}


@router.post("")
def search(q: Query, user=Depends(get_current_user)):
    with connect() as db:
        return run(db, q, user)


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS saved_queries (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
        name TEXT NOT NULL, query_json TEXT NOT NULL, created_at TEXT NOT NULL)""")


class SavedIn(BaseModel):
    model_config = {"extra": "forbid"}
    name: str = Field(min_length=1, max_length=120)
    query: Query


@router.get("/saved")
def list_saved(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT id, name, query_json, created_at FROM saved_queries WHERE tenant_id=? AND owner_user_id=? ORDER BY name",
                          (user.get("tenant_id", "default"), user["id"])).fetchall()
    return {"items": [{**dict(r), "query": json.loads(r["query_json"])} for r in rows]}


@router.post("/saved", status_code=201)
def save(payload: SavedIn, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        if db.execute("SELECT COUNT(*) FROM saved_queries WHERE owner_user_id=?", (user["id"],)).fetchone()[0] >= 100:
            raise HTTPException(status_code=409, detail="At most 100 saved queries")
        sid = str(uuid.uuid4())
        db.execute("INSERT INTO saved_queries VALUES (?,?,?,?,?,?)", (sid, user.get("tenant_id", "default"), user["id"], payload.name.strip(),
                                                                     payload.query.model_dump_json(), datetime.now(timezone.utc).isoformat()))
    return {"id": sid}


@router.post("/saved/{query_id}/run")
def run_saved(query_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT query_json FROM saved_queries WHERE id=? AND owner_user_id=? AND tenant_id=?",
                         (query_id, user["id"], user.get("tenant_id", "default"))).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Saved query not found")
        return run(db, Query(**json.loads(row[0])), user)


@router.delete("/saved/{query_id}")
def delete_saved(query_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        if db.execute("DELETE FROM saved_queries WHERE id=? AND owner_user_id=?", (query_id, user["id"])).rowcount == 0:
            raise HTTPException(status_code=404, detail="Saved query not found")
    return {"deleted": query_id}


# ------------------------------------------------------------------ S9.5 plain-language query -> structured filters
import re  # noqa: E402

STATUS_WORDS = {"open": "open", "closed": "closed", "in progress": "in_progress", "pending review": "pending_review"}
TYPE_WORDS = {"note": "notes", "notes": "notes", "case": "cases", "cases": "cases", "investigation": "investigations",
              "investigations": "investigations", "label": "labels", "labels": "labels"}


def parse_text(text: str) -> dict:
    """Rule-based (no AI): turns words into the same filters the search form uses and says which words were used.
    Anything not understood stays as search text; nothing is guessed or invented."""
    from app.chains.registry import ORDER
    rest, used = " " + text.strip() + " ", []
    q: dict = {"types": []}
    low = rest.lower()
    for word, status in STATUS_WORDS.items():
        if re.search(rf"\b{word}\b", low):
            q["case_status"] = status; used.append(f"status {status} from '{word}'")
            rest = re.sub(rf"\b{word}\b", " ", rest, flags=re.I); low = rest.lower()
            break
    for net in sorted(ORDER, key=len, reverse=True):
        if re.search(rf"\b{re.escape(net)}\b", low):
            q["network"] = net; used.append(f"network {net}")
            rest = re.sub(rf"\b(on |in )?{re.escape(net)}\b", " ", rest, flags=re.I); low = rest.lower()
            break
    for word, key in (("after", "date_from"), ("since", "date_from"), ("from", "date_from"), ("before", "date_to"), ("until", "date_to")):
        m = re.search(rf"\b{word}\s+(\d{{4}}-\d{{2}}-\d{{2}})\b", rest, flags=re.I)
        if m and key not in q:
            q[key] = m.group(1); used.append(f"{key.replace('_', ' ')} {m.group(1)}")
            rest = rest.replace(m.group(0), " ")
    for word, t in TYPE_WORDS.items():
        if re.search(rf"\b{word}\b", rest, flags=re.I):
            if t not in q["types"]:
                q["types"].append(t)
            rest = re.sub(rf"\b{word}\b", " ", rest, flags=re.I)
    if q["types"]:
        used.append("result types " + ", ".join(q["types"]))
    else:
        q.pop("types")
    filler = r"\b(show|find|me|all|my|with|about|mentioning|that|the|a|an|of|for|where|which|containing)\b"
    q["text"] = re.sub(r"\s+", " ", re.sub(filler, " ", rest, flags=re.I)).strip(" ,.")
    if q["text"]:
        used.append(f"search text '{q['text']}'")
    return {"query": q, "understood": used,
            "note": "Rule-based reading of your words (no AI). Check the filters before trusting the results; dates must be YYYY-MM-DD."}


class AskIn(BaseModel):
    model_config = {"extra": "forbid"}
    text: str = Field(min_length=2, max_length=300)


@router.post("/ask")
def ask(payload: AskIn, user=Depends(get_current_user)):
    parsed = parse_text(payload.text)
    with connect() as db:
        result = run(db, Query(**parsed["query"]), user)
    return {**parsed, **result}
