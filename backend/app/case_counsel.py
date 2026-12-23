"""Counsel referrals for a case (roadmap S8.19.16).

When a client's matter needs a lawyer (civil recovery, an asset-freezing application, support with a criminal complaint,
insolvency, a regulatory matter or advice), the case team records the referral it made to outside counsel: the firm or
counsel, the purpose, the client's consent to the referral (date and how it was given, required and not later than the
referral), and which exhibits from the case exhibit register (S8.19.06) were shared, copied with their title at the
time of the referral. Then every update the team receives or sends:

- conflict_check:        counsel is running a conflict check
- accepted:              counsel accepted the instruction
- information_requested: counsel asked the case team for more (the next step is the team's)
- information_provided:  the case team answered a request
- advice_received:       counsel's advice arrived (the record notes that it arrived, not its content)
- action_filed:          counsel told the team it filed or served something
- follow_up_sent:        the case team chased counsel
- declined:              counsel will not act (closes the referral)
- closed:                the referral is finished (closes the referral)

AMLPro gives no legal advice, does not contact counsel and does not check consent; every entry is the case team's own
record. Updates cannot be edited or deleted; a referral recorded by mistake is withdrawn with a reason. Exhibits shared
with counsel and later withdrawn from the register are flagged so the team can tell counsel.
"""
import json
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.case_authority import referral_state as _authority_state
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

PURPOSES = ("civil_recovery", "asset_freezing", "criminal_complaint", "insolvency", "regulatory", "advice", "other")
CONSENT_METHODS = ("signed_letter", "email", "recorded_call", "in_person", "other")
UPDATES = ("conflict_check", "accepted", "information_requested", "information_provided", "advice_received",
           "action_filed", "follow_up_sent", "declined", "closed")
MAX_REFERRALS = 30
MAX_UPDATES = 200
MAX_SHARED = 100
NOTE = ("Counsel referrals and updates as recorded by the case team. AMLPro gives no legal advice, does not contact counsel "
        "and does not check the client's consent. Record that advice arrived, not what it says: notes stored here are not "
        "made privileged by being stored. Follow-up dates are reminders for the team, not legal deadlines.")


