"""KYT dispositions and analyst-approved risk decision records (roadmap S7.21.08 and S7.21.09).

An investigator records a decision on one of their own saved screenings (address, transaction, deposit or withdrawal):

- accept_risk           proceed under your own procedure; the risk shown by the screening is accepted
- hold                  hold for more information before proceeding
- reject                do not proceed
- escalate              pass to a senior reviewer or your compliance officer

Each decision states its reason and is bound to the saved screening it was made on: the saved result, reasons and
limits are copied into the record together with a SHA-256 of that screening, so a later reader sees exactly what the
analyst decided on, even after sanctions lists or labels have changed.

Four eyes: accepting risk on any result other than "No Direct Match Found", or on a deposit or withdrawal for which a
review was required, needs a named second person in the same organisation. Any other decision may also name one. The
named person (never the analyst) approves or declines once, with a comment. Until then the decision reads
"awaiting approval", never as approved.

An accepted risk has a last day (R02-09). After it the decision reads "expired" and the screening counts as open again.

Records are append-only (database triggers refuse updates and deletes) and every decision and approval is an audit
record written in the same transaction: no audit record, no decision. AMLPro does not credit, block or release funds;
a decision is the organisation's own record and does not change the screening result, sanctions facts or labels.
"""
import hashlib
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.intel import kyt_report
from app.intel.screening_queue import NO_FINDING, PRIORITY

router = APIRouter(tags=["Address screening"])

KINDS = ("address", "transaction", "deposit", "withdrawal")
DECISIONS = ("accept_risk", "hold", "reject", "escalate")
DECISION_LABELS = {"accept_risk": "Accept risk and proceed under our procedure", "hold": "Hold for more information",
                   "reject": "Reject", "escalate": "Escalate"}
NOTE = ("A decision is your organisation's own record. It does not change the screening result, sanctions facts or "
        "labels, and AMLPro does not credit, block or release funds. The screening it rests on is a lead, not proof.")
FOUR_EYES = ("Accepting risk on a result other than 'No Direct Match Found', or on a transfer for which a review was "
             "required, needs approval by a second person in your organisation.")
ID = r"^[0-9a-f-]{36}$"


class DecisionIn(BaseModel):
    model_config = {"extra": "forbid"}
    kind: Literal["address", "transaction", "deposit", "withdrawal"]
    screening_id: str = Field(pattern=ID)
    decision: Literal["accept_risk", "hold", "reject", "escalate"]
    rationale: str = Field(min_length=1, max_length=2000)
    approver_email: str | None = Field(default=None, min_length=3, max_length=254)
    valid_until: date | None = None      # last day (UTC) of an accepted risk; needed for accept_risk


class ApprovalIn(BaseModel):
    model_config = {"extra": "forbid"}
    outcome: Literal["approved", "declined"]
    comment: str = Field(min_length=1, max_length=2000)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS kyt_decisions (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, analyst_email TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('address','transaction','deposit','withdrawal')),
        screening_id TEXT NOT NULL, network TEXT NOT NULL, screening_result TEXT NOT NULL,
        screening_json TEXT NOT NULL, screening_sha256 TEXT NOT NULL,
        decision TEXT NOT NULL CHECK(decision IN ('accept_risk','hold','reject','escalate')),
        rationale TEXT NOT NULL, approval_required INTEGER NOT NULL, approver_user_id TEXT, approver_email TEXT,
        created_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS kyt_decision_approvals (
        decision_id TEXT PRIMARY KEY REFERENCES kyt_decisions(id), tenant_id TEXT NOT NULL,
        approver_user_id TEXT NOT NULL, approver_email TEXT NOT NULL,
        outcome TEXT NOT NULL CHECK(outcome IN ('approved','declined')), comment TEXT NOT NULL, created_at TEXT NOT NULL)""")
    if "valid_until" not in {r[1] for r in db.execute("PRAGMA table_info(kyt_decisions)")}:
        db.execute("ALTER TABLE kyt_decisions ADD COLUMN valid_until TEXT")
    db.execute("CREATE INDEX IF NOT EXISTS idx_kyt_decisions_screening ON kyt_decisions(tenant_id,kind,screening_id)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_kyt_decisions_approver ON kyt_decisions(tenant_id,approver_user_id)")
    for table in ("kyt_decisions", "kyt_decision_approvals"):
        for op in ("UPDATE", "DELETE"):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table}
                           BEGIN SELECT RAISE(ABORT, 'KYT decision records are append-only'); END""")


