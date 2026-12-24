"""Case triage: how urgent a case is and what to do first (roadmap S8.19.02).

AMLPro reads what the case already holds (the client intake and its checks, the scope record, linked wallets and
transactions, the loss schedule and its on-chain verifications, preservation request drafts) and lists:

- signals: counts and dates taken from those records, each with the record it came from;
- gaps: work the case still lacks before its findings can be relied on, in a fixed order;
- a rule-based suggestion for priority and first route, with every rule that fired written out.

The suggestion is a lead, not a decision: the case team records its own triage decision (priority, route and reason).
Each decision is a numbered version that cannot be edited or deleted, keeps the suggestion that was shown next to it so
overrides stay visible, and can set the case priority. Nothing is sent to anyone and nothing on-chain is changed.

Rules for the suggestion (documented here and returned with every answer):

- days since the last payment come from the intake's last payment date, else from the latest loss schedule entry;
- 7 days or fewer, with at least one linked transaction or loss entry: priority critical, because exchanges and other
  services keep some records and balances only for a limited time;
- 30 days or fewer: priority high; older or unknown: medium (a case is never suggested low automatically);
- route need_more_information when there is no intake, or neither a linked transaction nor a loss entry; else
  preservation_first when the case is time-sensitive (30 days or fewer); else investigate.
"""
import hashlib
import json
import sqlite3
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

PRIORITIES = ("low", "medium", "high", "critical")
ROUTES = ("need_more_information", "preservation_first", "investigate", "refer_to_authority", "monitor_only",
          "decline_out_of_scope")
URGENT_DAYS = 7
RECENT_DAYS = 30
MAX_DECISIONS = 100
GAP_TEXT = {
    "no_intake": "No client intake recorded",
    "intake_follow_up": "Client intake has follow-up questions",
    "no_scope": "No investigation scope recorded",
    "no_loss_entries": "No loss schedule entries",
    "no_linked_transactions": "No transactions linked to the case",
    "confirmed_losses_not_checked": "Confirmed loss entries with a transaction hash not yet checked on-chain",
    "inconsistent_verifications": "On-chain checks that did not match the loss entry",
    "time_sensitive_no_preservation": "Recent payments but no preservation request drafted",
}
RULES = (f"Days since the last payment: intake last payment date, else latest loss entry. {URGENT_DAYS} days or fewer with "
         f"a linked transaction or loss entry: critical. {RECENT_DAYS} days or fewer: high. Older or unknown: medium. "
         "Route: need more information without an intake or without any transaction or loss entry; preservation first "
         f"when {RECENT_DAYS} days or fewer; else investigate.")
