"""Structured client intake record for a case (roadmap S8.19.01).

When a client (a victim, a family member, a company or a law firm acting for them) brings a loss to the case team, the
team records the intake in a fixed structure: the kind of incident, who reported it and on what authority the team acts,
how the first contact happened, the dates of first contact, first and last payment and discovery, how the client paid,
which networks the client mentioned, where the loss was already reported, and the client's account in their own words.

Each save is a new numbered version (V1, V2, ...); versions cannot be edited or deleted, and from V2 the team states why
the intake changed. The record holds no person identifiers: text containing names is not detectable, but e-mail
addresses, phone numbers, identity and card numbers, wallet secrets (seed phrases, private keys) and credentials are
refused so they stay in the team's own client file. Everything in the record is what the client said: it is not
verified by AMLPro and is not a finding.

AMLPro then compares the intake with what the case holds, without changing anything: loss schedule entries dated outside
the reported payment period, wallets, transactions and loss entries on networks the client did not mention, payments
reported after the date the client discovered the loss, and intake details still missing. These are prompts for
follow-up questions to the client, not conclusions.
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
from app.sensitive_scan import scan_text

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

INCIDENTS = ("investment_scam", "romance_investment_scam", "impersonation", "phishing_or_wallet_drainer", "account_takeover",
             "fake_exchange_or_app", "recovery_scam", "extortion_or_ransomware", "theft_or_hack", "other")
REPORTERS = ("victim", "family_member", "legal_representative", "company", "law_firm", "other")
AUTHORITY = ("client_instruction", "power_of_attorney", "company_authorisation", "authority_request", "other")
CHANNELS = ("social_media", "messaging_app", "dating_app", "email", "phone_or_sms", "search_or_advert", "website",
            "in_person", "unknown")
PAYMENT_METHODS = ("own_wallet_transfer", "exchange_withdrawal", "crypto_atm", "bank_transfer_to_seller", "card_purchase",
                   "peer_to_peer_trade", "other")
REPORTED = ("yes", "no", "unknown")
REPORT_BODIES = ("police", "national_cybercrime_portal", "exchange", "bank", "regulator", "other")
FIELDS = ("incident_type", "reported_by", "authority_basis", "authority_note", "client_reference", "first_contact_channel",
          "first_contact_on", "first_payment_on", "last_payment_on", "discovered_on", "payment_methods", "networks_mentioned",
          "reported_elsewhere", "prior_reports", "narrative")
TEXT_FIELDS = ("authority_note", "client_reference", "narrative")
DATE_FIELDS = ("first_contact_on", "first_payment_on", "last_payment_on", "discovered_on")
OPTIONAL_DETAILS = ("first_contact_on", "first_payment_on", "last_payment_on", "discovered_on", "networks_mentioned")
MAX_VERSIONS = 100
NOTE = ("Client intake as told to the case team: unverified, not a finding. The record holds no person identifiers; keep "
        "names and contact details in your own client file. Checks compare the intake with what the case holds and are "
        "prompts for follow-up questions to the client, not conclusions.")
DATE = r"^\d{4}-\d{2}-\d{2}$"


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_client_intake_versions (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, version INTEGER NOT NULL, record TEXT NOT NULL,
        change_reason TEXT NOT NULL DEFAULT '', content_sha256 TEXT NOT NULL, created_by TEXT NOT NULL,
        created_at TEXT NOT NULL, UNIQUE(case_id, version))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_client_intake_versions_no_edit BEFORE UPDATE ON case_client_intake_versions
        BEGIN SELECT RAISE(ABORT, 'intake records cannot be edited; save a new version instead'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS case_client_intake_versions_no_delete BEFORE DELETE ON case_client_intake_versions
        BEGIN SELECT RAISE(ABORT, 'intake records cannot be deleted'); END""")


def _enum(values):
    return "^(" + "|".join(values) + ")$"


class PriorReportIn(BaseModel):
    model_config = {"extra": "forbid"}
    body: str = Field(pattern=_enum(REPORT_BODIES))
    reference: str = Field(default="", max_length=80)
    reported_on: str | None = Field(default=None, pattern=DATE)


class IntakeIn(BaseModel):
    model_config = {"extra": "forbid"}
    incident_type: str = Field(pattern=_enum(INCIDENTS))
    reported_by: str = Field(pattern=_enum(REPORTERS))
    authority_basis: str = Field(pattern=_enum(AUTHORITY))
    authority_note: str = Field(default="", max_length=500)
    client_reference: str = Field(default="", max_length=60)
    first_contact_channel: str = Field(pattern=_enum(CHANNELS))
    first_contact_on: str | None = Field(default=None, pattern=DATE)
    first_payment_on: str | None = Field(default=None, pattern=DATE)
    last_payment_on: str | None = Field(default=None, pattern=DATE)
    discovered_on: str | None = Field(default=None, pattern=DATE)
    payment_methods: list[str] = Field(min_length=1, max_length=len(PAYMENT_METHODS))
    networks_mentioned: list[str] = Field(default_factory=list, max_length=40)
    reported_elsewhere: str = Field(pattern=_enum(REPORTED))
    prior_reports: list[PriorReportIn] = Field(default_factory=list, max_length=10)
    narrative: str = Field(min_length=20, max_length=5000)
    change_reason: str = Field(default="", max_length=1000)


