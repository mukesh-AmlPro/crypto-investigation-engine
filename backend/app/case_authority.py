"""Authority referrals and response tracking for a case (roadmap S8.19.09).

The case team records each referral it made to an authority outside AMLPro (police, a cybercrime unit or portal, a
regulator, a prosecutor or a court) with the authority's own reference, and then every update it receives or sends:

- acknowledged:          the authority confirmed receipt
- information_requested: the authority asked the case team for more (the next step is the team's)
- information_provided:  the case team answered a request
- follow_up_sent:        the case team chased the authority
- under_investigation:   the authority said it is acting on the referral
- declined:              the authority will not act (closes the referral)
- closed:                the authority closed the matter (closes the referral)

AMLPro never files, submits or contacts any authority, and nothing here is a statement from an authority unless the case
team recorded it as received. Updates cannot be edited or deleted; a referral recorded by mistake is withdrawn with a
reason. A follow-up is due a fixed number of days after the last activity on an open referral; an open request for
information is shown as waiting on the case team instead.
"""
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

KINDS = ("police", "cybercrime_unit", "regulator", "prosecutor", "court", "other")
UPDATES = ("acknowledged", "information_requested", "information_provided", "follow_up_sent",
           "under_investigation", "declined", "closed")
CLOSING = {"declined", "closed"}
MAX_REFERRALS = 50
MAX_UPDATES = 200
NOTE = ("Referrals and updates as recorded by the case team. AMLPro does not file, submit or contact any authority, and an "
        "update is the team's record of what it sent or received, not a statement from the authority. Follow-up dates are "
        "reminders for the team, not legal deadlines.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_authority_referrals (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, authority TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('police','cybercrime_unit','regulator','prosecutor','court','other')),
        jurisdiction TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL DEFAULT '', submitted_on TEXT NOT NULL,
        channel TEXT NOT NULL DEFAULT '', follow_up_days INTEGER NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        withdrawn_at TEXT, withdrawn_by TEXT, withdraw_reason TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_authority_referrals_case ON case_authority_referrals(case_id)")
    db.execute("""CREATE TABLE IF NOT EXISTS case_authority_updates (
        id TEXT PRIMARY KEY, referral_id TEXT NOT NULL, case_id TEXT NOT NULL, occurred_on TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('acknowledged','information_requested','information_provided','follow_up_sent',
                                          'under_investigation','declined','closed')),
        summary TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_authority_updates_referral ON case_authority_updates(referral_id)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_authority_updates_no_edit BEFORE UPDATE ON case_authority_updates
        BEGIN SELECT RAISE(ABORT, 'authority updates cannot be edited; record a further update instead'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_authority_updates_no_delete BEFORE DELETE ON case_authority_updates
        BEGIN SELECT RAISE(ABORT, 'authority updates cannot be deleted'); END""")


class ReferralIn(BaseModel):
    model_config = {"extra": "forbid"}
    authority: str = Field(min_length=2, max_length=160)
    kind: str = Field(pattern="^(police|cybercrime_unit|regulator|prosecutor|court|other)$")
    submitted_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    jurisdiction: str = Field(default="", pattern="^([A-Z]{2})?$")
    reference: str = Field(default="", max_length=120)
    channel: str = Field(default="", max_length=120)
    follow_up_days: int = Field(default=30, ge=1, le=365)


class UpdateIn(BaseModel):
    model_config = {"extra": "forbid"}
    occurred_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    kind: str = Field(pattern="^(acknowledged|information_requested|information_provided|follow_up_sent|under_investigation|declined|closed)$")
    summary: str = Field(min_length=3, max_length=1000)
    reference: str = Field(default="", max_length=120)


class WithdrawIn(BaseModel):
    model_config = {"extra": "forbid"}
    reason: str = Field(min_length=3, max_length=300)


def _real_past_date(value: str, label: str) -> date:
    try:
        when = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"{label} must be a real date")
    if when > date.today():
        raise HTTPException(status_code=422, detail=f"{label} cannot be in the future")
    return when


def referral_state(referral: dict, updates: list[dict], today: date) -> dict:
    """Status, next action and follow-up date of one referral from its updates. Pure function."""
    ordered = sorted(updates, key=lambda u: (u["occurred_on"], u["created_at"]))
    latest = ordered[-1] if ordered else None
    status = latest["kind"] if latest else "submitted"
    last_activity = latest["occurred_on"] if latest else referral["submitted_on"]
    references = [referral["reference"]] if referral.get("reference") else []
    references += [u["reference"] for u in ordered if u.get("reference") and u["reference"] not in references]
    state = {"status": status, "last_activity_on": last_activity, "open": False, "waiting_on": None,
             "follow_up_due_on": None, "overdue_days": 0, "references": references, "update_count": len(ordered)}
    if referral.get("withdrawn_at"):
        state["status"] = "withdrawn"
        return state
    if status in CLOSING:
        return state
    state["open"] = True
    if status == "information_requested":
        state["waiting_on"] = "case_team"
        return state
    state["waiting_on"] = "authority"
    due = date.fromisoformat(last_activity) + timedelta(days=int(referral["follow_up_days"]))
    state["follow_up_due_on"] = due.isoformat()
    state["overdue_days"] = max(0, (today - due).days)
    return state


