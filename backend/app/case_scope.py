"""Investigation scope and engagement record for a case (roadmap S8.19.12).

The case team writes down what it was engaged to do: the kind of engagement, the questions the work must answer, the
networks and time period in scope, what is explicitly out of scope, the agreed deliverables and the limitations told to
the client. Each save is a new numbered version (V1, V2, ...); versions cannot be edited or deleted, and from V2 the
team states why the scope changed. The team can record the date the client acknowledged a version (the team's own
record; AMLPro does not contact the client or collect a signature).

AMLPro then compares the scope with what the case holds, without changing anything:

- wallets and transactions linked to the case on a network outside the scope;
- loss schedule entries dated outside the scope period or on a network outside the scope;
- for each agreed deliverable, whether the case holds a matching record yet (released report revision, loss schedule
  entry, exhibit, preservation packet draft, authority referral or referral document draft).

These are prompts for the team to widen the scope or explain the item; a missing record is not proof the work is undone,
and a present record is not proof the deliverable is complete or was sent.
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

ENGAGEMENTS = ("victim_recovery_support", "exchange_compliance_review", "law_enforcement_support", "litigation_support",
               "internal_review", "other")
DELIVERABLES = ("forensic_report", "loss_schedule", "exhibit_register", "preservation_packets", "authority_referral",
                "referral_documents")
# Deliverable -> (table, extra condition) holding the case's matching records.
DELIVERABLE_SOURCES = {
    "forensic_report": ("case_report_revisions", ""),
    "loss_schedule": ("case_loss_entries", "AND withdrawn_at IS NULL"),
    "exhibit_register": ("case_exhibits", "AND withdrawn_at IS NULL"),
    "preservation_packets": ("case_preservation_packets", ""),
    "authority_referral": ("case_authority_referrals", "AND withdrawn_at IS NULL"),
    "referral_documents": ("case_referral_documents", ""),
}
FIELDS = ("engagement", "client_reference", "questions", "networks", "period_from", "period_to", "in_scope", "out_of_scope",
          "deliverables", "limitations")
MAX_VERSIONS = 100
NOTE = ("Scope and engagement as recorded by the case team. Client acknowledgement dates are the team's record; AMLPro "
        "does not contact the client or collect signatures. Coverage checks compare the scope with what the case holds: "
        "an item outside the scope is a prompt to widen the scope or explain it, and a deliverable with a matching record "
        "is not proof it is complete or was sent.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_scope_versions (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, version INTEGER NOT NULL, engagement TEXT NOT NULL,
        client_reference TEXT NOT NULL DEFAULT '', questions TEXT NOT NULL, networks TEXT NOT NULL,
        period_from TEXT, period_to TEXT, in_scope TEXT NOT NULL, out_of_scope TEXT NOT NULL, deliverables TEXT NOT NULL,
        limitations TEXT NOT NULL, change_reason TEXT NOT NULL DEFAULT '', content_sha256 TEXT NOT NULL,
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(case_id, version))""")
    db.execute("""CREATE TABLE IF NOT EXISTS case_scope_acknowledgements (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, version_id TEXT NOT NULL UNIQUE, acknowledged_on TEXT NOT NULL,
        method TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', recorded_by TEXT NOT NULL, recorded_at TEXT NOT NULL)""")
    for table in ("case_scope_versions", "case_scope_acknowledgements"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_edit BEFORE UPDATE ON {table}
            BEGIN SELECT RAISE(ABORT, 'scope records cannot be edited; save a new version instead'); END""")
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_delete BEFORE DELETE ON {table}
            BEGIN SELECT RAISE(ABORT, 'scope records cannot be deleted'); END""")


class ScopeIn(BaseModel):
    model_config = {"extra": "forbid"}
    engagement: str = Field(pattern="^(" + "|".join(ENGAGEMENTS) + ")$")
    client_reference: str = Field(default="", max_length=120)
    questions: list[str] = Field(min_length=1, max_length=15)
    networks: list[str] = Field(min_length=1, max_length=40)
    period_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    period_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    in_scope: list[str] = Field(default_factory=list, max_length=20)
    out_of_scope: list[str] = Field(default_factory=list, max_length=20)
    deliverables: list[str] = Field(min_length=1, max_length=len(DELIVERABLES))
    limitations: str = Field(min_length=10, max_length=3000)
    change_reason: str = Field(default="", max_length=1000)


class AckIn(BaseModel):
    model_config = {"extra": "forbid"}
    acknowledged_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    method: str = Field(pattern="^(signed_engagement_letter|email|meeting|other)$")
    note: str = Field(default="", max_length=500)


