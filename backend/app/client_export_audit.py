"""Authenticated audit events for browser-generated evidence exports.

The server records only bounded metadata supplied by the authenticated client.
It cannot prove that a browser saved or retained the downloaded bytes.
"""
import json
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app import audit, release_gate
from app.auth import get_current_user
from app.entitlements import download_user
from app.db import connect

router = APIRouter(prefix="/api/v1/audit", tags=["Audit Trail"])
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_MAX_EXPORT_BYTES = 50_000_000
_ALLOWED_MIME = {"json": "application/json", "csv": "text/csv", "png": "image/png"}


class ClientExportEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_event_id: uuid.UUID
    export_kind: Literal[
        "wallet_snapshot",
        "investigation_graph",
        "investigation_snapshot",
        "fund_flow_canvas",
        "fund_flow_canvas_image",
        "fund_flow_transfers",
        "scam_analysis",
        "screening_results",
        "general_investigation_export",
    ]
    format: Literal["json", "csv", "png"]
    mime_type: Literal["application/json", "text/csv", "image/png"]
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    byte_count: int = Field(ge=0, le=_MAX_EXPORT_BYTES)
    item_count: int | None = Field(default=None, ge=0, le=100_000)


@router.post("/client-exports")
def record_client_export(payload: ClientExportEvent, current=Depends(download_user)):
    """Record a client assertion that a local export download was initiated."""
    if not _SHA256.fullmatch(payload.content_sha256):
        raise HTTPException(status_code=422, detail="Export metadata is invalid")
    if _ALLOWED_MIME[payload.format] != payload.mime_type:
        raise HTTPException(status_code=422, detail="Export format and media type do not match")
    if payload.export_kind == "investigation_snapshot":  # the browser writes this file itself, so its content cannot be checked against a release
        with connect() as db:
            if release_gate.required(db, current.get("tenant_id", "default")):
                raise HTTPException(status_code=409, detail="Your organisation requires a release before a saved investigation leaves AMLPro. Use its GraphML download, which can be released.")
    details = {
        "source": "browser_client_assertion",
        "export_kind": payload.export_kind,
        "format": payload.format,
        "mime_type": payload.mime_type,
        "content_sha256": payload.content_sha256,
        "byte_count": payload.byte_count,
        "item_count": payload.item_count,
    }
    event_id = str(payload.client_event_id)
    action = "export.client_download_initiated"
    with connect() as db:
        audit.ensure_audit_schema(db)
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT tenant_id,actor_user_id,details_json FROM audit_log WHERE action=? AND target_id=?",
            (action, event_id),
        ).fetchone()
        if existing:
            if (existing["tenant_id"] == current.get("tenant_id", "default")
                    and existing["actor_user_id"] == current["id"]
                    and json.loads(existing["details_json"]) == details):
                db.rollback()
                return {"recorded": True, "duplicate": True}
            db.rollback()
            raise HTTPException(status_code=409, detail="Export event identifier has already been used")
        audit.record(
            db, action, actor=current, target_type="browser_export", target_id=event_id,
            details=details,
        )
    return {"recorded": True, "duplicate": False}
