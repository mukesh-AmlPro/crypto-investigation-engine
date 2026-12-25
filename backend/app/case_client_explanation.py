"""A plain summary of a case for the client, sorted into confirmed, not confirmed and unknown (roadmap S9.14.04).

Fixed rules over what the case records, no AI. Confirmed: verified facts, losses checked against a transaction, exact matches on the
sanctions list. Not confirmed: estimated losses, automated and unverified findings, possible matches, the investigator's opinion. Unknown:
amounts that are missing or do not match the blockchain, incomplete payment trails, addresses without a match. Missing data is never worded
as a good result. Private notes, hypotheses and the case decision are left out; the investigator is told so, not the client. The draft starts
with a line that the server refuses to save, so a person has to work on the text first. Saved texts are versions and never change. Saving
sends nothing to anyone.
"""
import json
import re
import uuid
from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.case_management import ensure_case, record_event, utc_now
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case links and reports"])
MARK = "[DRAFT: read and correct this text, then delete this line]"
MARK_RE = re.compile(r"\[\s*draft\b", re.I)
MAX_LINES, MAX_TEXT = 25, 20000
REPORTING = re.compile(r"\b(STR|SAR|FIU(-IND)?|FINnet|tipping[ -]off)\b|suspicious (transaction|activity) report", re.I)
NOTE = "Built by fixed rules from what this case records (no AI). It is a draft: you are responsible for the text the client gets. Saving it here sends nothing."
HEADS = (("confirmed", "What is confirmed", "Nothing is confirmed yet."), ("not_confirmed", "What is estimated or reported, but not confirmed", "Nothing is recorded here."),
         ("unknown", "What we do not know", ""))
CLOSING = ("How to read this", ["A blockchain address is like an account number. It does not show who controls it.",
                                "A payment trail shows where money moved. It does not prove that somebody did something wrong.",
                                "This summary can change when new information arrives. It does not promise that money can be recovered."])


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_client_explanations (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, version INTEGER NOT NULL, text TEXT NOT NULL, basis_sha256 TEXT NOT NULL, created_by TEXT NOT NULL,
        created_at TEXT NOT NULL, UNIQUE(case_id, version))""")
    for op in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS case_client_explanations_no_{op.lower()} BEFORE {op} ON case_client_explanations
            BEGIN SELECT RAISE(ABORT, 'client explanations are append-only; save a new version'); END""")


def _line(text) -> str:
    return " ".join(str(text or "").split()).rstrip(".") + "."


def _s(count: int, one: str, more: str) -> str:
    return f"{count} {one if count == 1 else more}"


def sections(report: dict, losses: list[dict], checks: dict) -> dict[str, list[str]]:
    """The three lists of the draft. Pure function: report from case_report.build_report, active losses, latest on-chain check per loss."""
    from app.case_losses import reconcile
    yes, maybe, unknown = [], [], []
    f = report["findings"]
    yes += [_line(n["text"]) for n in f.get("Verified fact", [])]
    against = [e for e in losses if e["basis"] == "confirmed" and (checks.get(e["id"]) or {}).get("outcome") in ("inconsistent", "not_found")]
    for g in reconcile([e for e in losses if e not in against], [])["by_asset"]:
        where = f" on {g['network']}" if g["network"] else ""
        if g["confirmed"] != "0":
            yes.append(f"Loss of {g['confirmed']} {g['asset']}{where}. An investigator checked it against the recorded transactions.")
        if g["estimated"] != "0":
            maybe.append(f"Estimated loss of {g['estimated']} {g['asset']}{where}. No transaction in the case proves this amount.")
        if g["unknown_count"]:
            unknown.append(f"The amount of {_s(g['unknown_count'], 'reported loss', 'reported losses')} in {g['asset']}{where}.")
    if against:
        unknown.append(f"The true amount of {_s(len(against), 'loss', 'losses')}: the blockchain record we read does not match what was entered.")
    unmatched = 0
    for w in report["wallets"]:
        name, result = f"{w['address']} ({w['network']})", w["sanctions"]
        if result == "Confirmed sanctions address match":
            yes.append(f"The address {name} is on an official sanctions list.")
        elif result == "Potential match":
            maybe.append(f"The address {name} may be connected to a sanctions listing. This needs a check by a person.")
        elif result == "Historical exposure":
            maybe.append(f"The address {name} was on a sanctions list earlier. It is not on the list we have now.")
        elif result.startswith("Insufficient"):
            unknown.append(f"Whether the address {name} is on a sanctions list. It could not be checked.")
        else:
            unmatched += 1
    if unmatched:
        unknown.append(f"Whether {_s(unmatched, 'address in this case is', 'addresses in this case are')} safe. We found no exact match on the sanctions list, which does not show that an address is safe."
                       + (" Our copy of the list may also be out of date." if (report.get("sanctions_list") or {}).get("warning") else ""))
    maybe += ["Found by an automatic check, not confirmed by a person: " + _line(n["text"]) for n in f.get("Automated finding", [])]
    maybe += ["Reported by a source, not confirmed by us: " + _line(n["text"]) for n in f.get("Source-backed but unverified", [])]
    maybe += ["The investigator's opinion: " + _line(n["text"]) for n in f.get("Investigator conclusion", [])]
    trails = [i for i in report["investigations"] if not i.get("missing")]
    kinds = sorted({d["category"] for i in trails for d in i.get("destinations") or [] if d["category"]})
    if kinds:
        maybe.append("The saved payment trail reaches addresses that a source labels as: " + ", ".join(kinds) + ".")
    partial = [i for i in trails if (s := i.get("trace_summary") if isinstance(i.get("trace_summary"), dict) else {}).get("coverage_status") != "COMPLETE" or s.get("truncated")]
    if partial:
        unknown.append(f"The whole path of the money. {_s(len(partial), 'saved payment trail', 'saved payment trails')} may not cover the full history.")
    elif not trails:
        unknown.append("Where the money went. No payment trail is saved in this case.")
    if f.get("Hypothesis"):
        unknown.append("The answers to some questions that we are still checking.")
    unknown.append("Who controls the addresses, unless it is stated above as confirmed.")
    return {"confirmed": yes, "not_confirmed": maybe, "unknown": unknown}


