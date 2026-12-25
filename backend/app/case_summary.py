"""The summary that opens a case report, written by the investigator (roadmap S8.9).

A starting text with fixed headings is offered from what the case records: counts and facts, no opinion and no AI. The person writes the
summary; each saved text is a version that never changes, and the newest one goes into the report as the writer's words, with name and time.
It is part of the hashed content, so a changed summary changes the report's SHA-256. A case without one keeps the report it had.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.case_management import ensure_case, record_event, utc_now
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case links and reports"])
MAX_TEXT = 8000
GAP = "[write here]"
NOTE = "This text opens the case report as your own words. The rest of the report lists the records it rests on. Say what is not known, and do not state a guess as a fact."


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_report_summaries (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, version INTEGER NOT NULL, text TEXT NOT NULL, written_by TEXT NOT NULL, written_at TEXT NOT NULL, UNIQUE(case_id, version))""")
    for op in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS case_report_summaries_no_{op.lower()} BEFORE {op} ON case_report_summaries
            BEGIN SELECT RAISE(ABORT, 'report summaries are append-only; save a new version'); END""")


def latest(db, case_id: str) -> dict | None:
    """What the report shows; None when nobody wrote a summary, or when the newest version is empty (taken out)."""
    ensure_schema(db)
    row = db.execute("SELECT version, text, written_by, written_at FROM case_report_summaries WHERE case_id=? ORDER BY version DESC LIMIT 1", (case_id,)).fetchone()
    return dict(row) if row and row["text"] else None


def starting_text(report: dict) -> str:
    c, f = report["case"], report["findings"]
    listed = [w for w in report["wallets"] if w["sanctions"] == "Confirmed sanctions address match"]
    unchecked = sum(w["sanctions"].startswith("Insufficient") for w in report["wallets"])
    many = lambda n, one, more: f"{n} {one if n == 1 else more}"  # noqa: E731
    facts = [f"- {x['text']}" for x in f.get("Verified fact", [])[:10]]
    return "\n".join([
        "Purpose", f"- {c['title']}. Opened on {str(c['created_at'])[:10]}. {GAP}", "",
        "What was examined", f"- {many(len(report['wallets']), 'wallet', 'wallets')}, {many(len(report['transactions']), 'transaction', 'transactions')}, "
        f"{many(len(report['investigations']), 'saved investigation', 'saved investigations')} and {many(len(report['evidence_files']), 'evidence file', 'evidence files')}.", "",
        "Main findings", *(facts or [f"- No verified fact is recorded. {GAP}"]),
        *([f"- {many(len(listed), 'wallet is', 'wallets are')} on an official sanctions list."] if listed else []), "",
        "What is not known", *([f"- {many(unchecked, 'wallet', 'wallets')} could not be checked against a sanctions list."] if unchecked else []),
        "- A blockchain address does not show who controls it.", f"- {GAP}", "", "Next steps", f"- {GAP}"])


class SummaryIn(BaseModel):
    model_config = {"extra": "forbid"}
    text: str = Field(max_length=MAX_TEXT)


@router.get("/{case_id}/report-summary")
def get_summary(case_id: str, user=Depends(get_current_user)):
    from app.case_report import build_report
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        ensure_schema(db)
        versions = [dict(r) for r in db.execute("SELECT version, text, written_by, written_at FROM case_report_summaries WHERE case_id=? ORDER BY version DESC LIMIT 50", (case_id,))]
        return {"current": latest(db, case_id), "versions": versions, "starting_text": starting_text(build_report(db, case_id, user)), "note": NOTE, "gap": GAP, "max_length": MAX_TEXT}


@router.post("/{case_id}/report-summary", status_code=201)
def save_summary(case_id: str, payload: SummaryIn, user=Depends(get_current_user)):
    text = "".join(ch for ch in payload.text.replace("\r\n", "\n") if ch.isprintable() or ch == "\n").strip()
    if GAP in text:
        raise HTTPException(status_code=422, detail=f'Replace or delete every "{GAP}" first')
    if text and len(text) < 20:
        raise HTTPException(status_code=422, detail="Write at least 20 characters, or save an empty text to take the summary out of the report")
    with connect() as db:
        ensure_schema(db)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        if ensure_case(db, case_id, user)["status"] == "closed":
            raise HTTPException(status_code=409, detail="Closed cases must be reopened before editing")
        row = db.execute("SELECT version, text FROM case_report_summaries WHERE case_id=? ORDER BY version DESC LIMIT 1", (case_id,)).fetchone()
        if (row["text"] if row else "") == text:
            raise HTTPException(status_code=409, detail="This text is already saved")
        version = (row["version"] if row else 0) + 1
        db.execute("INSERT INTO case_report_summaries VALUES (?,?,?,?,?,?)", (str(uuid.uuid4()), case_id, version, text, user["email"], utc_now()))
        record_event(db, case_id, "report_summary_saved", user["email"], {"version": version, "characters": len(text)}, user)
        return {"current": latest(db, case_id)}