def _date(value: str | None, label: str) -> date | None:
    if value is None:
        return None
    try:
        when = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"{label} must be a real date")
    if when > date.today():
        raise HTTPException(status_code=422, detail=f"{label} cannot be in the future")
    return when


def refuse_sensitive(texts: dict[str, str]) -> None:
    """Raise 422 naming the field and kind of data (never the value) when intake text holds secrets or identifiers."""
    for field, text in texts.items():
        kinds = sorted({f["kind"] for f in scan_text(text)})
        if kinds:
            raise HTTPException(status_code=422, detail=(
                f"Remove {', '.join(kinds)} from {field.replace('_', ' ')}: the intake record holds no wallet secrets, "
                "credentials or person identifiers. Keep contact details in your own client file."))


def normalise(payload: IntakeIn) -> dict:
    """The intake as stored: trimmed, ordered and checked. Raises HTTPException(422) on a bad value."""
    from app.chains.registry import ORDER
    for n in payload.networks_mentioned:
        if n not in ORDER:
            raise HTTPException(status_code=422, detail=f"Unknown network: {n}")
    for m in payload.payment_methods:
        if m not in PAYMENT_METHODS:
            raise HTTPException(status_code=422, detail=f"Unknown payment method: {m}")
    dates = {f: _date(getattr(payload, f), f.replace("_", " ").capitalize()) for f in DATE_FIELDS}
    order = [d for d in (dates["first_contact_on"], dates["first_payment_on"], dates["last_payment_on"]) if d]
    if order != sorted(order):
        raise HTTPException(status_code=422, detail="Dates must run first contact, then first payment, then last payment")
    if dates["discovered_on"] and dates["first_payment_on"] and dates["discovered_on"] < dates["first_payment_on"]:
        raise HTTPException(status_code=422, detail="The loss cannot be discovered before the first payment")
    if payload.authority_basis == "other" and len(payload.authority_note.strip()) < 5:
        raise HTTPException(status_code=422, detail="Describe the authority to act (at least 5 characters)")
    reports = []
    for r in payload.prior_reports:
        _date(r.reported_on, "Report date")
        item = {"body": r.body, "reference": " ".join(r.reference.split()), "reported_on": r.reported_on}
        if item in reports:
            raise HTTPException(status_code=422, detail="Duplicate prior report")
        reports.append(item)
    if payload.reported_elsewhere == "yes" and not reports:
        raise HTTPException(status_code=422, detail="Add at least one prior report, or answer 'no' or 'unknown'")
    if payload.reported_elsewhere != "yes" and reports:
        raise HTTPException(status_code=422, detail="Prior reports are listed only when the client reported elsewhere")
    record = {
        "incident_type": payload.incident_type,
        "reported_by": payload.reported_by,
        "authority_basis": payload.authority_basis,
        "authority_note": payload.authority_note.strip(),
        "client_reference": payload.client_reference.strip(),
        "first_contact_channel": payload.first_contact_channel,
        **{f: getattr(payload, f) for f in DATE_FIELDS},
        "payment_methods": [m for m in PAYMENT_METHODS if m in payload.payment_methods],
        "networks_mentioned": [n for n in ORDER if n in payload.networks_mentioned],
        "reported_elsewhere": payload.reported_elsewhere,
        "prior_reports": reports,
        "narrative": payload.narrative.strip(),
    }
    refuse_sensitive({**{f: record[f] for f in TEXT_FIELDS},
                      **{f"prior report reference {i + 1}": r["reference"] for i, r in enumerate(reports)}})
    return record