def screening_sha256(section: dict) -> str:
    """SHA-256 of the saved screening as canonical JSON (keys sorted, no spaces)."""
    return hashlib.sha256(json.dumps(section, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def needs_approval(kind: str, section: dict, decision: str) -> bool:
    """Four eyes: accepting risk on anything but a clean, complete 'No Direct Match Found' needs a second person."""
    if decision != "accept_risk":
        return False
    if PRIORITY.get(section.get("result"), 0) != NO_FINDING:
        return True  # a finding, an incomplete check, or a status this code does not know
    if kind in ("deposit", "withdrawal") and section.get("review_required"):
        return True
    return kind == "address" and not section.get("transactions_read", False)


LONGEST = timedelta(days=366)


def _last_day(payload) -> str | None:
    today = datetime.now(timezone.utc).date()
    if payload.decision != "accept_risk":
        if payload.valid_until is not None:
            raise HTTPException(status_code=422, detail="Only an accepted risk has a last day")
        return None
    if payload.valid_until is None:
        raise HTTPException(status_code=422, detail="Name the last day on which the risk is accepted. After it the screening has to be decided again")
    if not today <= payload.valid_until <= today + LONGEST:
        raise HTTPException(status_code=422, detail="The last day must be between today and one year from now")
    return payload.valid_until.isoformat()


def state(row, approval, today: str | None = None) -> str:
    """An accepted risk whose last day has passed is expired, whoever approved it. Decisions from before 2027-01 have no last day and stay as they are."""
    if row["valid_until"] and row["valid_until"] < (today or datetime.now(timezone.utc).date().isoformat()) and (approval is None or approval["outcome"] == "approved"):
        return "expired"
    if approval is not None:
        return "approved" if approval["outcome"] == "approved" else "approval_declined"
    return "awaiting_approval" if row["approver_user_id"] else "recorded"


def _view(row, approval) -> dict:
    return {"id": row["id"], "kind": row["kind"], "screening_id": row["screening_id"], "network": row["network"],
            "screening_result": row["screening_result"], "screening": json.loads(row["screening_json"]),
            "screening_sha256": row["screening_sha256"], "decision": row["decision"],
            "decision_label": DECISION_LABELS[row["decision"]], "rationale": row["rationale"],
            "analyst": row["analyst_email"], "recorded_at": row["created_at"],
            "approval_required": bool(row["approval_required"]), "approver": row["approver_email"], "valid_until": row["valid_until"],
            "approval": None if approval is None else {"outcome": approval["outcome"], "comment": approval["comment"],
                                                       "by": approval["approver_email"],
                                                       "recorded_at": approval["created_at"]},
            "state": state(row, approval)}


def _approver(db, email: str | None, user: dict, tenant_id: str):
    if email is None:
        return None
    row = db.execute("SELECT id,email FROM users WHERE lower(email)=lower(?) AND tenant_id=? AND is_active=1",
                     (email.strip(), tenant_id)).fetchone()
    if row is None:  # same answer for unknown, inactive and other-organisation users
        raise HTTPException(status_code=422, detail="The approver must be an active user in your organisation")
    if str(row["id"]) == str(user["id"]):
        raise HTTPException(status_code=422, detail="The approver must be a different person from the analyst")
    return row


def _approvals(db, ids: list[str]) -> dict:
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {r["decision_id"]: r for r in db.execute(
        f"SELECT * FROM kyt_decision_approvals WHERE decision_id IN ({marks})", ids)}


@router.post("/decisions", status_code=201)
def record_decision(payload: DecisionIn, user=Depends(get_current_user)):
    """Record a disposition on one of this investigator's own saved screenings, bound to that screening."""
    rationale = payload.rationale.strip()
    if not rationale:
        raise HTTPException(status_code=422, detail="A non-empty rationale is required")
    tenant_id = str(user.get("tenant_id") or "default")
    with connect() as db:
        ensure_schema(db)
        row = kyt_report._saved(db, payload.kind, payload.screening_id, user)
        if row is None:
            raise HTTPException(status_code=404, detail="Saved screening not found")
        section, limits, _ = kyt_report.screening_section(payload.kind, row)
        snapshot = {**section, "limitations": kyt_report.GENERAL_LIMITS + limits}
        last_day = _last_day(payload)
        required = needs_approval(payload.kind, section, payload.decision)
        approver = _approver(db, payload.approver_email, user, tenant_id)
        if required and approver is None:
            raise HTTPException(status_code=422, detail=FOUR_EYES + " Name the approver.")
        decision_id, created_at = str(uuid.uuid4()), _now()
        digest = screening_sha256(snapshot)
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO kyt_decisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            decision_id, tenant_id, str(user["id"]), str(user.get("email") or ""), payload.kind, row["id"],
            row["network"], row["status"], json.dumps(snapshot, ensure_ascii=False), digest, payload.decision,
            rationale, int(required), approver["id"] if approver else None, approver["email"] if approver else None,
            created_at, last_day))
        audit.record(db, "screening.decision_recorded", actor=user, target_type="kyt_decision", target_id=decision_id,
                     tenant_id=tenant_id, details={"kind": payload.kind, "screening_id": row["id"],
                                                   "network": row["network"], "screening_result": row["status"],
                                                   "decision": payload.decision, "screening_sha256": digest, "valid_until": last_day,
                                                   "approval_required": required,
                                                   "approver": approver["email"] if approver else None})
        saved = db.execute("SELECT * FROM kyt_decisions WHERE id=?", (decision_id,)).fetchone()
    return {**_view(saved, None), "note": NOTE}


