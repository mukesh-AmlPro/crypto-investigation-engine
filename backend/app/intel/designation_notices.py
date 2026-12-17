"""Sanctions-change notices beyond watches (roadmap S6.10).

Watches are rescreened by app.intel.monitoring. This module covers addresses AMLPro has handled without a watch:
  * a case's subject address or linked wallet: a 'sanctions_designation_found' event is added to the case timeline,
    so the case owner, assignee and reviewer see it where they already work;
  * an address with a recorded risk assessment (screening history): a tenant-scoped notice is stored and listed at
    GET /api/v1/monitoring/designation-notices until someone acknowledges it.
Only AMLPro's own records are compared; no provider is called. Notices are idempotent per address and version.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app import audit
from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/monitoring", tags=["Monitoring and alerts"])


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS sanctions_designation_notices (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, network TEXT NOT NULL, address TEXT NOT NULL,
        version_id TEXT NOT NULL, entity_name TEXT, last_assessed_at TEXT, created_at TEXT NOT NULL,
        acknowledged_at TEXT, acknowledged_by TEXT, UNIQUE(tenant_id, network, address, version_id))""")


def scan(db, designated: dict, version_id: str, key_for) -> dict:
    """designated: {(network, address_key): sanctions change row}. Returns counts of case events and notices."""
    from app.case_management import record_event
    from app.intel import risk_history
    cases = notices = 0
    now = datetime.now(timezone.utc).isoformat()
    subjects = db.execute("SELECT id, network, subject_address AS address FROM cases WHERE subject_address<>''").fetchall()
    try:
        links = db.execute("SELECT case_id AS id, network, reference AS address FROM case_links WHERE kind='wallet'").fetchall()
    except Exception:  # case links table not created yet
        links = []
    seen = set()
    for row in [*subjects, *links]:
        hit = designated.get((row["network"], key_for(row["address"])))
        if not hit or (row["id"], row["address"]) in seen:
            continue
        seen.add((row["id"], row["address"]))
        already = db.execute("SELECT 1 FROM case_events WHERE case_id=? AND event_type='sanctions_designation_found' "
                             "AND details_json LIKE ? AND details_json LIKE ?",
                             (row["id"], f'%"{row["address"]}"%', f'%"{version_id}"%')).fetchone()
        if already:
            continue
        record_event(db, row["id"], "sanctions_designation_found", "system:sanctions",
                     {"address": row["address"], "network": row["network"], "sanctions_version": version_id,
                      "entity_name": hit.get("entity_name"),
                      "note": "This address was added to an official sanctions list after it was recorded in the case."})
        cases += 1
    risk_history.ensure_schema(db)
    ensure_schema(db)
    for row in db.execute("""SELECT tenant_id, network, address, MAX(created_at) AS last_at FROM wallet_risk_assessments
                             GROUP BY tenant_id, network, address_key""").fetchall():
        hit = designated.get((row["network"], key_for(row["address"])))
        if not hit:
            continue
        cur = db.execute("""INSERT OR IGNORE INTO sanctions_designation_notices
                            (id, tenant_id, network, address, version_id, entity_name, last_assessed_at, created_at)
                            VALUES (?,?,?,?,?,?,?,?)""",
                         (uuid.uuid4().hex, row["tenant_id"], row["network"], row["address"], version_id,
                          hit.get("entity_name"), row["last_at"], now))
        notices += cur.rowcount
    return {"case_events": cases, "assessment_notices": notices}


@router.get("/designation-notices")
def list_notices(include_acknowledged: bool = False, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        sql = "SELECT * FROM sanctions_designation_notices WHERE tenant_id=?"
        if not include_acknowledged:
            sql += " AND acknowledged_at IS NULL"
        rows = db.execute(sql + " ORDER BY created_at DESC LIMIT 200", (user.get("tenant_id", "default"),)).fetchall()
    return {"items": [dict(r) for r in rows],
            "note": "Addresses your organisation assessed earlier that were later added to an official sanctions list. "
                    "Re-screen them and review any decision based on the earlier result."}


@router.post("/designation-notices/{notice_id}/acknowledge")
def acknowledge(notice_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        cur = db.execute("""UPDATE sanctions_designation_notices SET acknowledged_at=?, acknowledged_by=?
                            WHERE id=? AND tenant_id=? AND acknowledged_at IS NULL""",
                         (datetime.now(timezone.utc).isoformat(), user["email"], notice_id, user.get("tenant_id", "default")))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Notice not found or already acknowledged")
        audit.record(db, "monitoring.designation_notice_acknowledged", actor=user, target_type="notice", target_id=notice_id)
    return {"id": notice_id, "status": "acknowledged"}