def ensure_schema(db):
    from app import case_exhibits
    case_exhibits.ensure_schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS case_counsel_referrals (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, counsel TEXT NOT NULL,
        purpose TEXT NOT NULL CHECK(purpose IN ('civil_recovery','asset_freezing','criminal_complaint','insolvency','regulatory','advice','other')),
        jurisdiction TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL DEFAULT '', referred_on TEXT NOT NULL,
        consent_on TEXT NOT NULL, consent_method TEXT NOT NULL, shared_exhibits TEXT NOT NULL DEFAULT '[]',
        follow_up_days INTEGER NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
        withdrawn_at TEXT, withdrawn_by TEXT, withdraw_reason TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_counsel_referrals_case ON case_counsel_referrals(case_id)")
    db.execute("""CREATE TABLE IF NOT EXISTS case_counsel_updates (
        id TEXT PRIMARY KEY, referral_id TEXT NOT NULL, case_id TEXT NOT NULL, occurred_on TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('conflict_check','accepted','information_requested','information_provided',
                                          'advice_received','action_filed','follow_up_sent','declined','closed')),
        summary TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_counsel_updates_referral ON case_counsel_updates(referral_id)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_counsel_updates_no_edit BEFORE UPDATE ON case_counsel_updates
        BEGIN SELECT RAISE(ABORT, 'counsel updates cannot be edited; record a further update instead'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_counsel_updates_no_delete BEFORE DELETE ON case_counsel_updates
        BEGIN SELECT RAISE(ABORT, 'counsel updates cannot be deleted'); END""")


class ReferralIn(BaseModel):
    model_config = {"extra": "forbid"}
    counsel: str = Field(min_length=2, max_length=160)
    purpose: str = Field(pattern="^(civil_recovery|asset_freezing|criminal_complaint|insolvency|regulatory|advice|other)$")
    referred_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    consent_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    consent_method: str = Field(pattern="^(signed_letter|email|recorded_call|in_person|other)$")
    exhibits: list[int] = Field(default_factory=list, max_length=MAX_SHARED)
    jurisdiction: str = Field(default="", pattern="^([A-Z]{2})?$")
    reference: str = Field(default="", max_length=120)
    follow_up_days: int = Field(default=21, ge=1, le=365)


class UpdateIn(BaseModel):
    model_config = {"extra": "forbid"}
    occurred_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    kind: str = Field(pattern="^(conflict_check|accepted|information_requested|information_provided|advice_received|action_filed|follow_up_sent|declined|closed)$")
    summary: str = Field(min_length=3, max_length=500)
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


def counsel_state(referral: dict, updates: list[dict], today: date) -> dict:
    """Status, who the next step waits on and the follow-up date of one counsel referral. Pure function.

    Same rules as authority referrals: an open request for information waits on the case team; any other open state
    waits on counsel with a follow-up due a fixed number of days after the last activity."""
    state = _authority_state({**referral, "submitted_on": referral["referred_on"]}, updates, today)
    if state["status"] == "submitted":
        state["status"] = "referred"
    if state["waiting_on"] == "authority":
        state["waiting_on"] = "counsel"
    state["advice_received"] = sum(1 for u in updates if u["kind"] == "advice_received")
    state["actions_filed"] = sum(1 for u in updates if u["kind"] == "action_filed")
    return state


def shared_status(shared: list[dict], current: dict) -> list[dict]:
    """Mark each exhibit shared with counsel that has since been withdrawn from the register. Pure function."""
    out = []
    for s in shared:
        now = current.get(s["exhibit_id"])
        out.append({**s, "withdrawn_since_shared": bool(now and now.get("withdrawn_at"))})
    return out


def summarise(referrals: list[dict]) -> dict:
    """Counts and the referrals that need the case team now. Pure function over referrals with their state."""
    active = [r for r in referrals if r["state"]["status"] != "withdrawn"]
    counts: dict[str, int] = {}
    for r in active:
        counts[r["state"]["status"]] = counts.get(r["state"]["status"], 0) + 1
    overdue = sorted((r for r in active if r["state"]["overdue_days"] > 0), key=lambda r: -r["state"]["overdue_days"])
    tell = [r for r in active if r["state"]["open"] and any(x["withdrawn_since_shared"] for x in r["shared_exhibits"])]
    return {"open": sum(1 for r in active if r["state"]["open"]), "closed": sum(1 for r in active if not r["state"]["open"]),
            "withdrawn": len(referrals) - len(active), "by_status": dict(sorted(counts.items())),
            "follow_up_overdue": [{"referral_id": r["id"], "counsel": r["counsel"], "overdue_days": r["state"]["overdue_days"],
                                   "follow_up_due_on": r["state"]["follow_up_due_on"]} for r in overdue],
            "reply_needed": [{"referral_id": r["id"], "counsel": r["counsel"], "requested_on": r["state"]["last_activity_on"]}
                             for r in active if r["state"]["waiting_on"] == "case_team"],
            "tell_counsel_exhibit_withdrawn": [{"referral_id": r["id"], "counsel": r["counsel"],
                                               "exhibits": [x["label"] for x in r["shared_exhibits"] if x["withdrawn_since_shared"]]}
                                              for r in tell]}


def _load(db, case_id, today=None):
    today = today or date.today()
    referrals = [dict(r) for r in db.execute(
        "SELECT * FROM case_counsel_referrals WHERE case_id=? ORDER BY referred_on, created_at", (case_id,))]
    updates: dict[str, list] = {}
    for u in db.execute("SELECT * FROM case_counsel_updates WHERE case_id=? ORDER BY occurred_on, created_at", (case_id,)):
        updates.setdefault(u["referral_id"], []).append(dict(u))
    exhibits = {r["id"]: dict(r) for r in db.execute("SELECT id, withdrawn_at FROM case_exhibits WHERE case_id=?", (case_id,))}
    for r in referrals:
        r["shared_exhibits"] = shared_status(json.loads(r.pop("shared_exhibits") or "[]"), exhibits)
        r["updates"] = updates.get(r["id"], [])
        r["state"] = counsel_state(r, r["updates"], today)
    return referrals


@router.get("/{case_id}/counsel-referrals")
def list_referrals(case_id: str, user=Depends(get_current_user)):
    from app.case_exhibits import label
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        items = _load(db, case_id)
        available = [{"number": r["number"], "label": label(r["number"]), "title": r["title"]} for r in db.execute(
            "SELECT number, title FROM case_exhibits WHERE case_id=? AND withdrawn_at IS NULL ORDER BY number", (case_id,))]
    return {"items": items, "summary": summarise(items), "purposes": list(PURPOSES), "consent_methods": list(CONSENT_METHODS),
            "update_kinds": list(UPDATES), "exhibits": available, "note": NOTE}


@router.post("/{case_id}/counsel-referrals", status_code=201)
def add_referral(case_id: str, payload: ReferralIn, user=Depends(get_current_user)):
    from app.case_exhibits import label
    from app.case_management import ensure_case, record_event
    referred = _real_past_date(payload.referred_on, "Referral date")
    consent = _real_past_date(payload.consent_on, "Consent date")
    if consent > referred:
        raise HTTPException(status_code=422, detail="Record the client's consent on or before the referral date")
    counsel = payload.counsel.strip()
    if len(counsel) < 2:
        raise HTTPException(status_code=422, detail="Name the counsel or firm the matter was referred to")
    numbers = sorted(set(payload.exhibits))
    if len(numbers) != len(payload.exhibits):
        raise HTTPException(status_code=422, detail="List each exhibit once")
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        count = db.execute("SELECT COUNT(*) FROM case_counsel_referrals WHERE case_id=? AND withdrawn_at IS NULL", (case_id,)).fetchone()[0]
        if count >= MAX_REFERRALS:
            raise HTTPException(status_code=409, detail=f"A case holds at most {MAX_REFERRALS} active counsel referrals")
        shared = []
        for n in numbers:
            row = db.execute("SELECT id, number, title, withdrawn_at FROM case_exhibits WHERE case_id=? AND number=?", (case_id, n)).fetchone()
            if row is None:
                raise HTTPException(status_code=422, detail=f"{label(n)} is not in this case's exhibit register")
            if row["withdrawn_at"]:
                raise HTTPException(status_code=422, detail=f"{label(n)} is withdrawn and cannot be shared")
            shared.append({"exhibit_id": row["id"], "label": label(row["number"]), "title": row["title"]})
        rid = str(uuid.uuid4())
        db.execute("INSERT INTO case_counsel_referrals (id, case_id, counsel, purpose, jurisdiction, reference, referred_on, consent_on, "
                   "consent_method, shared_exhibits, follow_up_days, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (rid, case_id, counsel, payload.purpose, payload.jurisdiction, payload.reference.strip(), payload.referred_on,
                    payload.consent_on, payload.consent_method, json.dumps(shared), payload.follow_up_days, user["email"],
                    datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "counsel_referral_recorded", user["email"],
                     {"referral_id": rid, "purpose": payload.purpose, "counsel": counsel, "referred_on": payload.referred_on,
                      "consent_on": payload.consent_on, "exhibits": [s["label"] for s in shared]}, user)
        return next(r for r in _load(db, case_id) if r["id"] == rid)


def _open_referral(db, case_id, referral_id):
    row = db.execute("SELECT * FROM case_counsel_referrals WHERE id=? AND case_id=?", (referral_id, case_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Counsel referral not found")
    if row["withdrawn_at"]:
        raise HTTPException(status_code=409, detail="This referral is withdrawn")
    return dict(row)


@router.post("/{case_id}/counsel-referrals/{referral_id}/updates", status_code=201)
def add_update(case_id: str, referral_id: str, payload: UpdateIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    when = _real_past_date(payload.occurred_on, "Update date")
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        referral = _open_referral(db, case_id, referral_id)
        if when < date.fromisoformat(referral["referred_on"]):
            raise HTTPException(status_code=422, detail="An update cannot be dated before the referral")
        existing = [dict(u) for u in db.execute("SELECT * FROM case_counsel_updates WHERE referral_id=?", (referral_id,))]
        if not counsel_state(referral, existing, date.today())["open"]:
            raise HTTPException(status_code=409, detail="This referral is closed; record a new referral if counsel is instructed again")
        if len(existing) >= MAX_UPDATES:
            raise HTTPException(status_code=409, detail=f"A referral holds at most {MAX_UPDATES} updates")
        if payload.kind == "information_provided" and not any(u["kind"] == "information_requested" for u in existing):
            raise HTTPException(status_code=422, detail="Record counsel's request before the information provided")
        if payload.kind in ("advice_received", "action_filed") and not any(u["kind"] == "accepted" for u in existing):
            raise HTTPException(status_code=422, detail="Record that counsel accepted the instruction first")
        uid = str(uuid.uuid4())
        db.execute("INSERT INTO case_counsel_updates (id, referral_id, case_id, occurred_on, kind, summary, reference, created_by, created_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?)",
                   (uid, referral_id, case_id, payload.occurred_on, payload.kind, payload.summary.strip(), payload.reference.strip(),
                    user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "counsel_update_recorded", user["email"],
                     {"referral_id": referral_id, "update_id": uid, "kind": payload.kind, "occurred_on": payload.occurred_on}, user)
        return next(r for r in _load(db, case_id) if r["id"] == referral_id)


@router.post("/{case_id}/counsel-referrals/{referral_id}/retract")
def withdraw_referral(case_id: str, referral_id: str, payload: WithdrawIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        _open_referral(db, case_id, referral_id)
        db.execute("UPDATE case_counsel_referrals SET withdrawn_at=?, withdrawn_by=?, withdraw_reason=? WHERE id=?",
                   (datetime.now(timezone.utc).isoformat(), user["email"], payload.reason.strip(), referral_id))
        record_event(db, case_id, "counsel_referral_withdrawn", user["email"], {"referral_id": referral_id, "reason": payload.reason.strip()}, user)
        return next(r for r in _load(db, case_id) if r["id"] == referral_id)