@router.get("/decisions")
def list_decisions(kind: Literal["address", "transaction", "deposit", "withdrawal"] | None = None,
                   screening_id: str | None = Query(default=None, pattern=ID),
                   awaiting: Literal["me"] | None = None,
                   limit: int = Query(default=50, ge=1, le=200), user=Depends(get_current_user)):
    """Decisions on this investigator's own screenings, or (awaiting=me) decisions waiting for this user's approval."""
    tenant_id, uid = str(user.get("tenant_id") or "default"), str(user["id"])
    if awaiting == "me":
        sql = ("SELECT d.* FROM kyt_decisions d LEFT JOIN kyt_decision_approvals a ON a.decision_id=d.id "
               "WHERE d.tenant_id=? AND d.approver_user_id=? AND a.decision_id IS NULL")
        params = [tenant_id, uid]
    else:
        if (kind is None) != (screening_id is None):
            raise HTTPException(status_code=422, detail="Give both the screening kind and its id, or neither")
        sql, params = "SELECT d.* FROM kyt_decisions d WHERE d.tenant_id=? AND d.user_id=?", [tenant_id, uid]
        if kind is not None:
            sql += " AND d.kind=? AND d.screening_id=?"
            params += [kind, screening_id]
    with connect() as db:
        ensure_schema(db)
        rows = db.execute(sql + " ORDER BY d.created_at DESC, d.rowid DESC LIMIT ?", (*params, limit)).fetchall()
        approvals = _approvals(db, [r["id"] for r in rows])
    return {"items": [_view(r, approvals.get(r["id"])) for r in rows], "note": NOTE, "four_eyes": FOUR_EYES}


@router.post("/decisions/{decision_id}/approval", status_code=201)
def approve_decision(payload: ApprovalIn, decision_id: str = Path(pattern=ID), user=Depends(get_current_user)):
    """The named approver approves or declines a decision, once. Other users get the same answer as a missing one."""
    comment = payload.comment.strip()
    if not comment:
        raise HTTPException(status_code=422, detail="A non-empty comment is required")
    tenant_id = str(user.get("tenant_id") or "default")
    with connect() as db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM kyt_decisions WHERE id=? AND tenant_id=? AND approver_user_id=?",
                         (decision_id, tenant_id, str(user["id"]))).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Decision awaiting your approval not found")
        if str(row["user_id"]) == str(user["id"]):  # defence in depth; creation already refuses this
            raise HTTPException(status_code=403, detail="An analyst cannot approve their own decision")
        if db.execute("SELECT 1 FROM kyt_decision_approvals WHERE decision_id=?", (decision_id,)).fetchone():
            raise HTTPException(status_code=409, detail="This decision already has an approval outcome")
        if screening_sha256(json.loads(row["screening_json"])) != row["screening_sha256"]:
            raise HTTPException(status_code=409, detail="The saved screening snapshot does not match its SHA-256")
        created_at = _now()
        db.execute("INSERT INTO kyt_decision_approvals VALUES (?,?,?,?,?,?,?)", (
            decision_id, tenant_id, str(user["id"]), str(user.get("email") or ""), payload.outcome, comment,
            created_at))
        audit.record(db, "screening.decision_approval_recorded", actor=user, target_type="kyt_decision",
                     target_id=decision_id, tenant_id=tenant_id,
                     details={"outcome": payload.outcome, "decision": row["decision"], "kind": row["kind"],
                              "screening_id": row["screening_id"], "analyst": row["analyst_email"]})
        approval = db.execute("SELECT * FROM kyt_decision_approvals WHERE decision_id=?", (decision_id,)).fetchone()
    return {**_view(row, approval), "note": NOTE}


def for_screening(kind: str, screening_id: str, user: dict) -> list[dict]:
    """Decisions on one saved screening, oldest first, for the KYT report."""
    tenant_id = str(user.get("tenant_id") or "default")
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("""SELECT * FROM kyt_decisions WHERE tenant_id=? AND user_id=? AND kind=? AND screening_id=?
                             ORDER BY created_at, rowid""", (tenant_id, str(user["id"]), kind, screening_id)).fetchall()
        approvals = _approvals(db, [r["id"] for r in rows])
    out = []
    for r in rows:
        a = approvals.get(r["id"])
        out.append({"decision": r["decision"], "rationale": r["rationale"], "analyst": r["analyst_email"],
                    "recorded_at": r["created_at"], "screening_sha256": r["screening_sha256"],
                    "approval_required": bool(r["approval_required"]), "approver": r["approver_email"], "valid_until": r["valid_until"],
                    "state": state(r, a), "approval_comment": a["comment"] if a else None,
                    "approval_recorded_at": a["created_at"] if a else None})
    return out
