"""Release before case content leaves the platform (roadmap S1.12.05).

An organisation can require it in its workspace policy (`external_release`, off by default). Then a case report, an offline bundle, an
evidence graph, manifest or evidence file, a saved investigation, a share link, an update for the client and a STIX sharing bundle leave only
after the case reviewer or the Super Admin released exactly that content, named by its SHA-256. A first attempt is refused and becomes a
request with a copy for the reviewer; after the release the same action works. Changed content has another hash and needs a new release. The
latest decision counts, so a release can be stopped again, and a Super Admin's decision is not overruled by a reviewer. A policy that cannot
be understood counts as "required". Screens inside the platform are not exports: a person who may read a case can still copy what they see.
Downloads that are not case content (wallet, screening and history reports, canvas pictures) are not covered; the page says so.
"""
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.intel.reports import canonical_hash
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/releases", tags=["Case links and reports"])
KINDS = {"case_report": "Case report", "case_bundle": "Offline case bundle", "evidence_graph": "Evidence graph", "evidence_manifest": "Evidence manifest", "evidence_file": "Evidence file",
         "investigation": "Saved investigation", "share": "Share link", "client_update": "Update for the client", "sharing_bundle": "STIX bundle for a sharing group"}
MAX_COPY = 3_000_000
NOTE = ("Covered: case reports, offline bundles, evidence graphs, manifests and files, saved investigations, share links, updates for clients and STIX bundles. Not covered: "
        "downloads that are not case content, such as wallet, screening and history reports and canvas pictures, and what a person copies from the screen.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS release_requests (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, kind TEXT NOT NULL, subject TEXT NOT NULL, case_id TEXT, title TEXT NOT NULL, content_sha256 TEXT NOT NULL,
        review_copy TEXT NOT NULL, requested_by_id TEXT NOT NULL, requested_by TEXT NOT NULL, requested_at TEXT NOT NULL, UNIQUE(tenant_id,kind,subject,content_sha256))""")
    db.execute("""CREATE TABLE IF NOT EXISTS release_decisions (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL REFERENCES release_requests(id), outcome TEXT NOT NULL CHECK(outcome IN ('released','refused')),
        note TEXT NOT NULL, by_super_admin INTEGER NOT NULL, decided_by_id TEXT NOT NULL, decided_by TEXT NOT NULL, decided_at TEXT NOT NULL)""")
    for table in ("release_requests", "release_decisions"):
        for op in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table}
                BEGIN SELECT RAISE(ABORT, 'release history is append-only'); END""")


def required(db, tenant: str) -> bool:
    from app.policy_templates import current
    try:
        return current(db, tenant).get("external_release", False) is not False
    except (ValueError, TypeError, AttributeError):
        return True  # a policy that cannot be read never opens the gate


def _latest(db, request_id: str):
    return db.execute("SELECT * FROM release_decisions WHERE request_id=? ORDER BY seq DESC LIMIT 1", (request_id,)).fetchone()


def _find(db, tenant: str, kind: str, subject: str, sha: str):
    return db.execute("SELECT * FROM release_requests WHERE tenant_id=? AND kind=? AND subject=? AND content_sha256=?", (tenant, kind, subject, sha)).fetchone()


def is_released(db, tenant: str, kind: str, subject: str, sha: str) -> bool:
    ensure_schema(db)
    row = _find(db, tenant, kind, subject, sha)
    last = _latest(db, row["id"]) if row else None
    return last is not None and last["outcome"] == "released"


def may_leave(db, tenant: str, kind: str, subject: str, sha: str) -> bool:
    """For content that was sent out earlier, such as an open share link."""
    return not required(db, tenant) or is_released(db, tenant, kind, subject, sha)


def case_of_investigation(db, investigation_id: str) -> str | None:
    row = db.execute("SELECT case_id FROM investigations WHERE id=?", (investigation_id,)).fetchone()
    if row and row["case_id"]:
        return row["case_id"]
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='case_links'").fetchone():
        return None
    ids = {r[0] for r in db.execute("SELECT case_id FROM case_links WHERE kind='investigation' AND reference=?", (investigation_id,))}
    return ids.pop() if len(ids) == 1 else None  # in several cases no single reviewer can answer for all, so the Super Admin does


def gate(db, user: dict, kind: str, subject: str, content, *, title: str, case_id: str | None = None, sha: str | None = None) -> None:
    """Return when the content may leave; otherwise undo the caller's open writes, keep a request and refuse.

    content: what the reviewer reads (JSON values). sha: the hash that names the content when the content itself carries one."""
    tenant = user.get("tenant_id", "default")
    if not required(db, tenant):
        return
    ensure_schema(db)
    sha = sha or canonical_hash(content)
    row = _find(db, tenant, kind, subject, sha)
    last = _latest(db, row["id"]) if row else None
    if last and last["outcome"] == "released":
        audit.record(db, "release.used", actor=user, target_type="release", target_id=row["id"], details={"kind": kind, "subject": subject, "case_id": case_id, "content_sha256": sha})
        return
    if db.in_transaction:
        db.rollback()  # nothing that was prepared for this export may stay behind
        ensure_schema(db)  # the rollback also undoes a table made in the same transaction
    if row is None:
        copy = json.dumps(content, sort_keys=True, default=str)
        if len(copy) > MAX_COPY:
            raise HTTPException(status_code=413, detail="This content is too large for a release review, so it cannot leave while your organisation requires a release")
        rid = "RLS-" + uuid.uuid4().hex[:10].upper()
        from app.case_management import utc_now
        db.execute("INSERT OR IGNORE INTO release_requests VALUES (?,?,?,?,?,?,?,?,?,?,?)", (rid, tenant, kind, subject, case_id, str(title)[:200], sha, copy, user["id"], user["email"], utc_now()))
        row = _find(db, tenant, kind, subject, sha)
        if row["id"] == rid:
            audit.record(db, "release.requested", actor=user, target_type="release", target_id=rid, details={"kind": kind, "subject": subject, "case_id": case_id, "content_sha256": sha})
    audit.record(db, "release.export_refused", actor=user, outcome="denied", target_type="release", target_id=row["id"], details={"kind": kind, "content_sha256": sha})
    db.commit()
    who = "the case reviewer or the Super Admin" if case_id else "the Super Admin"
    text = (f"Release {row['id']} was refused by {last['decided_by']}: {last['note'] or 'no reason given'}. Change the content, or ask {who} again." if last else
            f"Your organisation requires a release before this leaves AMLPro. Request {row['id']} is waiting for {who}. After the release, repeat the same action.")
    raise HTTPException(status_code=409, detail={"code": "release_required", "release_id": row["id"], "kind": kind, "content_sha256": sha, "message": text})