def summarise(referrals: list[dict]) -> dict:
    """Counts and the referrals that need the case team now. Pure function over referrals with their state."""
    active = [r for r in referrals if r["state"]["status"] != "withdrawn"]
    counts = {}
    for r in active:
        counts[r["state"]["status"]] = counts.get(r["state"]["status"], 0) + 1
    overdue = sorted((r for r in active if r["state"]["overdue_days"] > 0), key=lambda r: -r["state"]["overdue_days"])
    reply = [r for r in active if r["state"]["waiting_on"] == "case_team"]
    return {"open": sum(1 for r in active if r["state"]["open"]), "closed": sum(1 for r in active if not r["state"]["open"]),
            "withdrawn": len(referrals) - len(active), "by_status": dict(sorted(counts.items())),
            "follow_up_overdue": [{"referral_id": r["id"], "authority": r["authority"], "overdue_days": r["state"]["overdue_days"],
                                   "follow_up_due_on": r["state"]["follow_up_due_on"]} for r in overdue],
            "reply_needed": [{"referral_id": r["id"], "authority": r["authority"], "requested_on": r["state"]["last_activity_on"]}
                             for r in reply]}


def _load(db, case_id, today=None):
    today = today or date.today()
    referrals = [dict(r) for r in db.execute(
        "SELECT * FROM case_authority_referrals WHERE case_id=? ORDER BY submitted_on, created_at", (case_id,))]
    updates: dict[str, list] = {}
    for u in db.execute("SELECT * FROM case_authority_updates WHERE case_id=? ORDER BY occurred_on, created_at", (case_id,)):
        updates.setdefault(u["referral_id"], []).append(dict(u))
    for r in referrals:
        r["updates"] = updates.get(r["id"], [])
        r["state"] = referral_state(r, r["updates"], today)
    return referrals


@router.get("/{case_id}/authority-referrals")
def list_referrals(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        items = _load(db, case_id)
    return {"items": items, "summary": summarise(items), "kinds": list(KINDS), "update_kinds": list(UPDATES), "note": NOTE}


@router.post("/{case_id}/authority-referrals", status_code=201)
def add_referral(case_id: str, payload: ReferralIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    _real_past_date(payload.submitted_on, "Submission date")
    authority = payload.authority.strip()
    if len(authority) < 2:
        raise HTTPException(status_code=422, detail="Name the authority the referral went to")
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        count = db.execute("SELECT COUNT(*) FROM case_authority_referrals WHERE case_id=? AND withdrawn_at IS NULL", (case_id,)).fetchone()[0]
        if count >= MAX_REFERRALS:
            raise HTTPException(status_code=409, detail=f"A case holds at most {MAX_REFERRALS} active authority referrals")
        rid = str(uuid.uuid4())
        db.execute("INSERT INTO case_authority_referrals (id, case_id, authority, kind, jurisdiction, reference, submitted_on, channel, "
                   "follow_up_days, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (rid, case_id, authority, payload.kind, payload.jurisdiction, payload.reference.strip(), payload.submitted_on,
                    payload.channel.strip(), payload.follow_up_days, user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "authority_referral_recorded", user["email"],
                     {"referral_id": rid, "kind": payload.kind, "authority": authority, "submitted_on": payload.submitted_on}, user)
        return next(r for r in _load(db, case_id) if r["id"] == rid)


def _open_referral(db, case_id, referral_id):
    row = db.execute("SELECT * FROM case_authority_referrals WHERE id=? AND case_id=?", (referral_id, case_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Authority referral not found")
    if row["withdrawn_at"]:
        raise HTTPException(status_code=409, detail="This referral is withdrawn")
    return dict(row)


@router.post("/{case_id}/authority-referrals/{referral_id}/updates", status_code=201)
def add_update(case_id: str, referral_id: str, payload: UpdateIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    when = _real_past_date(payload.occurred_on, "Update date")
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        referral = _open_referral(db, case_id, referral_id)
        if when < date.fromisoformat(referral["submitted_on"]):
            raise HTTPException(status_code=422, detail="An update cannot be dated before the referral was submitted")
        existing = [dict(u) for u in db.execute("SELECT * FROM case_authority_updates WHERE referral_id=?", (referral_id,))]
        state = referral_state(referral, existing, date.today())
        if not state["open"]:
            raise HTTPException(status_code=409, detail="This referral is closed; record a new referral if the authority reopens it")
        if len(existing) >= MAX_UPDATES:
            raise HTTPException(status_code=409, detail=f"A referral holds at most {MAX_UPDATES} updates")
        if payload.kind == "information_provided" and not any(u["kind"] == "information_requested" for u in existing):
            raise HTTPException(status_code=422, detail="Record the authority's request before the information provided")
        uid = str(uuid.uuid4())
        db.execute("INSERT INTO case_authority_updates (id, referral_id, case_id, occurred_on, kind, summary, reference, created_by, created_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?)",
                   (uid, referral_id, case_id, payload.occurred_on, payload.kind, payload.summary.strip(), payload.reference.strip(),
                    user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "authority_update_recorded", user["email"],
                     {"referral_id": referral_id, "update_id": uid, "kind": payload.kind, "occurred_on": payload.occurred_on}, user)
        return next(r for r in _load(db, case_id) if r["id"] == referral_id)


@router.post("/{case_id}/authority-referrals/{referral_id}/retract")
def withdraw_referral(case_id: str, referral_id: str, payload: WithdrawIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        _open_referral(db, case_id, referral_id)
        db.execute("UPDATE case_authority_referrals SET withdrawn_at=?, withdrawn_by=?, withdraw_reason=? WHERE id=?",
                   (datetime.now(timezone.utc).isoformat(), user["email"], payload.reason.strip(), referral_id))
        record_event(db, case_id, "authority_referral_withdrawn", user["email"], {"referral_id": referral_id, "reason": payload.reason.strip()}, user)
        return next(r for r in _load(db, case_id) if r["id"] == referral_id)
