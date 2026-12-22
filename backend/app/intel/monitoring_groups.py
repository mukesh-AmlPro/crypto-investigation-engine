"""Tenant-scoped grouped monitoring alerts with explainable priority and audited analyst override.

Priority is a triage heuristic, not AML risk, attribution, or a finding of wrongdoing.
Exposure contributes only when a positive amount and asset are present; the amount is
not compared across assets because no common valuation is asserted here.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.intel import monitoring

router = APIRouter(prefix="/monitoring/alert-groups", tags=["Monitoring"])
MAX_GROUPS = 500
GROUP_KEY_RE = r"^[0-9a-f]{64}$"
ALERT_TYPES = {
    "low": 10, "medium": 20, "high": 30, "critical": 40,
}


class PriorityOverrideIn(BaseModel):
    model_config = {"extra": "forbid"}
    priority: str = Field(pattern=r"^(low|medium|high|critical)$")
    rationale: str = Field(min_length=1, max_length=2000)


def _group_id(tenant_id: str, watch_id: str, alert_type: str) -> str:
    raw = "\\0".join((tenant_id, watch_id, alert_type)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _parse_stamp(value: str | None) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _positive_amount_with_asset(details_json: str) -> bool:
    try:
        details = json.loads(details_json)
        if not isinstance(details, dict) or not details.get("asset"):
            return False
        amount = Decimal(str(details.get("amount", "")))
        return amount.is_finite() and amount > 0
    except (ValueError, TypeError, InvalidOperation):
        return False


def priority_for_group(row: dict, *, now: datetime | None = None) -> dict:
    """Compute a deterministic 0-100 triage score and list each input separately."""
    score_severity = ALERT_TYPES.get(str(row.get("highest_severity") or "").lower(), 0)
    tx_count = int(row.get("transaction_linked_alert_count") or 0)
    score_evidence = 12 if tx_count else 0
    details_json = row.get("details_json") or "{}"
    try:
        latest_details = json.loads(details_json)
    except (ValueError, TypeError):
        latest_details = {}
    source_present = isinstance(latest_details, dict) and isinstance(latest_details.get("source"), str) and bool(latest_details["source"].strip())
    if source_present:
        score_evidence += 8
    exposure_present = _positive_amount_with_asset(details_json)
    score_exposure = 10 if exposure_present else 0

    current = now or datetime.now(timezone.utc)
    stamp = _parse_stamp(row.get("latest_created_at") or row.get("created_at"))
    age_hours = max(0.0, (current - stamp).total_seconds() / 3600) if stamp else None
    if age_hours is None:
        score_freshness = 0
        freshness = "unknown"
    elif age_hours <= 1:
        score_freshness, freshness = 20, "within_1_hour"
    elif age_hours <= 24:
        score_freshness, freshness = 15, "within_24_hours"
    elif age_hours <= 168:
        score_freshness, freshness = 8, "within_7_days"
    else:
        score_freshness, freshness = 0, "older_than_7_days"

    count = max(1, int(row.get("alert_count") or 1))
    score_recurrence = min(10, (count - 1) * 2)
    score = min(100, score_severity + score_evidence + score_exposure + score_freshness + score_recurrence)
    level = "critical" if score >= 80 else "high" if score >= 60 else "medium" if score >= 35 else "low"
    return {
        "score": score,
        "priority": level,
        "components": {
            "severity": {"points": score_severity, "observed": row.get("highest_severity")},
            "evidence": {
                "points": score_evidence,
                "transaction_linked_alert_count": tx_count,
                "source_metadata_present_on_latest_alert": source_present,
                "note": "A stored transaction hash/source label is not independent verification.",
            },
            "exposure": {
                "points": score_exposure,
                "amount_and_asset_present": exposure_present,
                "note": "Presence only; amounts are not valued or compared across assets.",
            },
            "freshness": {"points": score_freshness, "band": freshness, "age_hours": age_hours},
            "recurrence": {"points": score_recurrence, "alert_count": count},
        },
        "method": "deterministic_triage_heuristic_v1",
        "limitations": "Triage priority only; not a risk score, attribution, or conclusion of wrongdoing.",
    }


def _group_rows(db, user: dict, *, limit: int, offset: int = 0) -> tuple[list[dict], bool, int]:
    where, params = monitoring._alert_scope(user)
    sql = f"""
        WITH scoped AS (
            SELECT * FROM monitor_alerts WHERE {where}
        ), ranked AS (
            SELECT
                watch_id, alert_type, severity, details_json, tx_hash, status, created_at, id,
                COUNT(*) OVER (PARTITION BY watch_id, alert_type) AS alert_count,
                SUM(CASE WHEN status='open' THEN 1 ELSE 0 END) OVER (PARTITION BY watch_id, alert_type) AS open_count,
                SUM(CASE WHEN status='acknowledged' THEN 1 ELSE 0 END) OVER (PARTITION BY watch_id, alert_type) AS acknowledged_count,
                SUM(CASE WHEN status='resolved' THEN 1 ELSE 0 END) OVER (PARTITION BY watch_id, alert_type) AS resolved_count,
                MAX(CASE severity WHEN 'critical' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 WHEN 'low' THEN 1 ELSE 0 END)
                    OVER (PARTITION BY watch_id, alert_type) AS max_severity_rank,
                SUM(CASE WHEN tx_hash <> '' AND tx_hash <> 'self' AND tx_hash NOT LIKE 'gap:%'
                               AND tx_hash NOT LIKE 'pending:%' AND tx_hash NOT LIKE 'pending-nonce:%' THEN 1 ELSE 0 END)
                    OVER (PARTITION BY watch_id, alert_type) AS transaction_linked_alert_count,
                ROW_NUMBER() OVER (PARTITION BY watch_id, alert_type ORDER BY created_at DESC, id DESC) AS row_number
            FROM scoped
        )
        SELECT * FROM ranked WHERE row_number=1
        ORDER BY created_at DESC, watch_id, alert_type LIMIT ? OFFSET ?
    """
    rows = [dict(row) for row in db.execute(sql, (*params, limit + 1, offset)).fetchall()]
    has_more = len(rows) > limit
    page = rows[:limit]
    total = db.execute(f"SELECT COUNT(*) FROM (SELECT 1 FROM monitor_alerts WHERE {where} GROUP BY watch_id,alert_type)",
                       params).fetchone()[0]
    return page, has_more, total


def _current_overrides(db, tenant_id: str, groups: list[dict]) -> dict[str, dict]:
    if not groups:
        return {}
    audit.ensure_audit_schema(db)
    # An override contains analyst rationale; reveal it only when the caller can see
    # every alert in the tenant-scoped group, not merely one assigned alert.
    visible_groups = []
    for group in groups:
        total = db.execute(
            "SELECT COUNT(*) FROM monitor_alerts WHERE tenant_id=? AND watch_id=? AND alert_type=?",
            (tenant_id, group["watch_id"], group["rule"]),
        ).fetchone()[0]
        if total == group["alert_count"]:
            visible_groups.append(group)
    ids = [group["group_id"] for group in visible_groups]
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    rows = db.execute(
        f"""SELECT target_id,actor_user_id,actor_email,created_at,details_json
            FROM audit_log WHERE tenant_id=? AND action='monitoring.alert_priority_overridden'
              AND target_type='monitor_alert_group' AND target_id IN ({marks}) ORDER BY seq""",
        (tenant_id, *ids),
    ).fetchall()
    latest = {}
    for row in rows:
        try:
            details = json.loads(row["details_json"])
        except (ValueError, TypeError):
            continue
        latest[row["target_id"]] = {
            "priority": details.get("priority"),
            "rationale": details.get("rationale"),
            "actor_user_id": row["actor_user_id"],
            "actor_email": row["actor_email"],
            "created_at": row["created_at"],
        }
    return latest


def _decorate_group(row: dict, tenant_id: str) -> dict:
    severity = {4: "critical", 3: "high", 2: "medium", 1: "low"}.get(row.get("max_severity_rank"), "unknown")
    group = {
        "group_id": _group_id(tenant_id, row["watch_id"], row["alert_type"]),
        "watch_id": row["watch_id"],
        "rule": row["alert_type"],
        "alert_count": row["alert_count"],
        "status_counts": {
            "open": row["open_count"],
            "acknowledged": row["acknowledged_count"],
            "resolved": row["resolved_count"],
        },
        "highest_severity": severity,
        "latest_created_at": row["created_at"],
        "latest_alert_id": row["id"],
        "details_json": row["details_json"],
        "transaction_linked_alert_count": row["transaction_linked_alert_count"],
    }
    priority = priority_for_group(group)
    group["priority_score"] = priority["score"]
    group["suggested_priority"] = priority["priority"]
    group["priority_components"] = priority["components"]
    group["priority_method"] = priority["method"]
    group["priority_limitations"] = priority["limitations"]
    return group


@router.get("")
def list_alert_groups(limit: int = Query(default=100, ge=1, le=MAX_GROUPS),
                      offset: int = Query(default=0, ge=0, le=100000),
                      user=Depends(get_current_user)):
    """Group visible alerts by watch and alert type (the monitoring rule key)."""
    tenant_id = str(user.get("tenant_id") or "default")
    with connect() as db:
        monitoring.ensure_schema(db)
        rows, has_more, total = _group_rows(db, user, limit=limit, offset=offset)
        groups = [_decorate_group(row, tenant_id) for row in rows]
        overrides = _current_overrides(db, tenant_id, groups)
    for group in groups:
        group["analyst_override"] = overrides.get(group["group_id"])
        group["effective_priority"] = (group["analyst_override"] or {}).get("priority") or group["suggested_priority"]
    return {
        "items": groups,
        "has_more": has_more,
        "group_count": total,
        "limit": limit,
        "offset": offset,
        "next_offset": offset + limit if has_more else None,
        "method": "grouped_by_watch_and_alert_type",
        "coverage_note": "Priority is a deterministic triage heuristic from stored alert fields; not a risk score.",
    }


@router.post("/{group_id}/priority-override", status_code=201)
def override_alert_group_priority(payload: PriorityOverrideIn,
                                  group_id: str = Path(..., pattern=GROUP_KEY_RE),
                                  user=Depends(get_current_user)):
    rationale = payload.rationale.strip()
    if not rationale:
        raise HTTPException(status_code=422, detail="A non-empty analyst rationale is required")
    if len(rationale) > 2000:
        raise HTTPException(status_code=422, detail="Analyst rationale is too long")
    tenant_id = str(user.get("tenant_id") or "default")

    with connect() as db:
        monitoring.ensure_schema(db)
        where, params = monitoring._alert_scope(user)
        # Resolve the opaque group identifier only among alerts visible to this caller.
        visible_rows = db.execute(
            f"SELECT watch_id,alert_type,COUNT(*) AS n FROM monitor_alerts WHERE {where} GROUP BY watch_id,alert_type",
            params,
        ).fetchall()
        match = next((row for row in visible_rows
                      if _group_id(tenant_id, row["watch_id"], row["alert_type"]) == group_id), None)
        if match is None:
            raise HTTPException(status_code=404, detail="Alert group not found")
        # A group-wide override is allowed only if the caller can see every tenant alert
        # in that watch/rule group. This avoids allowing an assigned user to affect hidden peers.
        tenant_count = db.execute(
            "SELECT COUNT(*) FROM monitor_alerts WHERE tenant_id=? AND watch_id=? AND alert_type=?",
            (tenant_id, match["watch_id"], match["alert_type"]),
        ).fetchone()[0]
        if tenant_count != match["n"]:
            raise HTTPException(status_code=404, detail="Alert group not found")
        event = audit.record(
            db, "monitoring.alert_priority_overridden", actor=user, tenant_id=tenant_id,
            target_type="monitor_alert_group", target_id=group_id,
            details={
                "watch_id": match["watch_id"], "rule": match["alert_type"],
                "priority": payload.priority, "rationale": rationale,
                "visible_alert_count": match["n"],
            },
        )
        created_at = event["created_at"]
    return {
        "group_id": group_id, "priority": payload.priority, "rationale": rationale,
        "created_at": created_at, "actor_user_id": str(user.get("id") or ""),
        "append_only_audit": True,
    }
