"""Evidence files of the organisation by retention state, for the Super Admin (roadmap S1.14). Read only.

Deleting stays where it is: DELETE /api/v1/cases/{case_id}/evidence/files/{file_id}, which checks the role, a recent sign-in, the legal hold of the file
and the retention date again. This list only shows what that route would answer.
"""
from fastapi import APIRouter, Depends, Query

from app.auth import SUPER_ADMIN, require_roles
from app.db import connect
from app.evidence_vault import ensure_vault_schema, retention_days, utc_now

router = APIRouter(prefix="/api/v1/admin", tags=["Super Admin"])
STATES = {"due": "Retention is over", "hold": "Legal hold", "retained": "Still retained", "deleted": "Deleted"}
NOTE = ("Deleting removes the encrypted file for good. Its name, size, hash and history stay in the case. Nothing is deleted automatically. "
        "Copies in backups stay until those backups are removed.")
# the same order in which the delete route decides; a hold on the whole case is shown as a hold as well
_STATE = "CASE WHEN f.deleted_at IS NOT NULL THEN 'deleted' WHEN f.legal_hold=1 OR c.legal_hold=1 THEN 'hold' WHEN f.retention_until > :now THEN 'retained' ELSE 'due' END"


@router.get("/evidence-retention")
def evidence_retention(state: str = Query(default="due", pattern="^(due|hold|retained|deleted)$"), limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0), user=Depends(require_roles(SUPER_ADMIN))):
    what = {"now": utc_now(), "tenant": user.get("tenant_id", "default"), "state": state, "limit": limit, "offset": offset}
    with connect() as db:
        ensure_vault_schema(db)
        source = "FROM evidence_files f JOIN cases c ON c.id=f.case_id WHERE c.tenant_id=:tenant"
        counts = {s: 0 for s in STATES} | {r["state"]: r["n"] for r in db.execute(f"SELECT {_STATE} AS state, COUNT(*) AS n {source} GROUP BY 1", what)}
        rows = db.execute(f"""SELECT f.id, f.case_id, c.title AS case_title, c.status AS case_status, f.original_filename, f.size_bytes, f.sha256, f.uploaded_by, f.uploaded_at, f.retention_until,
            f.legal_hold AS file_hold, c.legal_hold AS case_hold, f.deleted_at, f.deleted_by {source} AND {_STATE}=:state ORDER BY f.retention_until, f.id LIMIT :limit OFFSET :offset""", what).fetchall()
    return {"state": state, "states": STATES, "counts": counts, "items": [dict(r) | {"file_hold": bool(r["file_hold"]), "case_hold": bool(r["case_hold"])} for r in rows], "offset": offset, "limit": limit,
            "retention_days": retention_days(), "note": NOTE}
