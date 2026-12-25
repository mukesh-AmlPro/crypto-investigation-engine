"""Chain of custody of a whole case: what came in, was checked, was read, left the platform or was taken back (roadmap S8.12).

Read only from the append-only, hash-chained audit log, oldest first. The record of one evidence file is in evidence_vault.py; this one adds
evidence entries, reports, bundles, manifests, updates for the client, access links and releases. Opening a case or a list is not recorded,
and a copy that has left cannot be followed; both are said.
"""
import json
from collections import Counter

from fastapi import APIRouter, Depends, Query

from app import audit
from app.auth import get_current_user
from app.case_management import ensure_case
from app.db import connect

router = APIRouter(prefix="/api/v1/cases", tags=["Evidence"])
KINDS = {"received": "Received", "checked": "Checked", "read": "Read by a function", "left": "Left the platform", "access": "Access given or taken back", "kept": "Kept, held or deleted", "refused": "Refused"}
ACTIONS = {
    "case.evidence_added": ("received", "Evidence entry added"), "case.evidence_file_uploaded": ("received", "Evidence file uploaded"),
    "case.evidence_file_redacted_copy": ("received", "Redacted copy of a file saved as new evidence"),
    "case.external_evidence_submitted": ("received", "File received through a submission link (unverified)"), "case.investigation_snapshot_frozen": ("received", "Investigation snapshot frozen"),
    "case.screening_attached": ("received", "Screening attached"), "case.exhibit_registered": ("received", "Exhibit registered"), "case.exhibit_withdrawn": ("kept", "Exhibit withdrawn"),
    "evidence.verified": ("checked", "File hash checked"), "case.loss_entry_verified": ("checked", "Loss checked on the blockchain"),
    "evidence.text_read": ("read", "Text of a file searched for wallets and websites"), "evidence.recordings_read": ("read", "Browser recordings searched for websites and shared parts"), "evidence.picture_text_read": ("read", "Text of a picture, recognised in the browser, searched for wallets and websites"), "evidence.media_described": ("read", "Entries inside a picture read"), "evidence.redaction_previewed": ("read", "Redaction preview made"),
    "case.receipt_extracted": ("read", "Receipt read"), "evidence.downloaded": ("left", "Evidence file downloaded"), "case.evidence_manifest_created": ("left", "Evidence manifest made"),
    "case.export_generated": ("left", "Export made"), "case.report_generated": ("left", "Case report made"), "case.report_release_authorized": ("left", "Official report released"),
    "case.client_update_posted": ("left", "Update published for the client"), "case.preservation_packet_drafted": ("left", "Preservation letter drafted"), "case.referral_document_drafted": ("left", "Referral document drafted"),
    "case.client_access_granted": ("access", "Client access given"), "case.client_access_revoked": ("access", "Client access taken back"), "case.submission_link_created": ("access", "Submission link created"),
    "case.submission_link_revoked": ("access", "Submission link taken back"), "case.member_shared": ("access", "Case shared with a colleague"), "case.member_removed": ("access", "Colleague removed"),
    "case.evidence_legal_hold_changed": ("kept", "Legal hold on a file changed"), "case.case_legal_hold_changed": ("kept", "Legal hold on the case changed"), "case.evidence_file_deleted": ("kept", "Evidence file deleted, hash kept"),
    "case.case_deletion_requested": ("kept", "Deletion of the case requested"), "evidence.integrity_failure": ("refused", "File hash did not match"), "release.requested": ("refused", "Release asked for"),
    "release.export_refused": ("refused", "Export refused without a release"), "release.decided": ("access", "Release decided"), "release.used": ("left", "Released content left"),
}
# case.evidence_file_downloaded repeats evidence.downloaded and is left out.
SAFE = ("source_file_id", "source_sha256", "sha256", "content_sha256", "size_bytes", "legal_hold", "outcome", "kind", "format", "version", "file_id", "evidence_id", "status")
LIMIT = 1000
LIMITATIONS = ["Opening a case, a list or a page is not recorded.", "A file, report or link that has left the platform can be copied further without a trace here.",
               "Each entry carries its audit hash. A Super Admin can check the whole chain in the audit trail."]


def custody(db, case, limit: int = LIMIT) -> dict:
    audit.ensure_audit_schema(db)
    marks = ",".join("?" * len(ACTIONS))
    rows = db.execute(f"""SELECT seq, created_at, actor_email, actor_role, action, outcome, target_type, target_id, details_json, entry_hash FROM audit_log
                          WHERE action IN ({marks}) AND created_at>=? AND ((target_type='case' AND target_id=?) OR json_extract(details_json,'$.case_id')=?)
                          ORDER BY seq LIMIT ?""", (*ACTIONS, case["created_at"][:10], case["id"], case["id"], limit + 1)).fetchall()
    names = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='evidence_files'").fetchone():
        names = {r["id"]: r["original_filename"] for r in db.execute("SELECT id, original_filename FROM evidence_files WHERE case_id=?", (case["id"],))}
    events = []
    for r in rows[:limit]:
        details = json.loads(r["details_json"] or "{}")
        kind, label = ACTIONS[r["action"]]
        if r["outcome"] != "success" and kind != "refused":
            kind, label = "refused", label + ": did not succeed"
        file_id = r["target_id"] if r["target_type"] == "evidence_file" else details.get("file_id")
        events.append({"seq": r["seq"], "at": r["created_at"], "kind": kind, "label": label, "action": r["action"], "by": r["actor_email"], "role": r["actor_role"], "file": names.get(file_id),
                       "details": {k: details[k] for k in SAFE if details.get(k) not in (None, "")}, "audit_entry_hash": r["entry_hash"]})
    count = Counter(e["kind"] for e in events)
    return {"case_id": case["id"], "events": events, "counts": [{"kind": k, "name": n, "count": count[k]} for k, n in KINDS.items()], "truncated": len(rows) > limit, "limit": limit, "limitations": LIMITATIONS}


@router.get("/{case_id}/custody")
def case_custody(case_id: str, limit: int = Query(default=LIMIT, ge=1, le=LIMIT), user=Depends(get_current_user)):
    with connect() as db:
        return custody(db, ensure_case(db, case_id, user, allow_reviewer=True), limit)