def _date(value: str | None, label: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"{label} must be a real date")


def _clean_lines(items: list[str], label: str, lo: int, hi: int) -> list[str]:
    out = []
    for item in items:
        text = " ".join(item.split())
        if not lo <= len(text) <= hi:
            raise HTTPException(status_code=422, detail=f"Each {label} must be {lo}-{hi} characters")
        if text.lower() in (o.lower() for o in out):
            raise HTTPException(status_code=422, detail=f"Duplicate {label}: {text}")
        out.append(text)
    return out


def normalise(payload: ScopeIn) -> dict:
    """The scope as stored: trimmed, de-duplicated and checked. Raises HTTPException(422) on a bad value."""
    from app.chains.registry import ORDER
    networks = []
    for n in payload.networks:
        if n not in ORDER:
            raise HTTPException(status_code=422, detail=f"Unknown network: {n}")
        if n not in networks:
            networks.append(n)
    deliverables = []
    for d in payload.deliverables:
        if d not in DELIVERABLES:
            raise HTTPException(status_code=422, detail=f"Unknown deliverable: {d}")
        if d not in deliverables:
            deliverables.append(d)
    start, end = _date(payload.period_from, "Period start"), _date(payload.period_to, "Period end")
    if start and end and end < start:
        raise HTTPException(status_code=422, detail="The scope period ends before it starts")
    return {
        "engagement": payload.engagement,
        "client_reference": payload.client_reference.strip(),
        "questions": _clean_lines(payload.questions, "question", 5, 300),
        "networks": [n for n in ORDER if n in networks],
        "period_from": payload.period_from,
        "period_to": payload.period_to,
        "in_scope": _clean_lines(payload.in_scope, "in-scope item", 3, 300),
        "out_of_scope": _clean_lines(payload.out_of_scope, "out-of-scope item", 3, 300),
        "deliverables": [d for d in DELIVERABLES if d in deliverables],
        "limitations": payload.limitations.strip(),
    }