def _may_decide(db, row, user: dict) -> bool:
    if row["tenant_id"] != user.get("tenant_id", "default"):
        return False
    if user["role"] == SUPER_ADMIN:
        return True
    case = db.execute("SELECT owner_user_id, assigned_user_id, reviewer_user_id, tenant_id FROM cases WHERE id=?", (row["case_id"],)).fetchone() if row["case_id"] else None
    return (case is not None and case["tenant_id"] == row["tenant_id"] and case["reviewer_user_id"] == user["id"]
            and user["id"] not in (case["owner_user_id"], case["assigned_user_id"], row["requested_by_id"]))


def _view(db, row, user: dict) -> dict:
    history = [dict(r) for r in db.execute("SELECT outcome, note, by_super_admin, decided_by, decided_at FROM release_decisions WHERE request_id=? ORDER BY seq", (row["id"],))]
    can = _may_decide(db, row, user)
    if history and history[-1]["by_super_admin"] and user["role"] != SUPER_ADMIN:
        can = False
    return {**{k: row[k] for k in ("id", "kind", "subject", "case_id", "title", "content_sha256", "requested_by", "requested_at")}, "what": KINDS.get(row["kind"], row["kind"]),
            "status": history[-1]["outcome"] if history else "waiting", "history": history, "can_decide": can, "own_request": row["requested_by_id"] == user["id"]}


def _load(db, release_id: str, user: dict):
    ensure_schema(db)
    row = db.execute("SELECT * FROM release_requests WHERE id=? AND tenant_id=?", (release_id, user.get("tenant_id", "default"))).fetchone()
    if row is None or not (_may_decide(db, row, user) or row["requested_by_id"] == user["id"]):
        raise HTTPException(status_code=404, detail="Release request not found")
    return row


@router.get("")
def list_releases(user=Depends(get_current_user)):
    tenant = user.get("tenant_id", "default")
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("""SELECT * FROM release_requests WHERE tenant_id=? AND (? OR requested_by_id=? OR case_id IN (SELECT id FROM cases WHERE reviewer_user_id=?))
                             ORDER BY requested_at DESC, rowid DESC LIMIT 201""", (tenant, user["role"] == SUPER_ADMIN, user["id"], user["id"])).fetchall()
        items = [_view(db, r, user) for r in rows[:200] if _may_decide(db, r, user) or r["requested_by_id"] == user["id"]]
        return {"required": required(db, tenant), "items": items, "partial": len(rows) > 200, "note": NOTE}


@router.get("/{release_id}")
def get_release(release_id: str, user=Depends(get_current_user)):
    with connect() as db:
        row = _load(db, release_id, user)
        return {**_view(db, row, user), "content": json.loads(row["review_copy"])}


class DecisionIn(BaseModel):
    model_config = {"extra": "forbid"}
    outcome: str = Field(pattern="^(released|refused)$")
    content_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    note: str = Field(default="", max_length=1000)


@router.post("/{release_id}/decision", status_code=201)
def decide(release_id: str, payload: DecisionIn, user=Depends(get_current_user)):
    from app.case_management import utc_now
    note = payload.note.strip()
    if payload.outcome == "refused" and len(note) < 5:
        raise HTTPException(status_code=422, detail="Say why the release is refused (at least 5 characters)")
    with connect() as db:
        ensure_schema(db)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        row = _load(db, release_id, user)
        view = _view(db, row, user)
        if not view["can_decide"]:
            raise HTTPException(status_code=403, detail="Only the case reviewer, when the request is not their own work, or the Super Admin can decide")
        if payload.content_sha256 != row["content_sha256"]:
            raise HTTPException(status_code=409, detail="This decision names other content than the request")
        if view["status"] == payload.outcome:
            raise HTTPException(status_code=409, detail=f"This content is already {payload.outcome}")
        db.execute("INSERT INTO release_decisions (request_id,outcome,note,by_super_admin,decided_by_id,decided_by,decided_at) VALUES (?,?,?,?,?,?,?)",
                   (release_id, payload.outcome, note, int(user["role"] == SUPER_ADMIN), user["id"], user["email"], utc_now()))
        audit.record(db, "release.decided", actor=user, target_type="release", target_id=release_id,
                     details={"outcome": payload.outcome, "kind": row["kind"], "case_id": row["case_id"], "content_sha256": row["content_sha256"], "own_request": row["requested_by_id"] == user["id"]})
        return _view(db, row, user)
