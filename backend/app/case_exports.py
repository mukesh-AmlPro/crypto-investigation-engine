"""Case export history (roadmap S1.11).

Every server-side export of case material writes a case event (who, what, when) in the same transaction as the
export, and the event is also in the tamper-evident audit log through ``record_event``. This module lists those
events for one case so an investigator or reviewer can see who exported what and when, without opening the full
event log. Only events AMLPro recorded are shown; nothing is inferred, and a download initiated is not proof
that the recipient kept or opened the file.
"""
import json

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Case Management"])

# case event type -> what was exported
EXPORT_EVENTS = {
    "report_generated": "Case report",
    "evidence_manifest_created": "Signed evidence manifest",
    "evidence_file_downloaded": "Evidence file",
    "export_generated": "Case export",
}
_EXPORT_NAMES = {"evidence_graph": "Evidence dependency graph"}
_MAX_ROWS = 500


def export_item(row) -> dict:
    details = json.loads(row["details_json"])
    what = EXPORT_EVENTS[row["event_type"]]
    if row["event_type"] == "export_generated":
        what = _EXPORT_NAMES.get(details.get("export"), what)
    elif details.get("format") == "offline-bundle":
        what = "Offline case bundle"
    if details.get("blacked_out"):
        what += ", blacked-out copy"
    reference = details.get("report_id") or details.get("manifest_id") or details.get("file_id") or ""
    fmt = details.get("format") or ("json" if row["event_type"] == "evidence_manifest_created" else "")
    return {"at": row["created_at"], "actor": row["actor"], "event_type": row["event_type"], "what": what,
            "format": fmt, "reference": reference,
            "content_sha256": details.get("content_sha256") or details.get("sha256") or ""}


@router.get("/{case_id}/exports")
def case_export_history(case_id: str, user=Depends(get_current_user)):
    from app.case_management import ensure_case
    marks = ",".join("?" * len(EXPORT_EVENTS))
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        rows = db.execute(f"SELECT * FROM case_events WHERE case_id=? AND event_type IN ({marks}) "
                          "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                          (case_id, *EXPORT_EVENTS, _MAX_ROWS + 1)).fetchall()
    return {"case_id": case_id, "items": [export_item(r) for r in rows[:_MAX_ROWS]],
            "truncated": len(rows) > _MAX_ROWS, "limit": _MAX_ROWS,
            "note": "Recorded server-side exports only. A download started is not proof the file was kept or opened."}
