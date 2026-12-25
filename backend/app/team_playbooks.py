"""Checklists that investigators write, someone else approves, and cases reuse (roadmap S9.14.05).

A version is written once and never changed; a correction is a new version. The author names a reviewer, or leaves the review to the Super
Admin. A named reviewer's approval lets the author and that reviewer use the version. The Super Admin's approval lets the whole organisation
use it, and it replaces an earlier answer of the named reviewer. Nobody else sees a draft or that it exists, because accounts of one
workspace can belong to people who do not work together. A case keeps the exact version it was given. Each tick is a new row with the
person and time, so taking a tick back leaves both on record. A finished checklist shows that steps were marked, not that a finding is right.
"""
import json
import sqlite3
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from app import audit
from app.auth import get_current_user
from app.case_management import ensure_case, record_event, resolve_assignee, utc_now
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/team-playbooks", tags=["Investigation playbooks"])
case_router = APIRouter(prefix="/api/v1/cases", tags=["Investigation playbooks"])
MAX_STEPS, MAX_VERSIONS, MAX_PER_CASE, MAX_LISTED = 40, 50, 20, 500
NOTE = "Versions are never changed after they are written. A finished checklist shows which steps were marked and by whom; it does not prove a finding."
TABLES = ("playbook_versions", "playbook_reviews", "case_playbooks", "case_playbook_ticks")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS playbook_versions (
        id TEXT PRIMARY KEY, playbook_id TEXT NOT NULL, tenant_id TEXT NOT NULL, version INTEGER NOT NULL, title TEXT NOT NULL, objective TEXT NOT NULL,
        steps_json TEXT NOT NULL, author_user_id TEXT NOT NULL, author_email TEXT NOT NULL, reviewer_user_id TEXT, reviewer_email TEXT,
        created_at TEXT NOT NULL, UNIQUE(playbook_id, version))""")
    db.execute("""CREATE TABLE IF NOT EXISTS playbook_reviews (
        id TEXT PRIMARY KEY, version_id TEXT NOT NULL REFERENCES playbook_versions(id), by_super_admin INTEGER NOT NULL,
        outcome TEXT NOT NULL CHECK(outcome IN ('approved','returned')), note TEXT NOT NULL, reviewer_user_id TEXT NOT NULL, reviewer_email TEXT NOT NULL,
        reviewed_at TEXT NOT NULL, UNIQUE(version_id, by_super_admin))""")
    db.execute("""CREATE TABLE IF NOT EXISTS case_playbooks (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, version_id TEXT NOT NULL REFERENCES playbook_versions(id), applied_by TEXT NOT NULL,
        applied_at TEXT NOT NULL, UNIQUE(case_id, version_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS case_playbook_ticks (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, case_playbook_id TEXT NOT NULL REFERENCES case_playbooks(id), step INTEGER NOT NULL,
        done INTEGER NOT NULL, note TEXT NOT NULL, by_email TEXT NOT NULL, at TEXT NOT NULL)""")
    for table in TABLES:
        for op in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table}
                BEGIN SELECT RAISE(ABORT, 'playbook history is append-only'); END""")


def _clean(value: str) -> str:
    return " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())


class VersionIn(BaseModel):
    model_config = {"extra": "forbid"}
    title: str = Field(min_length=3, max_length=160)
    objective: str = Field(default="", max_length=1000)
    steps: list[str] = Field(min_length=1, max_length=MAX_STEPS)
    reviewer_email: str = Field(default="", max_length=254)

    @field_validator("title", "objective")
    @classmethod
    def one_line(cls, value: str) -> str:
        return _clean(value)

    @field_validator("title")
    @classmethod
    def real_title(cls, value: str) -> str:
        if len(value) < 3:
            raise ValueError("The title needs at least 3 characters")
        return value

    @field_validator("steps")
    @classmethod
    def real_steps(cls, values: list[str]) -> list[str]:
        steps = [_clean(v) for v in values]
        if any(not 3 <= len(s) <= 500 for s in steps):
            raise ValueError("Each step needs 3 to 500 characters")
        if len({s.casefold() for s in steps}) != len(steps):
            raise ValueError("The same step is listed twice")
        from app.playbook_runner import CHECKS, bad_mark
        if any(bad_mark(s) for s in steps):
            raise ValueError("An automatic step ends with one of: " + ", ".join(f"[auto:{name}]" for name in CHECKS))
        return steps


class ReviewIn(BaseModel):
    model_config = {"extra": "forbid"}
    outcome: str = Field(pattern="^(approved|returned)$")
    note: str = Field(default="", max_length=1000)


class ApplyIn(BaseModel):
    model_config = {"extra": "forbid"}
    version_id: str = Field(min_length=8, max_length=80)


class TickIn(BaseModel):
    model_config = {"extra": "forbid"}
    done: bool
    note: str = Field(default="", max_length=1000)


def _view(db, row, user: dict) -> dict | None:
    """The version as this person may see it, or None when they may not know of it."""
    if row["tenant_id"] != user.get("tenant_id", "default"):
        return None
    reviews = {bool(r["by_super_admin"]): r for r in db.execute("SELECT * FROM playbook_reviews WHERE version_id=?", (row["id"],))}
    review, admin = reviews.get(True) or reviews.get(False), user["role"] == SUPER_ADMIN
    mine, named = row["author_user_id"] == user["id"], row["reviewer_user_id"] == user["id"]
    for_all = True in reviews and reviews[True]["outcome"] == "approved"
    if not (admin or mine or named or for_all):
        return None
    status = review["outcome"] if review else "pending"
    return {**{k: row[k] for k in ("id", "playbook_id", "version", "title", "objective", "author_email", "reviewer_email", "created_at")},
            "steps": json.loads(row["steps_json"]), "status": status, "usable_by": None if status != "approved" else "organisation" if for_all else "author and reviewer",
            "review": None if review is None else {"outcome": review["outcome"], "note": review["note"], "by": review["reviewer_email"], "at": review["reviewed_at"],
                                                   "by_super_admin": bool(review["by_super_admin"]), "by_author": review["reviewer_user_id"] == row["author_user_id"]},
            "can_review": True not in reviews if admin else named and not mine and not reviews, "can_add_version": admin or mine}


def _version(db, version_id: str, user: dict) -> tuple:
    row = db.execute("SELECT * FROM playbook_versions WHERE id=?", (version_id,)).fetchone()
    view = _view(db, row, user) if row else None
    if view is None:
        raise HTTPException(status_code=404, detail="Checklist not found")
    return row, view


def _add(db, playbook_id: str, version: int, payload: VersionIn, user: dict) -> dict:
    tenant, reviewer = user.get("tenant_id", "default"), None
    if payload.reviewer_email.strip():
        reviewer = resolve_assignee(db, payload.reviewer_email, tenant, role_name="Reviewer")
        if reviewer["id"] == user["id"]:
            raise HTTPException(status_code=422, detail="Name a reviewer other than yourself, or leave it empty for the Super Admin")
    vid = str(uuid.uuid4())
    db.execute("INSERT INTO playbook_versions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               (vid, playbook_id, tenant, version, payload.title, payload.objective, json.dumps(payload.steps), user["id"], user["email"],
                reviewer["id"] if reviewer else None, reviewer["email"] if reviewer else None, utc_now()))
    audit.record(db, "playbook.version_added", actor=user, target_type="playbook", target_id=playbook_id,
                 details={"version": version, "version_id": vid, "steps": len(payload.steps), "reviewer_user_id": reviewer["id"] if reviewer else None})
    return _version(db, vid, user)[1]


