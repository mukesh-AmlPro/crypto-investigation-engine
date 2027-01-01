"""Public platform status and incident history (roadmap S12.12.01).

GET /api/v1/public/status reports live component checks (no hostnames, keys, tenant data or internal errors)
and the incidents a Super Admin has posted in the last 90 days. Incidents are written by a person: AMLPro never
publishes an automatic outage claim, and an incident's updates are append-only so its history cannot be rewritten.
"""
import json
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import require_roles
from app.db import connect
from app.roles import SUPER_ADMIN

public_router = APIRouter(prefix="/api/v1/public", tags=["Public website"])
admin_router = APIRouter(prefix="/api/v1/admin/status-incidents", tags=["Platform status (Super Admin)"])
IMPACTS = ("none", "minor", "major", "critical")
STATES = ("investigating", "identified", "monitoring", "resolved")
COMPONENTS = ("website", "api", "investigations", "monitoring", "sanctions_screening", "reports", "sign_in")
HISTORY_DAYS = 90


def _now():
    return datetime.now(timezone.utc)


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS status_incidents (
        id TEXT PRIMARY KEY, title TEXT NOT NULL, impact TEXT NOT NULL, components TEXT NOT NULL,
        state TEXT NOT NULL, started_at TEXT NOT NULL, resolved_at TEXT, created_by TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS status_incident_updates (
        id TEXT PRIMARY KEY, incident_id TEXT NOT NULL REFERENCES status_incidents(id), state TEXT NOT NULL,
        message TEXT NOT NULL, created_at TEXT NOT NULL, created_by TEXT NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS status_incident_updates_append_only BEFORE UPDATE ON status_incident_updates
        BEGIN SELECT RAISE(ABORT, 'incident updates are append-only'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS status_incident_updates_no_delete BEFORE DELETE ON status_incident_updates
        BEGIN SELECT RAISE(ABORT, 'incident updates are append-only'); END""")


def component_checks() -> list[dict]:
    """Live checks, worded for the public. Each is ok, degraded or down; details never name hosts or errors."""
    from app.chains.base import breaker_state
    from app.hardening import readiness
    _ok, ready = readiness()
    checks = ready.get("checks", {})
    out = [{"id": "api", "name": "API and website", "status": "ok", "detail": "Responding"},
           {"id": "database", "name": "Case and account storage", "status": "ok" if checks.get("database") == "ok" else "down",
            "detail": "Available" if checks.get("database") == "ok" else "Not available"},
           {"id": "evidence_storage", "name": "Evidence storage", "status": "ok" if checks.get("evidence_storage") == "ok" else "down",
            "detail": "Available" if checks.get("evidence_storage") == "ok" else "Not available"}]
    from app import malware
    scanner = malware.reachable()
    if scanner is not None:   # uploads wait for the scanner only when one is configured and required
        blocked = not scanner and malware.scan_required()
        out.append({"id": "evidence_scanner", "name": "Evidence upload scanning", "status": "degraded" if not scanner else "ok",
                    "detail": ("Evidence uploads are paused until file scanning is available; cases and reports still work"
                               if blocked else "Files are accepted without a malware scan until scanning is available"
                               if not scanner else "Available")})
    paused = sum(1 for s in breaker_state().values() if s["open"])
    out.append({"id": "blockchain_data", "name": "Public blockchain data sources", "status": "degraded" if paused else "ok",
                "detail": (f"{paused} data source{'s' if paused != 1 else ''} temporarily paused after errors; others are used instead"
                           if paused else "No data source is paused")})
    sanctions = {"id": "sanctions_lists", "name": "Official sanctions lists", "status": "ok", "detail": "No list imported yet"}
    try:
        with connect() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='sanctions_versions'").fetchone():
                row = db.execute("SELECT MAX(retrieved_at) FROM sanctions_versions WHERE status='success'").fetchone()
                if row and row[0]:
                    age = _now() - datetime.fromisoformat(row[0].replace("Z", "+00:00"))
                    sanctions["detail"] = f"Last successful update {row[0][:10]}"
                    if age > timedelta(days=7):
                        sanctions["status"] = "degraded"
                        sanctions["detail"] += " (older than 7 days)"
    except Exception:
        sanctions.update(status="degraded", detail="Update time not available")
    out.append(sanctions)
    return out


def _incident(db, row) -> dict:
    updates = [dict(u) for u in db.execute("SELECT state, message, created_at FROM status_incident_updates "
                                           "WHERE incident_id=? ORDER BY created_at DESC", (row["id"],))]
    return {"id": row["id"], "title": row["title"], "impact": row["impact"], "components": json.loads(row["components"]),
            "state": row["state"], "started_at": row["started_at"], "resolved_at": row["resolved_at"], "updates": updates}


PUBLIC_COMPONENTS = (("website", "Website and sign-in", ("api", "database")), ("investigations", "Blockchain investigations", ("blockchain_data",)),
                     ("screening", "Sanctions screening", ("sanctions_lists",)), ("cases", "Cases and evidence", ("database", "evidence_storage", "evidence_scanner")))


def public_components() -> list[dict]:
    """Four services a customer knows. Which data source or store is behind a problem stays in the Super Admin's own checks."""
    from app.chains.base import breaker_state
    from app.chains.registry import ORDER
    checks = {c["id"]: c["status"] for c in component_checks()}
    # One paused source has others behind it, so the service counts as degraded only when many are paused at once.
    if 4 * sum(1 for s in breaker_state().values() if s["open"]) < len(ORDER):
        checks["blockchain_data"] = "ok"
    order = ("ok", "degraded", "down")
    return [{"id": cid, "name": name, "status": max((checks[p] for p in parts if p in checks), key=order.index)}
            for cid, name, parts in PUBLIC_COMPONENTS]


@public_router.get("/status")
def public_status():
    components = public_components()
    since = (_now() - timedelta(days=HISTORY_DAYS)).isoformat()
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT * FROM status_incidents WHERE resolved_at IS NULL OR resolved_at>=? "
                          "ORDER BY started_at DESC LIMIT 100", (since,)).fetchall()
        incidents = [_incident(db, r) for r in rows]
    open_ = [i for i in incidents if i["state"] != "resolved"]
    worst = max([IMPACTS.index(i["impact"]) for i in open_] or [0])
    if any(c["status"] == "down" for c in components) or worst >= 2:
        overall = "major_outage" if worst == 3 or any(c["status"] == "down" for c in components) else "partial_outage"
    elif any(c["status"] == "degraded" for c in components) or worst == 1:
        overall = "degraded"
    else:
        overall = "operational"
    return {"overall": overall, "checked_at": _now().isoformat(), "components": components,
            "open_incidents": open_, "history": [i for i in incidents if i["state"] == "resolved"],
            "history_days": HISTORY_DAYS,
            "note": "Status of the AMLPro service. A single blockchain network can be slower for a while; the workspace shows this with each result."}


class IncidentIn(BaseModel):
    model_config = {"extra": "forbid"}
    title: str = Field(min_length=5, max_length=200)
    impact: str
    components: list[str] = Field(min_length=1, max_length=len(COMPONENTS))
    message: str = Field(min_length=5, max_length=3000)


class UpdateIn(BaseModel):
    model_config = {"extra": "forbid"}
    state: str
    message: str = Field(min_length=5, max_length=3000)


@admin_router.post("", status_code=201)
def create_incident(payload: IncidentIn, user=Depends(require_roles(SUPER_ADMIN))):
    if payload.impact not in IMPACTS:
        raise HTTPException(status_code=422, detail=f"impact must be one of {', '.join(IMPACTS)}")
    bad = [c for c in payload.components if c not in COMPONENTS]
    if bad:
        raise HTTPException(status_code=422, detail=f"Unknown components: {', '.join(bad)}")
    iid, now = "INC-" + uuid.uuid4().hex[:8].upper(), _now().isoformat()
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO status_incidents VALUES (?,?,?,?,?,?,?,?)",
                   (iid, payload.title, payload.impact, json.dumps(sorted(set(payload.components))), "investigating",
                    now, None, user["email"]))
        db.execute("INSERT INTO status_incident_updates VALUES (?,?,?,?,?,?)",
                   (uuid.uuid4().hex, iid, "investigating", payload.message, now, user["email"]))
        audit.record(db, "status.incident_created", actor=user, target_type="status_incident", target_id=iid,
                     details={"impact": payload.impact})
        return _incident(db, db.execute("SELECT * FROM status_incidents WHERE id=?", (iid,)).fetchone())


@admin_router.post("/{iid}/updates", status_code=201)
def add_update(iid: str, payload: UpdateIn, user=Depends(require_roles(SUPER_ADMIN))):
    if payload.state not in STATES:
        raise HTTPException(status_code=422, detail=f"state must be one of {', '.join(STATES)}")
    now = _now().isoformat()
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT * FROM status_incidents WHERE id=?", (iid,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        if row["state"] == "resolved":
            raise HTTPException(status_code=409, detail="This incident is resolved; open a new one instead")
        db.execute("INSERT INTO status_incident_updates VALUES (?,?,?,?,?,?)",
                   (uuid.uuid4().hex, iid, payload.state, payload.message, now, user["email"]))
        db.execute("UPDATE status_incidents SET state=?, resolved_at=? WHERE id=?",
                   (payload.state, now if payload.state == "resolved" else None, iid))
        audit.record(db, "status.incident_updated", actor=user, target_type="status_incident", target_id=iid,
                     details={"state": payload.state})
        return _incident(db, db.execute("SELECT * FROM status_incidents WHERE id=?", (iid,)).fetchone())
