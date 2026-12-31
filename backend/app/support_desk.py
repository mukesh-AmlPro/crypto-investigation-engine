"""Questions and problems sent to the Super Admin, with their status and answers (roadmap S11.9.02).

A signed-in person sees only their own requests; the Super Admin sees those of the own organisation, answers and closes them. Messages are
never changed. Text that holds a recovery phrase, private key, password or API key is refused and not stored. No e-mail is sent: the person
sees the answer here, and the notification bell shows answers not read yet (and, to the Super Admin, requests waiting for an answer). The audit log records that something was sent, never its text.
"""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app import audit
from app.auth import get_current_user, require_roles
from app.db import connect
from app.roles import SUPER_ADMIN
from app.sensitive_scan import CREDENTIAL, SECRET, scan_text

router = APIRouter(prefix="/api/v1/support", tags=["Support"])
admin_router = APIRouter(prefix="/api/v1/admin/support", tags=["Support"])
TOPICS = {"question": "Question", "problem": "Something does not work", "account": "My account", "other": "Other"}
MAX_OPEN, NEW_PER_HOUR, MESSAGES_PER_HOUR, MAX_MESSAGES = 20, 5, 20, 200
NOTE = "Never send a recovery phrase, private key, password or code. AMLPro never asks for them. Answers appear here; no e-mail is sent."


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS support_requests (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, user_email TEXT NOT NULL, topic TEXT NOT NULL, subject TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'waiting' CHECK(status IN ('waiting','answered','closed')), created_at TEXT NOT NULL, updated_at TEXT NOT NULL, closed_at TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS support_messages (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL REFERENCES support_requests(id), user_id TEXT NOT NULL, by_support INTEGER NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL)""")
    if "user_seen_at" not in {r[1] for r in db.execute("PRAGMA table_info(support_requests)")}:
        db.execute("ALTER TABLE support_requests ADD COLUMN user_seen_at TEXT")  # when the person last read their requests
    db.execute("CREATE INDEX IF NOT EXISTS idx_support_requests ON support_requests(tenant_id, user_id, updated_at)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_support_messages ON support_messages(user_id, created_at)")
    for op in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS support_messages_no_{op.lower()} BEFORE {op} ON support_messages
            BEGIN SELECT RAISE(ABORT, 'support messages are append-only'); END""")


def _no_secret(value: str) -> str:
    found = sorted({h["kind"] for h in scan_text(value) if h["category"] in (SECRET, CREDENTIAL)})
    if found:  # the text itself never goes into the message
        raise HTTPException(status_code=422, detail=f"This text seems to contain a secret ({', '.join(found)}). It was not stored. Remove it. If it is real, stop using it.")
    return value


class MessageIn(BaseModel):
    model_config = {"extra": "forbid"}
    body: str = Field(min_length=3, max_length=4000)

    @field_validator("body")
    @classmethod
    def text(cls, v: str) -> str:
        v = "".join(ch for ch in v if ch.isprintable() or ch in "\n\t").strip()
        if len(v) < 3:
            raise ValueError("Write at least 3 characters")
        return v


class RequestIn(MessageIn):
    topic: str = Field(pattern=f"^({'|'.join(TOPICS)})$")
    subject: str = Field(min_length=3, max_length=160)

    @field_validator("subject")
    @classmethod
    def one_line(cls, v: str) -> str:
        v = " ".join("".join(ch if ch.isprintable() else " " for ch in v).split())
        if len(v) < 3:
            raise ValueError("Write a short subject")
        return v


def _load(db, request_id: str, user: dict, *, support: bool = False):
    row = db.execute("SELECT * FROM support_requests WHERE id=? AND tenant_id=?", (request_id, user.get("tenant_id", "default"))).fetchone()
    if row is None or (not support and row["user_id"] != user["id"]):
        raise HTTPException(status_code=404, detail="Request not found")
    return row


def _view(db, row, *, support: bool = False) -> dict:
    messages = [{"by": "support" if m["by_support"] else "you" if not support else row["user_email"], "body": m["body"], "at": m["created_at"]}
                for m in db.execute("SELECT * FROM support_messages WHERE request_id=? ORDER BY seq", (row["id"],))]
    out = {**{k: row[k] for k in ("id", "topic", "subject", "status", "created_at", "updated_at", "closed_at")}, "topic_name": TOPICS.get(row["topic"], row["topic"]), "messages": messages}
    return {**out, "from": row["user_email"]} if support else out


def _write(db, row_id: str, user: dict, body: str, *, support: bool = False) -> None:
    if db.execute("SELECT COUNT(*) FROM support_messages WHERE request_id=?", (row_id,)).fetchone()[0] >= MAX_MESSAGES:
        raise HTTPException(status_code=409, detail="This request is too long. Start a new one.")
    hour = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    if not support and db.execute("SELECT COUNT(*) FROM support_messages WHERE user_id=? AND by_support=0 AND created_at>=?", (user["id"], hour)).fetchone()[0] >= MESSAGES_PER_HOUR:
        raise HTTPException(status_code=429, detail=f"At most {MESSAGES_PER_HOUR} messages an hour. Try again later.")
    db.execute("INSERT INTO support_messages (request_id,user_id,by_support,body,created_at) VALUES (?,?,?,?,?)", (row_id, user["id"], int(support), body, _now()))


def _locked(db):
    ensure_schema(db)
    db.commit()
    db.execute("BEGIN IMMEDIATE")


NEW_ANSWER = ("EXISTS (SELECT 1 FROM support_messages m WHERE m.request_id=support_requests.id AND m.by_support=1 "
              "AND m.created_at > COALESCE(support_requests.user_seen_at, ''))")


