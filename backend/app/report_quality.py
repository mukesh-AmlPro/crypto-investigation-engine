"""Guided workflow and report quality review (roadmap S9.14).

A fixed, explainable checklist (no AI) run on one case before its report is shared: is there a subject and linked
evidence, are stored files intact, are investigator conclusions backed by facts, is a decision recorded and signed
off, are hypotheses still open, is the sanctions list fresh, does analyst text contain secrets or personal
identifiers, are deadlines overdue. Each check returns pass / warn / fail with a plain next action. It never changes
the case and never blocks export: it is a review aid for the investigator and reviewer.
"""
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])


def _table(db, name) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None


def review(db, case) -> list[dict]:
    cid = case["id"]
    checks = []

    def add(key, status, text, action=""):
        checks.append({"check": key, "status": status, "finding": text, "next_action": action})

    add("subject", "pass" if case["subject_address"] else "warn",
        "Subject address recorded" if case["subject_address"] else "No subject address on the case",
        "" if case["subject_address"] else "Add the address or transaction the case is about")
    notes = db.execute("SELECT * FROM case_notes WHERE case_id=?", (cid,)).fetchall() if _table(db, "case_notes") else []
    evidence = db.execute("SELECT COUNT(*) FROM case_evidence WHERE case_id=?", (cid,)).fetchone()[0] if _table(db, "case_evidence") else 0
    add("evidence", "pass" if evidence else "fail", f"{evidence} evidence item(s) linked",
        "" if evidence else "Link at least one evidence item (file, transaction or source) before sharing a report")
    if _table(db, "evidence_files"):
        bad = db.execute("SELECT COUNT(*) FROM evidence_files WHERE case_id=? AND deleted_at IS NULL AND "
                         "coalesce(last_verification_result,'intact')<>'intact'", (cid,)).fetchone()[0]
        add("file_integrity", "fail" if bad else "pass", f"{bad} stored file(s) failed their last integrity check" if bad
            else "All stored files passed their last integrity check", "Re-verify the files; replace or explain any mismatch" if bad else "")
    kinds = [n["kind"] for n in notes] if notes and "kind" in notes[0].keys() else []
    conclusions, facts = kinds.count("conclusion"), kinds.count("fact")
    if conclusions and not facts:
        add("conclusions_backed", "warn", f"{conclusions} conclusion note(s) but no note marked as a verified fact",
            "Record the verified facts each conclusion rests on, or mark the conclusion as a hypothesis")
    else:
        add("conclusions_backed", "pass", "Conclusions are accompanied by verified-fact notes" if conclusions else "No conclusions recorded yet")
    if _table(db, "case_decisions"):
        dec = db.execute("SELECT d.id, r.outcome FROM case_decisions d LEFT JOIN case_decision_reviews r ON r.decision_id=d.id "
                         "WHERE d.case_id=? ORDER BY d.rowid DESC LIMIT 1", (cid,)).fetchone() if _table(db, "case_decision_reviews") else None
        if dec is None:
            add("decision", "warn", "No decision recorded", "Record the case decision with its rationale")
        elif case["reviewer_user_id"] and dec["outcome"] != "approved":
            add("decision", "warn", "Current decision is not yet approved by the designated reviewer", "Ask the reviewer to sign off")
        else:
            add("decision", "pass", "Decision recorded" + (" and approved by the reviewer" if case["reviewer_user_id"] else ""))
    if _table(db, "case_hypothesis_versions"):
        open_h = db.execute("""SELECT COUNT(*) FROM case_hypothesis_versions v WHERE case_id=? AND version=(SELECT MAX(version)
                               FROM case_hypothesis_versions x WHERE x.hypothesis_id=v.hypothesis_id) AND status='open'""", (cid,)).fetchone()[0]
        add("hypotheses", "warn" if open_h else "pass", f"{open_h} hypothesis(es) still open" if open_h else "No open hypotheses",
            "Resolve or state in the report that these remain open" if open_h else "")
    from app.intel import sanctions
    snap = sanctions.snapshot_state(db)
    add("sanctions_list", "warn" if snap["stale"] else "pass",
        "Sanctions list older than 7 days or never loaded" if snap["stale"] else "Sanctions list is current",
        "Update the sanctions list before relying on screening results" if snap["stale"] else "")
    from app.sensitive_scan import scan_text
    findings = [f for n in notes for f in scan_text(n["body"])]
    high = sum(1 for f in findings if f["severity"] == "high")
    add("sensitive_text", "fail" if high else ("warn" if findings else "pass"),
        f"{len(findings)} possible secret or personal identifier(s) in notes ({high} high severity)" if findings else "No secrets or personal identifiers found in notes",
        "Remove or redact them before export" if findings else "")
    if _table(db, "case_tasks"):
        overdue = db.execute("SELECT COUNT(*) FROM case_tasks WHERE case_id=? AND status='open' AND due_date IS NOT NULL AND due_date<?",
                             (cid, date.today().isoformat())).fetchone()[0]
        add("deadlines", "warn" if overdue else "pass", f"{overdue} overdue task(s) or legal deadline(s)" if overdue else "No overdue tasks",
            "Complete or re-date overdue items" if overdue else "")
    return checks


@router.get("/{case_id}/quality-review")
def quality_review(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        case = ensure_case(db, case_id, user, allow_reviewer=True)
        checks = review(db, case)
    worst = "fail" if any(c["status"] == "fail" for c in checks) else ("warn" if any(c["status"] == "warn" for c in checks) else "pass")
    return {"case_id": case_id, "overall": worst, "checks": checks, "checked_at": datetime.now(timezone.utc).isoformat(),
            "note": "Fixed checklist, no AI. A review aid: it does not change the case or block export."}
