"""Entity resolution workbench (roadmap S10.7).

Within a case, an analyst records a possible link between two identifiers (wallet, domain, company, e-mail,
username, phone, website), the basis for it (a source URL or a case evidence item) and their confidence. A link starts
as 'possible' and only a person can mark it 'supported' or 'rejected', with a reason. AMLPro never creates links or
identity assertions by itself, and a 'supported' link still means "supported by the cited basis", not proven
identity. Every change is a new append-only version. Visible to everyone who can open the case.
"""
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
TYPES = "wallet|domain|company|email|username|phone|website"


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_entity_link_versions (
        id TEXT PRIMARY KEY, link_id TEXT NOT NULL, case_id TEXT NOT NULL, version INTEGER NOT NULL,
        a_type TEXT NOT NULL, a_value TEXT NOT NULL, b_type TEXT NOT NULL, b_value TEXT NOT NULL, basis TEXT NOT NULL,
        confidence TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', author TEXT NOT NULL, created_at TEXT NOT NULL,
        UNIQUE(link_id, version))""")
    for op in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS case_entity_link_versions_no_{op.lower()} BEFORE {op} ON case_entity_link_versions
            BEGIN SELECT RAISE(ABORT, 'entity link history is append-only'); END""")


class Ident(BaseModel):
    model_config = {"extra": "forbid"}
    type: str = Field(pattern=f"^({TYPES})$")
    value: str = Field(min_length=2, max_length=300)


class LinkIn(BaseModel):
    model_config = {"extra": "forbid"}
    a: Ident
    b: Ident
    basis: str = Field(min_length=5, max_length=1000, description="Source URL or case evidence reference")
    confidence: str = Field(pattern="^(low|medium|high)$")


class ReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    status: str = Field(pattern="^(supported|rejected|possible)$")
    reason: str = Field(min_length=5, max_length=1000)
    confidence: str | None = Field(default=None, pattern="^(low|medium|high)$")


def _latest(db, case_id):
    return [dict(r) for r in db.execute("""SELECT v.* FROM case_entity_link_versions v WHERE case_id=? AND version=(SELECT MAX(version)
        FROM case_entity_link_versions x WHERE x.link_id=v.link_id) ORDER BY created_at""", (case_id,))]


@router.get("/{case_id}/entity-links")
def list_links(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        return {"items": _latest(db, case_id),
                "note": "Possible links recorded by analysts with their basis. 'Supported' means supported by the cited basis, not proven identity."}


@router.post("/{case_id}/entity-links", status_code=201)
def add_link(case_id: str, payload: LinkIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    if (payload.a.type, payload.a.value.strip().lower()) == (payload.b.type, payload.b.value.strip().lower()):
        raise HTTPException(status_code=422, detail="A link needs two different identifiers")
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        lid = str(uuid.uuid4())
        db.execute("INSERT INTO case_entity_link_versions VALUES (?,?,?,1,?,?,?,?,?,?, 'possible', '', ?, ?)",
                   (str(uuid.uuid4()), lid, case_id, payload.a.type, payload.a.value.strip(), payload.b.type, payload.b.value.strip(),
                    payload.basis.strip(), payload.confidence, user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "entity_link_added", user["email"], {"link_id": lid, "types": [payload.a.type, payload.b.type]}, user)
        return _latest(db, case_id)[-1]


@router.post("/{case_id}/entity-links/{link_id}/review")
def review_link(case_id: str, link_id: str, payload: ReviewIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        cur = db.execute("SELECT * FROM case_entity_link_versions WHERE link_id=? AND case_id=? ORDER BY version DESC LIMIT 1",
                         (link_id, case_id)).fetchone()
        if cur is None:
            raise HTTPException(status_code=404, detail="Entity link not found")
        v = cur["version"] + 1
        db.execute("INSERT INTO case_entity_link_versions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (str(uuid.uuid4()), link_id, case_id, v, cur["a_type"], cur["a_value"], cur["b_type"], cur["b_value"], cur["basis"],
                    payload.confidence or cur["confidence"], payload.status, payload.reason.strip(), user["email"],
                    datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "entity_link_reviewed", user["email"], {"link_id": link_id, "status": payload.status, "version": v}, user)
        history = [dict(r) for r in db.execute("SELECT * FROM case_entity_link_versions WHERE link_id=? ORDER BY version", (link_id,))]
    return {"current": history[-1], "history": history}
