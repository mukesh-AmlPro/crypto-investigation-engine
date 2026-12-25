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
from app.auth import get_current_user, require_roles
from app.db import connect
from app.roles import SUPER_ADMIN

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


# ------------------------------------------------------------------ lead time (roadmap S6.17.03)
admin_router = APIRouter(prefix="/api/v1/admin", tags=["Super Admin control centre"])
OWN_SIGNS = ("High", "Critical")
MIN_MEASURED = 5
STATES = {"earlier": "Your organisation had a High or Critical sign first", "same_interval": "The sign and the listing fall between the same two list updates, so the order is unknown",
          "later": "The first High or Critical sign came after the listing", "no_sign": "No High or Critical sign before the listing",
          "not_measurable": "The address came with the first copy of this list, or was already on another list, so the day of the listing is unknown"}
LEAD_NOTE = ("Only wallets that your organisation assessed or watched and that were later added to an official sanctions list. The exact time of a listing is not in the list, so the days run from your first sign to the last list "
             "update without the address (at least) and to the first update with it (at most). A High or Critical sign is not a prediction of sanctions, and wallets without any listing are not counted here.")


def _stamp(value) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def lead_times(db, tenant: str) -> dict:
    import json

    from app.intel import monitoring, risk_history, sanctions
    for module in (sanctions, risk_history, monitoring):
        module.ensure_schema(db)
    ensure_schema(db)
    versions = {r["id"]: dict(r) for r in db.execute("SELECT id, source, retrieved_at, publish_date FROM sanctions_versions WHERE status='success'")}
    found = {}
    for r in db.execute("SELECT network, address, version_id, entity_name FROM sanctions_designation_notices WHERE tenant_id=?", (tenant,)):
        found.setdefault((r["network"], sanctions.key_for(r["address"])), []).append((r["address"], r["version_id"], r["entity_name"]))
    for r in db.execute("SELECT network, address, details_json FROM monitor_alerts WHERE tenant_id=? AND alert_type='sanctions_match'", (tenant,)):
        if version := json.loads(r["details_json"] or "{}").get("sanctions_version"):
            found.setdefault((r["network"], sanctions.key_for(r["address"])), []).append((r["address"], version, None))
    signs = {}
    for r in db.execute(f"SELECT network, address, band, created_at FROM wallet_risk_assessments WHERE tenant_id=? AND assessment_scope='wallet' AND band IN ({','.join('?' * len(OWN_SIGNS))})", (tenant, *OWN_SIGNS)):
        signs.setdefault((r["network"], sanctions.key_for(r["address"])), []).append((r["created_at"], f"{r['band']} assessment"))
    for r in db.execute("SELECT network, address, severity, alert_type, created_at FROM monitor_alerts WHERE tenant_id=? AND severity IN ('high','critical') "
                        "AND alert_type NOT IN ('sanctions_match','counterparty_designated','coverage_gap')", (tenant,)):
        signs.setdefault((r["network"], sanctions.key_for(r["address"])), []).append((r["created_at"], f"{r['severity']} alert: {r['alert_type'].replace('_', ' ')}"))
    items = []
    for (network, key), hits in found.items():
        hits = [h for h in hits if h[1] in versions]
        if not hits:
            continue
        address, vid, name = min(hits, key=lambda h: versions[h[1]]["retrieved_at"])  # the first listing counts
        v = versions[vid]
        listed = _stamp(v["retrieved_at"])
        before = max((t for x in versions.values() if x["source"] == v["source"] and x["id"] != vid and (t := _stamp(x["retrieved_at"])) and t < listed), default=None)
        other = db.execute("SELECT first_version FROM sanctions_addresses WHERE address_key=? AND source<>?", (key, v["source"])).fetchall()
        elsewhere = any(r[0] in versions and _stamp(versions[r[0]]["retrieved_at"]) < listed for r in other)
        first = min(((t, what) for at, what in signs.get((network, key), []) if (t := _stamp(at))), default=None)
        state = ("not_measurable" if before is None or elsewhere else "no_sign" if first is None else "earlier" if first[0] < before else "same_interval" if first[0] < listed else "later")
        days = (lambda end: int((end - first[0]).total_seconds() // 86400)) if state == "earlier" else None
        items.append({"network": network, "address": address, "entity_name": name, "list": v["source"], "listed_seen_at": v["retrieved_at"], "list_published": v["publish_date"],
                      "not_listed_at": before.isoformat() if before else None, "first_sign_at": first[0].isoformat() if first and state != "not_measurable" else None,
                      "first_sign": first[1] if first and state != "not_measurable" else None, "state": state, "days_at_least": days(before) if days else None, "days_at_most": days(listed) if days else None})
    items.sort(key=lambda i: (i["listed_seen_at"], i["network"], i["address"]), reverse=True)
    lead = sorted(i["days_at_least"] for i in items if i["state"] == "earlier")
    return {"items": items[:200], "partial": len(items) > 200, "wallets": len(items), "counts": {s: sum(i["state"] == s for i in items) for s in STATES}, "states": STATES,
            "median_days_at_least": lead[(len(lead) - 1) // 2] if len(lead) >= MIN_MEASURED else None, "minimum_for_median": MIN_MEASURED, "note": LEAD_NOTE}


@admin_router.get("/designation-lead-times")
def designation_lead_times(user=Depends(require_roles(SUPER_ADMIN))):
    """Days between the organisation's own first High or Critical sign and an official sanctions listing. No provider is called."""
    with connect() as db:
        return lead_times(db, user.get("tenant_id", "default"))
