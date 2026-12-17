"""Measured alert latency per network (roadmap S6.12).

Every monitoring alert raised for an observed transfer stores alert_delay_seconds: the time from the transfer's
on-chain timestamp (as reported by the provider) to AMLPro inserting the alert. This module summarises those
measurements per network over a window (count, median, 90th percentile, worst) for the Super Admin. Alerts without
a measured delay (for example sanctions rescreening or coverage gaps) are counted separately and never estimated.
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


def summary(db, tenant_id: str, days: int = 7, now: datetime | None = None) -> dict:
    from app.intel.monitoring import ensure_schema
    ensure_schema(db)
    since = ((now or datetime.now(timezone.utc)) - timedelta(days=days)).isoformat()
    per: dict[str, dict] = {}
    for row in db.execute("SELECT network, details_json FROM monitor_alerts WHERE tenant_id=? AND created_at>=?",
                          (tenant_id, since)):
        entry = per.setdefault(row["network"], {"network": row["network"], "delays": [], "unmeasured": 0})
        try:
            delay = json.loads(row["details_json"] or "{}").get("alert_delay_seconds")
        except ValueError:
            delay = None
        if isinstance(delay, (int, float)) and delay >= 0:
            entry["delays"].append(float(delay))
        else:
            entry["unmeasured"] += 1
    networks = []
    for e in sorted(per.values(), key=lambda x: x["network"]):
        d = e.pop("delays")
        networks.append({**e, "measured": len(d), "median_seconds": _percentile(d, 0.5) if d else None,
                         "p90_seconds": _percentile(d, 0.9) if d else None, "max_seconds": round(max(d), 1) if d else None})
    return {"window_days": days, "networks": networks,
            "basis": "observed transfer timestamp (provider-reported) to AMLPro alert insertion",
            "note": "Measured only for alerts raised from an observed transfer. Provider indexing delay and the "
                    "monitoring interval are both included; nothing is estimated."}


@router.get("")
def alert_latency(days: int = Query(default=7, ge=1, le=90), user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        return summary(db, user.get("tenant_id", "default"), days)
