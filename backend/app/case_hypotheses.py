"""Scenario builder: a hypothesis board inside a case (roadmap S13.3).

Each hypothesis is a statement the investigator is testing. Linked to it, and kept in separate lists so they are never
mixed: facts that support it, facts that contradict it (each a reference to a case note or evidence item of the same
case), plausible alternative explanations and open questions. Status (open, supported, refuted, inconclusive) is an
investigator judgement with a required reason. Every change is a new version: the history is append-only, so the
reasoning can be reviewed later. Nothing here is generated automatically.
"""
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])
STATUSES = ("open", "supported", "refuted", "inconclusive")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_hypothesis_versions (
        id TEXT PRIMARY KEY, hypothesis_id TEXT NOT NULL, case_id TEXT NOT NULL, version INTEGER NOT NULL,
        statement TEXT NOT NULL, status TEXT NOT NULL, status_reason TEXT NOT NULL DEFAULT '', supporting TEXT NOT NULL,
        contradicting TEXT NOT NULL, alternatives TEXT NOT NULL, open_questions TEXT NOT NULL, author TEXT NOT NULL,
        created_at TEXT NOT NULL, UNIQUE(hypothesis_id, version))""")
    for op in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS case_hypothesis_versions_no_{op.lower()} BEFORE {op} ON case_hypothesis_versions
            BEGIN SELECT RAISE(ABORT, 'hypothesis history is append-only'); END""")


class FactRef(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str = Field(pattern="^(note|evidence)$")
    id: str = Field(min_length=1, max_length=80)


class HypothesisIn(BaseModel):
    model_config = {"extra": "forbid"}
    statement: str = Field(min_length=5, max_length=1000)
    status: str = Field(default="open", pattern="^(open|supported|refuted|inconclusive)$")
    status_reason: str = Field(default="", max_length=2000)
    supporting: list[FactRef] = Field(default_factory=list, max_length=50)
    contradicting: list[FactRef] = Field(default_factory=list, max_length=50)
    alternatives: list[str] = Field(default_factory=list, max_length=20)
    open_questions: list[str] = Field(default_factory=list, max_length=20)


def _check_refs(db, case_id: str, refs: list[FactRef]) -> list[dict]:
    out = []
    for r in refs:
        table = "case_notes" if r.kind == "note" else "case_evidence"
        if not db.execute(f"SELECT 1 FROM sqlite_master WHERE name='{table}'").fetchone() or \
                not db.execute(f"SELECT 1 FROM {table} WHERE id=? AND case_id=?", (r.id, case_id)).fetchone():
            raise HTTPException(status_code=422, detail=f"{r.kind} {r.id} is not part of this case")
        out.append({"kind": r.kind, "id": r.id})
    return out


def _validate(db, case_id, p: HypothesisIn) -> dict:
    if p.status != "open" and len(p.status_reason.strip()) < 5:
        raise HTTPException(status_code=422, detail="Give a reason when marking a hypothesis supported, refuted or inconclusive")
    if p.status == "supported" and not p.supporting:
        raise HTTPException(status_code=422, detail="A supported hypothesis needs at least one supporting fact from the case")
    sup, con = _check_refs(db, case_id, p.supporting), _check_refs(db, case_id, p.contradicting)
    if {(x["kind"], x["id"]) for x in sup} & {(x["kind"], x["id"]) for x in con}:
        raise HTTPException(status_code=422, detail="The same fact cannot both support and contradict a hypothesis")
    return {"supporting": sup, "contradicting": con,
            "alternatives": [a.strip()[:500] for a in p.alternatives if a.strip()],
            "open_questions": [q.strip()[:500] for q in p.open_questions if q.strip()]}


def _insert(db, hid, case_id, version, p: HypothesisIn, parts, user):
    db.execute("INSERT INTO case_hypothesis_versions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (str(uuid.uuid4()), hid, case_id, version, p.statement.strip(), p.status, p.status_reason.strip(),
                json.dumps(parts["supporting"]), json.dumps(parts["contradicting"]), json.dumps(parts["alternatives"]),
                json.dumps(parts["open_questions"]), user["email"], datetime.now(timezone.utc).isoformat()))


def _row(r) -> dict:
    d = dict(r)
    for k in ("supporting", "contradicting", "alternatives", "open_questions"):
        d[k] = json.loads(d[k])
    return d


def _latest(db, case_id):
    return [_row(r) for r in db.execute("""SELECT v.* FROM case_hypothesis_versions v JOIN (SELECT hypothesis_id, MAX(version) m
        FROM case_hypothesis_versions WHERE case_id=? GROUP BY hypothesis_id) x ON x.hypothesis_id=v.hypothesis_id AND x.m=v.version
        ORDER BY v.created_at""", (case_id,))]


@router.get("/{case_id}/hypotheses")
def list_hypotheses(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        return {"items": _latest(db, case_id),
                "note": "Hypotheses are investigator reasoning, kept apart from facts. Only linked case facts count as support."}


@router.post("/{case_id}/hypotheses", status_code=201)
def add_hypothesis(case_id: str, payload: HypothesisIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        parts = _validate(db, case_id, payload)
        hid = str(uuid.uuid4())
        _insert(db, hid, case_id, 1, payload, parts, user)
        record_event(db, case_id, "hypothesis_added", user["email"], {"hypothesis_id": hid, "status": payload.status}, user)
        return _row(db.execute("SELECT * FROM case_hypothesis_versions WHERE hypothesis_id=?", (hid,)).fetchone())


@router.put("/{case_id}/hypotheses/{hypothesis_id}")
def update_hypothesis(case_id: str, hypothesis_id: str, payload: HypothesisIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        cur = db.execute("SELECT MAX(version), status FROM case_hypothesis_versions WHERE hypothesis_id=? AND case_id=?",
                         (hypothesis_id, case_id)).fetchone()
        if not cur or cur[0] is None:
            raise HTTPException(status_code=404, detail="Hypothesis not found")
        parts = _validate(db, case_id, payload)
        _insert(db, hypothesis_id, case_id, cur[0] + 1, payload, parts, user)
        record_event(db, case_id, "hypothesis_updated", user["email"],
                     {"hypothesis_id": hypothesis_id, "version": cur[0] + 1, "status": payload.status}, user)
        return _row(db.execute("SELECT * FROM case_hypothesis_versions WHERE hypothesis_id=? AND version=?",
                               (hypothesis_id, cur[0] + 1)).fetchone())


@router.get("/{case_id}/hypotheses/{hypothesis_id}/history")
def hypothesis_history(case_id: str, hypothesis_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        rows = db.execute("SELECT * FROM case_hypothesis_versions WHERE hypothesis_id=? AND case_id=? ORDER BY version",
                          (hypothesis_id, case_id)).fetchall()
    if not rows:
        raise HTTPException(status_code=404, detail="Hypothesis not found")
    return {"items": [_row(r) for r in rows]}
