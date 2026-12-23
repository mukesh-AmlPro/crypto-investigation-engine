"""Alert outcomes, the false-positive register (roadmap S11.6.01) and rule effectiveness (S11.6.03).

An analyst records what an alert turned out to be: confirmed (worth the review), false_positive (nothing of concern)
or undetermined. Outcomes are judgements by people, stored separately from the alert; changing one keeps the
previous value in the audit log. The Super Admin register summarises outcomes per alert type over a window. A rate
is only shown once at least MIN_JUDGED alerts of that type have a confirmed or false-positive outcome, so small
samples are never presented as a measured rate. Rule effectiveness adds, per alert type, how many alerts were
resolved and the median hours from alert to resolution, counted from the alerts' own timestamps.
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_roles
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/monitoring", tags=["Monitoring and alerts"])
admin_router = APIRouter(prefix="/api/v1/admin/quality/alert-outcomes", tags=["Monitoring and alerts"])
OUTCOMES = ("confirmed", "false_positive", "undetermined")
MIN_JUDGED = 5


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS alert_outcomes (
        alert_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, alert_type TEXT NOT NULL,
        outcome TEXT NOT NULL CHECK(outcome IN ('confirmed','false_positive','undetermined')),
        reason TEXT NOT NULL DEFAULT '', set_by TEXT NOT NULL, set_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_alert_outcomes_tenant ON alert_outcomes(tenant_id, set_at)")


class OutcomeIn(BaseModel):
    model_config = {"extra": "forbid"}
    outcome: str = Field(pattern="^(confirmed|false_positive|undetermined)$")
    reason: str = Field(default="", max_length=1000)


@router.put("/alerts/{alert_id}/outcome")
def set_outcome(alert_id: str, payload: OutcomeIn, user=Depends(get_current_user)):
    from app.intel.monitoring import _get_alert, ensure_schema as ensure_monitoring
    if payload.outcome == "false_positive" and len(payload.reason.strip()) < 5:
        raise HTTPException(status_code=422, detail="Say briefly why this is a false positive (at least 5 characters)")
    with connect() as db:
        ensure_monitoring(db)
        ensure_schema(db)
        alert = _get_alert(db, alert_id, user)
        old = db.execute("SELECT outcome FROM alert_outcomes WHERE alert_id=?", (alert_id,)).fetchone()
        now = datetime.now(timezone.utc).isoformat()
        db.execute("""INSERT INTO alert_outcomes (alert_id,tenant_id,alert_type,outcome,reason,set_by,set_at) VALUES (?,?,?,?,?,?,?)
                      ON CONFLICT(alert_id) DO UPDATE SET outcome=excluded.outcome, reason=excluded.reason,
                      set_by=excluded.set_by, set_at=excluded.set_at""",
                   (alert_id, alert["tenant_id"], alert["alert_type"], payload.outcome, payload.reason.strip(), user["email"], now))
        audit.record(db, "monitoring.alert_outcome_set", actor=user, target_type="monitor_alert", target_id=alert_id,
                     tenant_id=alert["tenant_id"], details={"outcome": payload.outcome, "previous": old[0] if old else None})
    return {"alert_id": alert_id, "outcome": payload.outcome, "set_at": now}


def _median(values: list) -> float | None:
    if not values:
        return None
    v = sorted(values)
    m = len(v) // 2
    return round(v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2, 1)


def register(db, tenant_id: str, days: int = 90) -> dict:
    from app.intel.monitoring import ensure_schema as ensure_monitoring
    ensure_monitoring(db)
    ensure_schema(db)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    raised = {r[0]: r[1] for r in db.execute("SELECT alert_type, COUNT(*) FROM monitor_alerts WHERE tenant_id=? AND created_at>=? "
                                             "GROUP BY alert_type", (tenant_id, since))}
    judged: dict[str, dict] = {}
    for r in db.execute("""SELECT o.alert_type, o.outcome, COUNT(*) FROM alert_outcomes o JOIN monitor_alerts a ON a.id=o.alert_id
                           WHERE o.tenant_id=? AND a.created_at>=? GROUP BY o.alert_type, o.outcome""", (tenant_id, since)):
        judged.setdefault(r[0], {k: 0 for k in OUTCOMES})[r[1]] = r[2]
    resolve_hours: dict[str, list] = {}
    for r in db.execute("SELECT alert_type, created_at, resolved_at FROM monitor_alerts WHERE tenant_id=? AND created_at>=? "
                        "AND status='resolved' AND resolved_at IS NOT NULL "
                        "AND json_extract(details_json,'$.muted.muted_until') IS NULL", (tenant_id, since)):
        try:
            h = (datetime.fromisoformat(r[2]) - datetime.fromisoformat(r[1])).total_seconds() / 3600
        except (TypeError, ValueError):
            continue
        if h >= 0:
            resolve_hours.setdefault(r[0], []).append(h)
    items = []
    for t in sorted(set(raised) | set(judged)):
        c = judged.get(t, {k: 0 for k in OUTCOMES})
        n = c["confirmed"] + c["false_positive"]
        items.append({"alert_type": t, "raised": raised.get(t, 0), **c, "without_outcome": max(0, raised.get(t, 0) - sum(c.values())),
                      "false_positive_rate": round(c["false_positive"] / n, 3) if n >= MIN_JUDGED else None,
                      "rate_note": None if n >= MIN_JUDGED else f"Not enough judged alerts yet (needs {MIN_JUDGED}, has {n})",
                      "resolved": len(resolve_hours.get(t, [])),
                      "median_hours_to_resolve": _median(resolve_hours.get(t, []))})
    return {"days": days, "min_judged": MIN_JUDGED, "items": items,
            "note": "Outcomes are analysts' judgements. Alerts without an outcome are not counted in any rate."}


@admin_router.get("")
def outcome_register(days: int = Query(default=90, ge=1, le=365), user=Depends(require_roles(SUPER_ADMIN))):
    with connect() as db:
        return register(db, user.get("tenant_id", "default"), days)
