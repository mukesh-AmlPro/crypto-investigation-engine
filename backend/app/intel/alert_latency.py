"""Measured alert latency per network (roadmap S6.12).

Every monitoring alert raised for an observed transfer stores alert_delay_seconds: the time from the transfer's
on-chain timestamp (as reported by the provider) to AMLPro inserting the alert. This module summarises those
measurements per network and per source over a window (count, median, 90th, 95th and 99th percentile, worst) for the
Super Admin. Alerts without a measured delay (for example sanctions rescreening or coverage gaps) are counted separately
and never estimated. Beside it stand the steps after the alert (first message delivered, first acknowledged), a proposed
target per network, and the work that waits (final roadmap M04-04, M04-09, M05-05, M05-06).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query

from app.auth import require_roles
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin/alert-latency", tags=["Monitoring and alerts"])


def _percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    k = (len(ordered) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo), 1)


PROVIDER_DELAY = 300   # seconds that a free source usually needs to list a new transfer; an assumption for the proposed target, not a measurement


def _figures(d: list[float]) -> dict:
    return {"measured": len(d), **{f"{name}_seconds": _percentile(d, p) if d else None for name, p in (("median", 0.5), ("p90", 0.9), ("p95", 0.95), ("p99", 0.99))},
            "max_seconds": round(max(d), 1) if d else None}


def _between(first: str | None, second: str | None) -> float | None:
    try:
        seconds = (datetime.fromisoformat(second) - datetime.fromisoformat(first)).total_seconds()
    except (TypeError, ValueError):
        return None
    return seconds if seconds >= 0 else None


def target(network: str) -> int | None:
    """Proposed: the time between two looks at a wallet plus the usual delay of the source. None while automatic checks are off."""
    from app.intel import monitoring
    minutes = monitoring.interval_minutes()
    if minutes <= 0:
        return None
    looks = min(minutes * 60, monitoring.EVENT_RECHECK_SECONDS) if network in monitoring.EVENT_NETWORKS and monitoring.subscription_enabled(network) else minutes * 60
    return looks + PROVIDER_DELAY


def summary(db, tenant_id: str, days: int = 7, now: datetime | None = None) -> dict:
    from app.intel.alert_channels import _ensure_delivery_schema
    from app.intel.monitoring import ensure_schema
    ensure_schema(db)
    _ensure_delivery_schema(db)
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).isoformat()
    per: dict[str, dict] = {}
    sources: dict[str, list[float]] = {}
    steps = {"alert_to_first_message": [], "alert_to_acknowledged": [], "alert_to_resolved": []}
    for row in db.execute("""SELECT a.network, a.details_json, a.created_at, a.acknowledged_at, a.resolved_at,
                             (SELECT MIN(delivered_at) FROM alert_deliveries d WHERE d.alert_id=a.id) AS delivered_at
                             FROM monitor_alerts a WHERE a.tenant_id=? AND a.created_at>=?""", (tenant_id, since)):
        entry = per.setdefault(row["network"], {"network": row["network"], "delays": [], "unmeasured": 0})
        try:
            details = json.loads(row["details_json"] or "{}")
        except ValueError:
            details = {}
        details = details if isinstance(details, dict) else {}
        delay = details.get("alert_delay_seconds")
        if isinstance(delay, (int, float)) and delay >= 0:
            entry["delays"].append(float(delay))
            sources.setdefault(str(details.get("source") or "source not stored"), []).append(float(delay))
        else:
            entry["unmeasured"] += 1
        if not details.get("muted"):
            for name, column in (("alert_to_first_message", "delivered_at"), ("alert_to_acknowledged", "acknowledged_at"), ("alert_to_resolved", "resolved_at")):
                if (took := _between(row["created_at"], row[column])) is not None:
                    steps[name].append(took)
    networks = []
    for e in sorted(per.values(), key=lambda x: x["network"]):
        d, goal = e.pop("delays"), target(e["network"])
        networks.append({**e, **_figures(d), "target_seconds": goal, "within_target_percent": round(100 * sum(x <= goal for x in d) / len(d), 1) if d and goal else None})
    return {"window_days": days, "networks": networks, "sources": [{"source": s, **_figures(d)} for s, d in sorted(sources.items())],
            "steps": {name: _figures(d) for name, d in steps.items()}, "workload": workload(db, tenant_id, days, now),
            "basis": "observed transfer timestamp (provider-reported) to AMLPro alert insertion",
            "note": "Measured only for alerts raised from an observed transfer. Provider indexing delay and the monitoring interval are both included; nothing is estimated.",
            "target_note": f"The target is a proposal: the time between two checks plus {PROVIDER_DELAY // 60} minutes for the source to list a transfer. It is not a promise."}


def workload(db, tenant_id: str, days: int, now: datetime) -> dict:
    """How many alerts one person gets on a day, and how old the open ones are."""
    since = (now - timedelta(days=days)).isoformat()
    per_day = [r[0] for r in db.execute("""SELECT COUNT(*) FROM monitor_alerts WHERE tenant_id=? AND created_at>=? AND json_extract(details_json, '$.muted') IS NULL
                                           GROUP BY COALESCE(assigned_user_id, owner_user_id), substr(created_at, 1, 10)""", (tenant_id, since))]
    ages = [a / 3600 for r in db.execute("SELECT created_at FROM monitor_alerts WHERE tenant_id=? AND status='open'", (tenant_id,)) if (a := _between(r[0], now.isoformat())) is not None]
    return {"alerts_per_person_and_day": {"days_with_alerts": len(per_day), "median": _percentile(per_day, 0.5) if per_day else None, "p95": _percentile(per_day, 0.95) if per_day else None},
            "open_alert_age_hours": {"open": len(ages), "median": _percentile(ages, 0.5) if ages else None, "p95": _percentile(ages, 0.95) if ages else None}}


@router.get("")
def alert_latency(days: int = Query(default=7, ge=1, le=90), user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        return summary(db, user.get("tenant_id", "default"), days)