@router.get("")
def list_playbooks(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("""SELECT * FROM playbook_versions v WHERE tenant_id=? AND (? OR author_user_id=? OR reviewer_user_id=? OR EXISTS
                             (SELECT 1 FROM playbook_reviews r WHERE r.version_id=v.id AND by_super_admin=1 AND outcome='approved'))
                             ORDER BY created_at DESC, version DESC LIMIT ?""",
                          (user.get("tenant_id", "default"), user["role"] == SUPER_ADMIN, user["id"], user["id"], MAX_LISTED + 1)).fetchall()
        items = [v for r in rows[:MAX_LISTED] if (v := _view(db, r, user))]
    return {"items": items, "partial": len(rows) > MAX_LISTED, "note": NOTE}


@router.post("", status_code=201)
def add_playbook(payload: VersionIn, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        return _add(db, str(uuid.uuid4()), 1, payload, user)


@router.post("/{playbook_id}/versions", status_code=201)
def add_version(playbook_id: str, payload: VersionIn, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        views = [(r, v) for r in db.execute("SELECT * FROM playbook_versions WHERE playbook_id=? ORDER BY version", (playbook_id,)) if (v := _view(db, r, user))]
        if not views:
            raise HTTPException(status_code=404, detail="Checklist not found")
        first = db.execute("SELECT author_user_id FROM playbook_versions WHERE playbook_id=? AND version=1", (playbook_id,)).fetchone()
        if user["role"] != SUPER_ADMIN and first["author_user_id"] != user["id"]:
            raise HTTPException(status_code=403, detail="Only the person who started this checklist or the Super Admin can add a version")
        last = db.execute("SELECT MAX(version) FROM playbook_versions WHERE playbook_id=?", (playbook_id,)).fetchone()[0]
        if last >= MAX_VERSIONS:
            raise HTTPException(status_code=409, detail=f"A checklist keeps at most {MAX_VERSIONS} versions; start a new one")
        return _add(db, playbook_id, last + 1, payload, user)


@router.post("/versions/{version_id}/review", status_code=201)
def review_version(version_id: str, payload: ReviewIn, user=Depends(get_current_user)):
    note, admin = payload.note.strip(), user["role"] == SUPER_ADMIN
    if payload.outcome == "returned" and len(note) < 5:
        raise HTTPException(status_code=422, detail="Say what has to change (at least 5 characters)")
    with connect() as db:
        ensure_schema(db)
        row, _ = _version(db, version_id, user)
        if not admin and (row["reviewer_user_id"] != user["id"] or row["author_user_id"] == user["id"]):
            raise HTTPException(status_code=403, detail="Only the named reviewer or the Super Admin can review this version")
        if not admin and db.execute("SELECT 1 FROM playbook_reviews WHERE version_id=?", (version_id,)).fetchone():
            raise HTTPException(status_code=409, detail="This version is already reviewed; a change needs a new version")
        try:
            db.execute("INSERT INTO playbook_reviews VALUES (?,?,?,?,?,?,?,?)", (str(uuid.uuid4()), version_id, int(admin), payload.outcome, note, user["id"], user["email"], utc_now()))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="This version is already reviewed; a change needs a new version")
        audit.record(db, "playbook.reviewed", actor=user, target_type="playbook", target_id=row["playbook_id"],
                     details={"version": row["version"], "version_id": version_id, "outcome": payload.outcome, "by_author": row["author_user_id"] == user["id"]})
        return _version(db, version_id, user)[1]


def _case_items(db, case_id: str) -> list[dict]:
    items = []
    for r in db.execute("""SELECT p.id, p.applied_by, p.applied_at, v.id AS version_id, v.playbook_id, v.version, v.title, v.objective, v.steps_json, v.author_email
                           FROM case_playbooks p JOIN playbook_versions v ON v.id=p.version_id WHERE p.case_id=? ORDER BY p.applied_at, p.rowid""", (case_id,)):
        history = [dict(t) for t in db.execute("SELECT step, done, note, by_email, at FROM case_playbook_ticks WHERE case_playbook_id=? ORDER BY seq", (r["id"],))]
        latest = {t["step"]: t for t in history}
        steps = [{"step": i, "text": text, "done": bool(latest.get(i, {}).get("done")), "by": latest.get(i, {}).get("by_email"), "at": latest.get(i, {}).get("at"),
                  "note": latest.get(i, {}).get("note", ""), "changes": sum(t["step"] == i for t in history)} for i, text in enumerate(json.loads(r["steps_json"]), 1)]
        items.append({**{k: r[k] for k in r.keys() if k != "steps_json"}, "steps": steps, "done": sum(s["done"] for s in steps), "total": len(steps)})
    return items


def _open(db, case_id: str, user: dict):
    if ensure_case(db, case_id, user)["status"] == "closed":
        raise HTTPException(status_code=409, detail="Closed cases must be reopened before editing")


@case_router.get("/{case_id}/playbooks")
def case_playbooks(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        return {"items": _case_items(db, case_id), "note": NOTE}


@case_router.post("/{case_id}/playbooks", status_code=201)
def apply_playbook(case_id: str, payload: ApplyIn, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        _open(db, case_id, user)
        row, view = _version(db, payload.version_id, user)
        if view["status"] != "approved":
            raise HTTPException(status_code=409, detail="Only an approved version can be used on a case")
        if db.execute("SELECT COUNT(*) FROM case_playbooks WHERE case_id=?", (case_id,)).fetchone()[0] >= MAX_PER_CASE:
            raise HTTPException(status_code=409, detail=f"A case holds at most {MAX_PER_CASE} checklists")
        run = str(uuid.uuid4())
        try:
            db.execute("INSERT INTO case_playbooks VALUES (?,?,?,?,?)", (run, case_id, row["id"], user["email"], utc_now()))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="This version is already on the case")
        record_event(db, case_id, "playbook_applied", user["email"], {"case_playbook_id": run, "playbook_id": row["playbook_id"], "version": row["version"]}, user)
        return {"items": _case_items(db, case_id), "note": NOTE}


@case_router.post("/{case_id}/playbooks/{run_id}/steps/{step}", status_code=201)
def tick_step(case_id: str, run_id: str, step: int, payload: TickIn, user=Depends(get_current_user)):
    note = payload.note.strip()
    with connect() as db:
        ensure_schema(db)
        db.commit()
        _open(db, case_id, user)
        db.execute("BEGIN IMMEDIATE")
        item = next((i for i in _case_items(db, case_id) if i["id"] == run_id), None)
        if item is None or not 1 <= step <= item["total"]:
            raise HTTPException(status_code=404, detail="Checklist step not found on this case")
        if item["steps"][step - 1]["done"] == payload.done:
            raise HTTPException(status_code=409, detail="This step is already " + ("marked as done" if payload.done else "open"))
        if not payload.done and len(note) < 3:
            raise HTTPException(status_code=422, detail="Say why the step is open again")
        db.execute("INSERT INTO case_playbook_ticks (case_playbook_id,step,done,note,by_email,at) VALUES (?,?,?,?,?,?)", (run_id, step, int(payload.done), note, user["email"], utc_now()))
        record_event(db, case_id, "playbook_step_changed", user["email"], {"case_playbook_id": run_id, "step": step, "done": payload.done}, user)
        return {"items": _case_items(db, case_id), "note": NOTE}
