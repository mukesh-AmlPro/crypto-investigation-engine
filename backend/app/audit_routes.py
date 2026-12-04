"""Administrator API for the tamper-evident audit trail."""
from fastapi import APIRouter, Depends, HTTPException, Query

from app import audit
from app.auth import require_roles
from app.roles import SUPER_ADMIN
from app.db import connect

router = APIRouter(prefix="/api/v1/audit", tags=["Audit Trail"])


@router.get("/events")
def list_audit_events(
    current=Depends(require_roles(SUPER_ADMIN)),
    action: str | None = Query(default=None, max_length=80),
    actor_user_id: str | None = Query(default=None, max_length=80),
    target_id: str | None = Query(default=None, max_length=160),
    outcome: str | None = Query(default=None, pattern="^(success|failure|denied)$"),
    since: str | None = Query(default=None, max_length=40, description="ISO-8601 lower bound"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    clauses, params = ["tenant_id = ?"], [current.get("tenant_id", "default")]
    for column, value in (("action", action), ("actor_user_id", actor_user_id),
                          ("target_id", target_id), ("outcome", outcome)):
        if value:
            clauses.append(f"{column} = ?")
            params.append(value)
    if since:
        clauses.append("created_at >= ?")
        params.append(since)
    where = " WHERE " + " AND ".join(clauses)
    with connect() as db:
        audit.ensure_audit_schema(db)
        rows = db.execute("SELECT * FROM audit_log" + where + " ORDER BY seq DESC LIMIT ? OFFSET ?",
                          (*params, limit, offset)).fetchall()
        total = db.execute("SELECT COUNT(*) FROM audit_log" + where, params).fetchone()[0]
    return {"items": [audit.public_event(r) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/verify")
def verify_audit_chain(current=Depends(require_roles(SUPER_ADMIN))):
    result = audit.verify_chain()
    audit.record_standalone("audit.chain_verified", actor=current,
                            outcome="success" if result["valid"] else "failure",
                            details={"entries_checked": result["entries_checked"], "valid": result["valid"],
                                     "error_count": len(result["errors"])})
    return result


@router.post("/checkpoints", status_code=201)
def create_audit_checkpoint(current=Depends(require_roles(SUPER_ADMIN))):
    audit.record_standalone("audit.checkpoint_requested", actor=current)
    checkpoint = audit.create_checkpoint(created_by=current["email"])
    if checkpoint is None:
        raise HTTPException(status_code=409, detail="Audit log is empty")
    return checkpoint


@router.get("/checkpoints")
def list_audit_checkpoints(current=Depends(require_roles(SUPER_ADMIN)), limit: int = Query(default=50, ge=1, le=500)):
    with connect() as db:
        audit.ensure_audit_schema(db)
        rows = db.execute("SELECT * FROM audit_checkpoints ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return {"items": [dict(r) for r in rows],
            "external_storage": "configured" if audit.external_checkpoint_path() else "not_configured"}