@router.get("")
def my_requests(user=Depends(get_current_user)):
    """The person's requests. Reading them marks every answer as seen (S11.9.02 notices)."""
    with connect() as db:
        ensure_schema(db)
        tenant = user.get("tenant_id", "default")
        rows = db.execute(f"SELECT *, {NEW_ANSWER} AS new_answer FROM support_requests WHERE tenant_id=? AND user_id=? "
                          "ORDER BY updated_at DESC LIMIT 100", (tenant, user["id"])).fetchall()
        items = [{**_view(db, r), "new_answer": bool(r["new_answer"])} for r in rows]
        db.execute("UPDATE support_requests SET user_seen_at=? WHERE tenant_id=? AND user_id=?", (_now(), tenant, user["id"]))
        return {"items": items, "topics": TOPICS, "note": NOTE}


@router.get("/notices")
def notices(user=Depends(get_current_user)):
    """For the notification bell: answers the person has not read yet and, for the Super Admin, requests waiting for an answer."""
    with connect() as db:
        ensure_schema(db)
        tenant = user.get("tenant_id", "default")
        rows = db.execute(f"""SELECT id, subject, (SELECT MAX(created_at) FROM support_messages m WHERE m.request_id=support_requests.id
                              AND m.by_support=1) AS answered_at FROM support_requests WHERE tenant_id=? AND user_id=? AND {NEW_ANSWER}
                              ORDER BY answered_at DESC LIMIT 21""", (tenant, user["id"])).fetchall()
        waiting = None
        if user.get("role") == SUPER_ADMIN:
            waiting = db.execute("SELECT COUNT(*) FROM support_requests WHERE tenant_id=? AND status='waiting'", (tenant,)).fetchone()[0]
        return {"answers": [dict(r) for r in rows[:20]], "answer_count": len(rows[:20]), "more": len(rows) > 20, "waiting": waiting}


@router.post("", status_code=201)
def send_request(payload: RequestIn, user=Depends(get_current_user)):
    _no_secret(payload.subject + "\n" + payload.body)
    with connect() as db:
        _locked(db)
        hour = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        if db.execute("SELECT COUNT(*) FROM support_requests WHERE user_id=? AND created_at>=?", (user["id"], hour)).fetchone()[0] >= NEW_PER_HOUR:
            raise HTTPException(status_code=429, detail=f"At most {NEW_PER_HOUR} new requests an hour. Add to an open request, or try again later.")
        if db.execute("SELECT COUNT(*) FROM support_requests WHERE user_id=? AND status<>'closed'", (user["id"],)).fetchone()[0] >= MAX_OPEN:
            raise HTTPException(status_code=409, detail=f"You have {MAX_OPEN} open requests. Add to one of them.")
        rid, now = "SUP-" + uuid.uuid4().hex[:10].upper(), _now()
        db.execute("INSERT INTO support_requests (id,tenant_id,user_id,user_email,topic,subject,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                   (rid, user.get("tenant_id", "default"), user["id"], user["email"], payload.topic, payload.subject, now, now))
        _write(db, rid, user, payload.body)
        audit.record(db, "support.requested", actor=user, target_type="support_request", target_id=rid, details={"topic": payload.topic, "characters": len(payload.body)})
        return _view(db, _load(db, rid, user))


@router.post("/{request_id}/messages", status_code=201)
def add_message(request_id: str, payload: MessageIn, user=Depends(get_current_user)):
    _no_secret(payload.body)
    with connect() as db:
        _locked(db)
        if _load(db, request_id, user)["status"] == "closed":
            raise HTTPException(status_code=409, detail="This request is closed. Send a new one.")
        _write(db, request_id, user, payload.body)
        db.execute("UPDATE support_requests SET status='waiting', updated_at=? WHERE id=?", (_now(), request_id))
        audit.record(db, "support.message_added", actor=user, target_type="support_request", target_id=request_id, details={"characters": len(payload.body)})
        return _view(db, _load(db, request_id, user))


@admin_router.get("")
def all_requests(status: str = Query(default="open", pattern="^(open|closed)$"), user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        ensure_schema(db)
        where = "status='closed'" if status == "closed" else "status<>'closed'"
        order = "updated_at DESC" if status == "closed" else "status='waiting' DESC, updated_at"  # who waits longest comes first
        rows = db.execute(f"SELECT * FROM support_requests WHERE tenant_id=? AND {where} ORDER BY {order} LIMIT 201", (user.get("tenant_id", "default"),)).fetchall()
        return {"items": [_view(db, r, support=True) for r in rows[:200]], "partial": len(rows) > 200}


@admin_router.post("/{request_id}/answer", status_code=201)
def answer(request_id: str, payload: MessageIn, user=Depends(require_roles(SUPER_ADMIN))):
    _no_secret(payload.body)
    with connect() as db:
        _locked(db)
        if _load(db, request_id, user, support=True)["status"] == "closed":
            raise HTTPException(status_code=409, detail="This request is closed")
        _write(db, request_id, user, payload.body, support=True)
        db.execute("UPDATE support_requests SET status='answered', updated_at=? WHERE id=?", (_now(), request_id))
        audit.record(db, "support.answered", actor=user, target_type="support_request", target_id=request_id, details={"characters": len(payload.body)})
        return _view(db, _load(db, request_id, user, support=True), support=True)


@admin_router.post("/{request_id}/close")
def close(request_id: str, user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        _locked(db)
        if _load(db, request_id, user, support=True)["status"] == "closed":
            raise HTTPException(status_code=409, detail="This request is already closed")
        now = _now()
        db.execute("UPDATE support_requests SET status='closed', closed_at=?, updated_at=? WHERE id=?", (now, now, request_id))
        audit.record(db, "support.closed", actor=user, target_type="support_request", target_id=request_id)
        return _view(db, _load(db, request_id, user, support=True), support=True)