NOTE = ("Triage is the case team's decision. AMLPro's suggestion is rule-based, built only from records the case holds, and "
        "is a lead, not a finding about anyone. Nothing is sent to any service or authority.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_triage_decisions (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, version INTEGER NOT NULL, priority TEXT NOT NULL,
        route TEXT NOT NULL, reason TEXT NOT NULL, suggested_priority TEXT NOT NULL, suggested_route TEXT NOT NULL,
        signals TEXT NOT NULL, signals_sha256 TEXT NOT NULL, applied_to_case INTEGER NOT NULL DEFAULT 0,
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(case_id, version))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_triage_decisions_no_edit BEFORE UPDATE ON case_triage_decisions
        BEGIN SELECT RAISE(ABORT, 'triage decisions cannot be edited; record a new decision instead'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_triage_decisions_no_delete BEFORE DELETE ON case_triage_decisions
        BEGIN SELECT RAISE(ABORT, 'triage decisions cannot be deleted'); END""")


class DecisionIn(BaseModel):
    model_config = {"extra": "forbid"}
    priority: str = Field(pattern="^(" + "|".join(PRIORITIES) + ")$")
    route: str = Field(pattern="^(" + "|".join(ROUTES) + ")$")
    reason: str = Field(min_length=10, max_length=1000)
    apply_to_case: bool = True


def assess(today: date, intake: dict | None, intake_checks: dict | None, scope_recorded: bool, links: list[dict],
           losses: list[dict], verifications: list[dict], preservation_drafts: int) -> dict:
    """Signals, gaps and the rule-based suggestion for one case. Pure function; nothing is changed."""
    wallets = sum(1 for l in links if l["kind"] == "wallet")
    transactions = sum(1 for l in links if l["kind"] == "transaction")
    basis = {b: sum(1 for e in losses if e["basis"] == b) for b in ("confirmed", "estimated", "unknown")}
    latest = {}  # loss entry id -> latest verification outcome
    for v in sorted(verifications, key=lambda v: v["created_at"]):
        latest[v["entry_id"]] = v["outcome"]
    unchecked = [e["id"] for e in losses if e["basis"] == "confirmed" and e.get("tx_hash") and e["id"] not in latest]
    inconsistent = sorted(i for i, o in latest.items() if o == "inconsistent" and any(e["id"] == i for e in losses))

    last_payment, source = None, None
    if intake and intake.get("last_payment_on"):
        last_payment, source = intake["last_payment_on"], "client_intake"
    elif losses:
        last_payment, source = max(e["occurred_on"] for e in losses), "loss_schedule"
    days = (today - date.fromisoformat(last_payment)).days if last_payment else None
    time_sensitive = days is not None and days <= RECENT_DAYS

    gaps = []
    if not intake:
        gaps.append("no_intake")
    elif intake_checks and intake_checks.get("follow_up_needed"):
        gaps.append("intake_follow_up")
    if not scope_recorded:
        gaps.append("no_scope")
    if not losses:
        gaps.append("no_loss_entries")
    if not transactions:
        gaps.append("no_linked_transactions")
    if unchecked:
        gaps.append("confirmed_losses_not_checked")
    if inconsistent:
        gaps.append("inconsistent_verifications")
    if time_sensitive and not preservation_drafts:
        gaps.append("time_sensitive_no_preservation")

    reasons = []
    has_material = bool(transactions or losses)
    if days is None:
        priority = "medium"
        reasons.append("No payment date on record, so urgency cannot be judged: medium")
    elif days <= URGENT_DAYS and has_material:
        priority = "critical"
        reasons.append(f"Last payment {days} day(s) ago ({source.replace('_', ' ')}) with a linked transaction or loss entry")
    elif days <= RECENT_DAYS:
        priority = "high"
        reasons.append(f"Last payment {days} day(s) ago ({source.replace('_', ' ')}), within {RECENT_DAYS} days")
    else:
        priority = "medium"
        reasons.append(f"Last payment {days} day(s) ago ({source.replace('_', ' ')}), more than {RECENT_DAYS} days")
    if not intake or not has_material:
        route = "need_more_information"
        reasons.append("No client intake yet" if not intake else "No linked transaction and no loss entry yet")
    elif time_sensitive:
        route = "preservation_first"
        reasons.append("Recent payments: ask services to preserve records before deeper tracing")
    else:
        route = "investigate"
        reasons.append("Intake and transactions on record; payments are not recent")

    signals = {
        "intake_version": intake.get("version") if intake else None,
        "incident_type": intake.get("incident_type") if intake else None,
        "reported_elsewhere": intake.get("reported_elsewhere") if intake else None,
        "scope_recorded": scope_recorded,
        "last_payment_on": last_payment,
        "last_payment_source": source,
        "days_since_last_payment": days,
        "time_sensitive": time_sensitive,
        "linked_wallets": wallets,
        "linked_transactions": transactions,
        "loss_entries": basis,
        "confirmed_losses_not_checked": len(unchecked),
        "inconsistent_verifications": len(inconsistent),
        "preservation_drafts": preservation_drafts,
    }
    return {
        "signals": signals,
        "gaps": [{"code": g, "text": GAP_TEXT[g]} for g in gaps],
        "suggestion": {"priority": priority, "route": route, "reasons": reasons, "rules": RULES},
    }


def signals_hash(signals: dict) -> str:
    return hashlib.sha256(json.dumps(signals, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _rows(db, sql: str, case_id: str) -> list[dict]:
    try:
        return [dict(r) for r in db.execute(sql, (case_id,))]
    except sqlite3.OperationalError:  # table not created yet: that feature was never used on this database
        return []


def _assessment(db, case_id: str) -> dict:
    from app import case_client_intake
    intake = case_client_intake._load(db, case_id) if _rows(
        db, "SELECT 1 FROM case_client_intake_versions WHERE case_id=? LIMIT 1", case_id) else None
    links = _rows(db, "SELECT kind, network FROM case_links WHERE case_id=? AND kind IN ('wallet','transaction')", case_id)
    losses = _rows(db, "SELECT id, occurred_on, basis, tx_hash FROM case_loss_entries WHERE case_id=? AND withdrawn_at IS NULL",
                   case_id)
    verifications = _rows(db, "SELECT entry_id, outcome, created_at FROM case_loss_verifications WHERE case_id=?", case_id)
    scope = bool(_rows(db, "SELECT 1 FROM case_scope_versions WHERE case_id=? LIMIT 1", case_id))
    drafts = len(_rows(db, "SELECT id FROM case_preservation_packets WHERE case_id=?", case_id))
    return assess(date.today(), intake["current"] if intake else None, intake["checks"] if intake else None, scope, links,
                  losses, verifications, drafts)


def _decisions(db, case_id: str) -> list[dict]:
    out = []
    for r in db.execute("SELECT * FROM case_triage_decisions WHERE case_id=? ORDER BY version DESC", (case_id,)):
        d = dict(r)
        d["signals"] = json.loads(d["signals"])
        d["applied_to_case"] = bool(d["applied_to_case"])
        d["overrode_suggestion"] = (d["priority"], d["route"]) != (d["suggested_priority"], d["suggested_route"])
        out.append(d)
    return out


def _load(db, case_id: str, case_row) -> dict:
    decisions = _decisions(db, case_id)
    return {**_assessment(db, case_id), "case_priority": case_row["priority"], "current": decisions[0] if decisions else None,
            "decisions": decisions, "note": NOTE, "options": {"priorities": list(PRIORITIES), "routes": list(ROUTES)}}


@router.get("/{case_id}/triage")
def get_triage(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        row = ensure_case(db, case_id, user, allow_reviewer=True)
        return _load(db, case_id, row)


@router.post("/{case_id}/triage", status_code=201)
def record_triage(case_id: str, payload: DecisionIn, user=Depends(get_current_user)):
    from app.case_client_intake import refuse_sensitive
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        row = ensure_case(db, case_id, user)  # access first, so outsiders learn nothing from validation errors
        reason = " ".join(payload.reason.split())
        if len(reason) < 10:
            raise HTTPException(status_code=422, detail="Say why (at least 10 characters)")
        refuse_sensitive({"reason": reason})
        last = db.execute("SELECT version FROM case_triage_decisions WHERE case_id=? ORDER BY version DESC LIMIT 1",
                          (case_id,)).fetchone()
        if last and last["version"] >= MAX_DECISIONS:
            raise HTTPException(status_code=409, detail=f"A case holds at most {MAX_DECISIONS} triage decisions")
        a = _assessment(db, case_id)
        version = (last["version"] if last else 0) + 1
        now = datetime.now(timezone.utc).isoformat()
        did = str(uuid.uuid4())
        applied = payload.apply_to_case and row["priority"] != payload.priority
        db.execute("INSERT INTO case_triage_decisions (id, case_id, version, priority, route, reason, suggested_priority, "
                   "suggested_route, signals, signals_sha256, applied_to_case, created_by, created_at) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (did, case_id, version, payload.priority, payload.route, reason, a["suggestion"]["priority"],
                    a["suggestion"]["route"], json.dumps(a["signals"], sort_keys=True), signals_hash(a["signals"]),
                    int(applied), user["email"], now))
        if applied:
            db.execute("UPDATE cases SET priority=?, updated_at=? WHERE id=?", (payload.priority, now, case_id))
        record_event(db, case_id, "triage_recorded", user["email"],
                     {"version": version, "decision_id": did, "priority": payload.priority, "route": payload.route,
                      "suggested_priority": a["suggestion"]["priority"], "suggested_route": a["suggestion"]["route"],
                      "case_priority_changed_from": row["priority"] if applied else None}, user)
        return _load(db, case_id, db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone())