def content_hash(scope: dict) -> str:
    return hashlib.sha256(json.dumps({k: scope[k] for k in FIELDS}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def changed_fields(before: dict | None, after: dict) -> list[str]:
    """Scope fields that differ between two versions, in a fixed order. Pure function."""
    if before is None:
        return []
    return [k for k in FIELDS if before.get(k) != after.get(k)]


def coverage(scope: dict, links: list[dict], losses: list[dict], deliverable_counts: dict[str, int]) -> dict:
    """Compare a scope with what the case holds. Pure function; nothing is changed."""
    networks = set(scope["networks"])
    start, end = scope.get("period_from"), scope.get("period_to")
    links_outside = [{"kind": l["kind"], "network": l["network"], "reference": l["reference"]}
                     for l in links if l["network"] and l["network"] not in networks]
    unknown_network_links = sum(1 for l in links if not l["network"])
    losses_outside = []
    for e in losses:
        reasons = []
        if e.get("network") and e["network"] not in networks:
            reasons.append("network")
        if start and e["occurred_on"] < start:
            reasons.append("before_period")
        if end and e["occurred_on"] > end:
            reasons.append("after_period")
        if reasons:
            losses_outside.append({"loss_id": e["id"], "occurred_on": e["occurred_on"], "asset": e["asset"],
                                   "network": e.get("network") or "", "reasons": reasons})
    deliverables = [{"deliverable": d, "records": int(deliverable_counts.get(d, 0)),
                     "status": "record_present" if deliverable_counts.get(d, 0) else "no_record_yet"}
                    for d in scope["deliverables"]]
    return {"links_outside_scope": links_outside, "links_without_network": unknown_network_links,
            "losses_outside_scope": losses_outside, "deliverables": deliverables,
            "within_scope": not links_outside and not losses_outside}


def _row_scope(row) -> dict:
    out = dict(row)
    for k in ("questions", "networks", "in_scope", "out_of_scope", "deliverables"):
        out[k] = json.loads(out[k])
    return out


def _count(db, table: str, extra: str, case_id: str) -> int:
    try:
        return db.execute(f"SELECT COUNT(*) FROM {table} WHERE case_id=? {extra}", (case_id,)).fetchone()[0]
    except sqlite3.OperationalError:  # table not created yet: that feature was never used on this database
        return 0


def _rows(db, sql: str, case_id: str) -> list[dict]:
    try:
        return [dict(r) for r in db.execute(sql, (case_id,))]
    except sqlite3.OperationalError:
        return []


def _load(db, case_id: str) -> dict:
    versions = [_row_scope(r) for r in db.execute(
        "SELECT * FROM case_scope_versions WHERE case_id=? ORDER BY version", (case_id,))]
    acks = {r["version_id"]: dict(r) for r in db.execute(
        "SELECT * FROM case_scope_acknowledgements WHERE case_id=?", (case_id,))}
    previous = None
    for v in versions:
        v["changed"] = changed_fields(previous, v)
        v["acknowledgement"] = acks.get(v["id"])
        previous = v
    from app.chains.registry import ORDER
    current = versions[-1] if versions else None
    result = {"networks_available": list(ORDER), "current": current, "versions": list(reversed(versions)), "engagements": list(ENGAGEMENTS),
              "deliverable_kinds": list(DELIVERABLES), "note": NOTE, "coverage": None}
    if current:
        links = _rows(db, "SELECT kind, network, reference FROM case_links WHERE case_id=? AND kind IN ('wallet','transaction') "
                          "ORDER BY added_at", case_id)
        losses = _rows(db, "SELECT id, occurred_on, asset, network FROM case_loss_entries WHERE case_id=? AND withdrawn_at IS NULL "
                           "ORDER BY occurred_on", case_id)
        counts = {d: _count(db, t, extra, case_id) for d, (t, extra) in DELIVERABLE_SOURCES.items()}
        result["coverage"] = coverage(current, links, losses, counts)
        result["current_acknowledged"] = current["acknowledgement"] is not None
    return result


@router.get("/{case_id}/scope")
def get_scope(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        return _load(db, case_id)


@router.post("/{case_id}/scope", status_code=201)
def save_scope(case_id: str, payload: ScopeIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    scope = normalise(payload)
    digest = content_hash(scope)
    reason = payload.change_reason.strip()
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        last = db.execute("SELECT * FROM case_scope_versions WHERE case_id=? ORDER BY version DESC LIMIT 1", (case_id,)).fetchone()
        if last is not None:
            if last["content_sha256"] == digest:
                raise HTTPException(status_code=409, detail="Nothing changed since the current scope version")
            if len(reason) < 5:
                raise HTTPException(status_code=422, detail="Say why the scope changed (at least 5 characters)")
            if last["version"] >= MAX_VERSIONS:
                raise HTTPException(status_code=409, detail=f"A case holds at most {MAX_VERSIONS} scope versions")
        version = (last["version"] if last else 0) + 1
        changed = changed_fields(_row_scope(last) if last else None, scope)
        vid = str(uuid.uuid4())
        db.execute("INSERT INTO case_scope_versions (id, case_id, version, engagement, client_reference, questions, networks, "
                   "period_from, period_to, in_scope, out_of_scope, deliverables, limitations, change_reason, content_sha256, "
                   "created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (vid, case_id, version, scope["engagement"], scope["client_reference"], json.dumps(scope["questions"]),
                    json.dumps(scope["networks"]), scope["period_from"], scope["period_to"], json.dumps(scope["in_scope"]),
                    json.dumps(scope["out_of_scope"]), json.dumps(scope["deliverables"]), scope["limitations"],
                    reason if last else "", digest, user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "scope_version_saved", user["email"],
                     {"version": version, "scope_id": vid, "content_sha256": digest, "changed": changed}, user)
        return _load(db, case_id)


@router.post("/{case_id}/scope/{version_id}/acknowledgement", status_code=201)
def acknowledge_scope(case_id: str, version_id: str, payload: AckIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    when = _date(payload.acknowledged_on, "Acknowledgement date")
    if when > date.today():
        raise HTTPException(status_code=422, detail="Acknowledgement date cannot be in the future")
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)
        row = db.execute("SELECT * FROM case_scope_versions WHERE id=? AND case_id=?", (version_id, case_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Scope version not found")
        if db.execute("SELECT 1 FROM case_scope_acknowledgements WHERE version_id=?", (version_id,)).fetchone():
            raise HTTPException(status_code=409, detail="This version's acknowledgement is already recorded")
        db.execute("INSERT INTO case_scope_acknowledgements (id, case_id, version_id, acknowledged_on, method, note, recorded_by, "
                   "recorded_at) VALUES (?,?,?,?,?,?,?,?)",
                   (str(uuid.uuid4()), case_id, version_id, payload.acknowledged_on, payload.method, payload.note.strip(),
                    user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "scope_acknowledgement_recorded", user["email"],
                     {"version": row["version"], "scope_id": version_id, "acknowledged_on": payload.acknowledged_on,
                      "method": payload.method}, user)
        return _load(db, case_id)