def content_hash(record: dict) -> str:
    return hashlib.sha256(json.dumps({k: record[k] for k in FIELDS}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def changed_fields(before: dict | None, after: dict) -> list[str]:
    """Intake fields that differ between two versions, in a fixed order. Pure function."""
    if before is None:
        return []
    return [k for k in FIELDS if before.get(k) != after.get(k)]


def checks(intake: dict, links: list[dict], losses: list[dict]) -> dict:
    """Compare an intake with what the case holds. Pure function; nothing is changed."""
    first, last = intake.get("first_payment_on"), intake.get("last_payment_on")
    outside = []
    for e in losses:
        reasons = []
        if first and e["occurred_on"] < first:
            reasons.append("before_first_payment")
        if last and e["occurred_on"] > last:
            reasons.append("after_last_payment")
        if reasons:
            outside.append({"loss_id": e["id"], "occurred_on": e["occurred_on"], "asset": e["asset"], "reasons": reasons})
    mentioned = set(intake.get("networks_mentioned") or [])
    unmentioned = []
    if mentioned:
        seen = set()
        for kind, network in [(l["kind"], l["network"]) for l in links] + [("loss_entry", e.get("network") or "") for e in losses]:
            if network and network not in mentioned and (kind, network) not in seen:
                seen.add((kind, network))
                unmentioned.append({"kind": kind, "network": network})
    missing = [f for f in OPTIONAL_DETAILS if not intake.get(f)]
    if intake.get("reported_elsewhere") == "unknown":
        missing.append("reported_elsewhere")
    discovered = intake.get("discovered_on")
    return {
        "losses_outside_payment_period": outside,
        "networks_not_mentioned": unmentioned,
        "payments_after_discovery": bool(discovered and last and last > discovered),
        "no_loss_entries": not losses,
        "missing_details": missing,
        "follow_up_needed": bool(outside or unmentioned or missing or not losses),
    }


def _rows(db, sql: str, case_id: str) -> list[dict]:
    try:
        return [dict(r) for r in db.execute(sql, (case_id,))]
    except sqlite3.OperationalError:  # table not created yet: that feature was never used on this database
        return []


def _version(row) -> dict:
    out = {k: row[k] for k in ("id", "version", "change_reason", "content_sha256", "created_by", "created_at")}
    out.update(json.loads(row["record"]))
    return out


def _load(db, case_id: str) -> dict:
    from app.chains.registry import ORDER
    versions = [_version(r) for r in db.execute(
        "SELECT * FROM case_client_intake_versions WHERE case_id=? ORDER BY version", (case_id,))]
    previous = None
    for v in versions:
        v["changed"] = changed_fields(previous, v)
        previous = v
    current = versions[-1] if versions else None
    result = {"current": current, "versions": list(reversed(versions)), "note": NOTE, "checks": None,
              "options": {"incident_types": list(INCIDENTS), "reported_by": list(REPORTERS), "authority_basis": list(AUTHORITY),
                          "channels": list(CHANNELS), "payment_methods": list(PAYMENT_METHODS),
                          "report_bodies": list(REPORT_BODIES), "networks": list(ORDER)}}
    if current:
        links = _rows(db, "SELECT kind, network FROM case_links WHERE case_id=? AND kind IN ('wallet','transaction') "
                          "ORDER BY added_at", case_id)
        losses = _rows(db, "SELECT id, occurred_on, asset, network FROM case_loss_entries WHERE case_id=? AND withdrawn_at IS NULL "
                           "ORDER BY occurred_on", case_id)
        result["checks"] = checks(current, links, losses)
    return result


@router.get("/{case_id}/client-intake")
def get_client_intake(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        return _load(db, case_id)


@router.post("/{case_id}/client-intake", status_code=201)
def save_client_intake(case_id: str, payload: IntakeIn, user=Depends(get_current_user)):
    from app.case_management import ensure_case, record_event
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user)  # access first, so outsiders learn nothing from validation errors
        record = normalise(payload)
        digest = content_hash(record)
        reason = payload.change_reason.strip()
        last = db.execute("SELECT * FROM case_client_intake_versions WHERE case_id=? ORDER BY version DESC LIMIT 1",
                          (case_id,)).fetchone()
        if last is not None:
            if last["content_sha256"] == digest:
                raise HTTPException(status_code=409, detail="Nothing changed since the current intake version")
            if len(reason) < 5:
                raise HTTPException(status_code=422, detail="Say why the intake changed (at least 5 characters)")
            if last["version"] >= MAX_VERSIONS:
                raise HTTPException(status_code=409, detail=f"A case holds at most {MAX_VERSIONS} intake versions")
        refuse_sensitive({"change_reason": reason})
        version = (last["version"] if last else 0) + 1
        changed = changed_fields(_version(last) if last else None, record)
        vid = str(uuid.uuid4())
        db.execute("INSERT INTO case_client_intake_versions (id, case_id, version, record, change_reason, content_sha256, "
                   "created_by, created_at) VALUES (?,?,?,?,?,?,?,?)",
                   (vid, case_id, version, json.dumps(record, sort_keys=True), reason if last else "", digest,
                    user["email"], datetime.now(timezone.utc).isoformat()))
        record_event(db, case_id, "client_intake_saved", user["email"],
                     {"version": version, "intake_id": vid, "content_sha256": digest, "changed": changed,
                      "incident_type": record["incident_type"]}, user)
        return _load(db, case_id)
