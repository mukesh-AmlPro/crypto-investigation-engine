"""Case report revisions (roadmap S8.19.10).

Each time the case owner (or a Super Admin) releases a reviewed case report as an external PDF, the release is kept as
a numbered revision: R1, R2, ... Numbers are never reused or deleted. A revision records the report ID, its content
SHA-256, the SHA-256 of the revision it supersedes, who released it and when, and a SHA-256 for each report section,
so the register can say which sections changed between two releases without keeping a copy of the report.

From R2 on, the person releasing must say in their own words what changed. When no section changed except that earlier
release events were added to the case timeline, the release is recorded as a re-issue of the same content and needs no
summary. The register describes what was released; it does not check that the change summary is accurate, and it does
not send the report to anyone.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

MAX_SUMMARY = 1000
# Readable names for the hashed sections of a case report (case_report.build_report).
SECTIONS = {
    "executive_summary": "Summary by the investigator",
    "case": "Case details", "investigator": "Investigator", "final_decision": "Final decision",
    "decision_history": "Decision history", "wallets": "Wallets and screening", "sanctions_list": "Sanctions list version",
    "transactions": "Transactions", "investigations": "Fund-flow findings and graph snapshots", "findings": "Findings",
    "evidence_references": "Evidence references", "evidence_files": "Evidence files", "assistant_reviews": "Assistant reviews",
    "timeline": "Case timeline", "sanctions_dataset": "Sanctions dataset date", "redaction": "Values blacked out in the copy", "limitations": "Limitations",
}
# Timeline events that record the report itself rather than the investigation.
REPORT_EVENTS = ("report_generated", "report_release_authorized")
NOTE = ("Released revisions of this case report, newest first. Section changes are found by comparing a SHA-256 of each "
        "section; the register keeps no copy of the report. Change summaries are written by the person who released "
        "the revision and are not checked by AMLPro. Releasing records a revision; it does not send the report to anyone.")


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_report_revisions (
        id TEXT PRIMARY KEY, case_id TEXT NOT NULL, revision INTEGER NOT NULL, report_id TEXT NOT NULL,
        content_sha256 TEXT NOT NULL, supersedes_sha256 TEXT, section_hashes_json TEXT NOT NULL,
        changed_sections_json TEXT NOT NULL, reissue INTEGER NOT NULL DEFAULT 0, change_summary TEXT NOT NULL DEFAULT '',
        released_by TEXT NOT NULL, released_at TEXT NOT NULL, UNIQUE(case_id, revision))""")


def section_hashes(report: dict) -> dict:
    """SHA-256 of each hashed report section. The timeline is compared without report events, so a release does not by
    itself make the next release look changed. Pure function."""
    from app.intel.reports import canonical_hash
    from app.report_signing import content_hash_input
    body = content_hash_input(report)
    out = {}
    for key, value in body.items():
        if key == "timeline" and isinstance(value, list):
            value = [e for e in value if not (isinstance(e, dict) and e.get("event_type") in REPORT_EVENTS)]
        out[key] = canonical_hash(value)
    return out


def changed_sections(previous: dict | None, current: dict) -> list[str]:
    """Section keys whose hash differs from the previous revision (none for the first release). Pure function."""
    if previous is None:
        return []
    return sorted(k for k in set(previous) | set(current) if previous.get(k) != current.get(k))


def label(number: int) -> str:
    return f"R{number}"


def _row(r) -> dict:
    import json
    d = dict(r)
    changed = json.loads(d.pop("changed_sections_json") or "[]")
    d.pop("section_hashes_json", None)
    d["label"] = label(d["revision"])
    d["reissue"] = bool(d["reissue"])
    d["changed_sections"] = [{"key": k, "name": SECTIONS.get(k, k)} for k in changed]
    return d


def record_revision(db, case_id: str, report: dict, user: dict, change_summary: str | None) -> dict:
    """Store the release of `report` as the next revision. Raises 422 when a summary is needed but missing."""
    import json
    from app.case_management import utc_now
    ensure_schema(db)
    summary = (change_summary or "").strip()
    if len(summary) > MAX_SUMMARY:
        raise HTTPException(422, f"Change summary is limited to {MAX_SUMMARY} characters")
    latest = db.execute("SELECT * FROM case_report_revisions WHERE case_id=? ORDER BY revision DESC LIMIT 1",
                        (case_id,)).fetchone()
    hashes = section_hashes(report)
    previous = json.loads(latest["section_hashes_json"]) if latest else None
    changed = changed_sections(previous, hashes)
    reissue = latest is not None and not changed
    if latest is not None and not reissue and len(summary) < 5:
        raise HTTPException(422, f"Describe what changed since revision {label(latest['revision'])} "
                                 f"({', '.join(SECTIONS.get(k, k) for k in changed)}) before releasing a new revision.")
    number = (latest["revision"] if latest else 0) + 1
    rid = str(uuid.uuid4())
    db.execute("INSERT INTO case_report_revisions (id, case_id, revision, report_id, content_sha256, supersedes_sha256, "
               "section_hashes_json, changed_sections_json, reissue, change_summary, released_by, released_at) "
               "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               (rid, case_id, number, report["report_id"], report["content_sha256"],
                latest["content_sha256"] if latest else None, json.dumps(hashes, sort_keys=True), json.dumps(changed),
                int(reissue), summary, user["email"], utc_now()))
    return _row(db.execute("SELECT * FROM case_report_revisions WHERE id=?", (rid,)).fetchone())


@router.get("/{case_id}/report/revisions")
def list_revisions(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    with connect() as db:
        ensure_schema(db)
        ensure_case(db, case_id, user, allow_reviewer=True)
        rows = [_row(r) for r in db.execute(
            "SELECT * FROM case_report_revisions WHERE case_id=? ORDER BY revision DESC", (case_id,))]
    return {"case_id": case_id, "revisions": rows, "count": len(rows), "note": NOTE}