def compose(case: dict, parts: dict[str, list[str]]) -> str:
    out = [MARK, "", f"Summary of case {case['id']}: {_line(case['title'])}", f"The case was opened on {str(case.get('created_at') or '')[:10]}."]
    for key, head, empty in HEADS:
        lines = parts[key]
        out += ["", head] + [f"- {x}" for x in lines[:MAX_LINES] or [empty]] + ([f"- {len(lines) - MAX_LINES} more in the case file."] if len(lines) > MAX_LINES else [])
    return "\n".join(out + ["", CLOSING[0]] + [f"- {x}" for x in CLOSING[1]])


def warnings_for(text: str) -> list[str]:
    from app.sensitive_scan import scan_text
    found = sorted({h["kind"] for h in scan_text(text)})
    return ([f"The text seems to contain: {', '.join(found)}. Remove what the client should not get."] if found else []) + (
        ["The text mentions a report to an authority. Telling a client about such a report can be forbidden by law. Ask your compliance officer."] if REPORTING.search(text) else [])


def build(db, case_id: str, user: dict) -> dict:
    from app.case_loss_verification import latest_by_entry
    from app.case_losses import ensure_schema as ensure_losses
    from app.case_report import build_report
    report = build_report(db, case_id, user)
    ensure_losses(db)
    losses = [dict(r) for r in db.execute("SELECT * FROM case_loss_entries WHERE case_id=? AND withdrawn_at IS NULL ORDER BY occurred_on, created_at", (case_id,))]
    parts = sections(report, losses, latest_by_entry(db, case_id))
    text, f = compose(report["case"], parts), report["findings"]
    left_out = [f"{_s(len(f[k]), one, more)} left out." for k, one, more in (("Analyst note", "private note was", "private notes were"), ("Hypothesis", "hypothesis was", "hypotheses were")) if f.get(k)]
    if report["final_decision"]["decision"]:
        left_out.append("The case decision was left out. Telling a client about a report to an authority can be forbidden by law.")
    if any(d["category"] for i in report["investigations"] for d in i.get("destinations") or []):
        left_out.append("Names of labelled services were left out; check the source's terms before you add one.")
    return {"draft": text, "parts": parts, "basis_sha256": sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest(), "left_out": left_out, "warnings": warnings_for(text)}


def _saved(db, case_id: str) -> list[dict]:
    return [dict(r) for r in db.execute("SELECT id, version, text, basis_sha256, created_by, created_at FROM case_client_explanations WHERE case_id=? ORDER BY version DESC", (case_id,))]


class ExplanationIn(BaseModel):
    model_config = {"extra": "forbid"}
    text: str = Field(min_length=40, max_length=MAX_TEXT)
    basis_sha256: str = Field(pattern="^[0-9a-f]{64}$")


@router.get("/{case_id}/client-explanation")
def get_explanation(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        d = build(db, case_id, user)
        saved = [{**{k: v for k, v in s.items() if k != "basis_sha256"}, "findings_changed_since": s["basis_sha256"] != d["basis_sha256"]} for s in _saved(db, case_id)]
    return {**d, "saved": saved, "note": NOTE}


@router.post("/{case_id}/client-explanation", status_code=201)
def save_explanation(case_id: str, payload: ExplanationIn, user=Depends(get_current_user)):
    text = payload.text.strip()
    if MARK_RE.search(text):
        raise HTTPException(status_code=422, detail="Read and correct the draft first, then delete its first line")
    if len(text) < 40:
        raise HTTPException(status_code=422, detail="The text is too short")
    with connect() as db:
        ensure_schema(db)
        if ensure_case(db, case_id, user)["status"] == "closed":
            raise HTTPException(status_code=409, detail="Closed cases must be reopened before editing")
        if build(db, case_id, user)["basis_sha256"] != payload.basis_sha256:
            raise HTTPException(status_code=409, detail="The findings of this case changed after this draft was made. Nothing was saved. Compare your text with a new draft first.")
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM case_client_explanations WHERE case_id=?", (case_id,)).fetchone()[0]
        eid = str(uuid.uuid4())
        db.execute("INSERT INTO case_client_explanations VALUES (?,?,?,?,?,?,?)", (eid, case_id, version, text, payload.basis_sha256, user["email"], utc_now()))
        record_event(db, case_id, "client_explanation_saved", user["email"], {"explanation_id": eid, "version": version, "characters": len(text)}, user)
        return {"version": version, "warnings": warnings_for(text), "saved": [{**{k: v for k, v in s.items() if k != "basis_sha256"}, "findings_changed_since": s["basis_sha256"] != payload.basis_sha256}
                                                                               for s in _saved(db, case_id)]}
