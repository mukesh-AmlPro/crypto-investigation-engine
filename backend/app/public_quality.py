"""Independent quality and impact page (roadmap S11.8).

GET /api/v1/public/quality publishes a few measured, platform-wide figures for the last 30 days, computed from
AMLPro's own records at request time: alert delay (median and 95th percentile, from alerts that carry a measured
delay), the analyst-judged false-positive rate of alerts, and the share of stored evidence files that passed their
last integrity check. Aggregates only: no tenant, case, address or user is identified, and a figure is withheld
(shown as not enough data) until it rests on at least MIN_SAMPLE observations. Nothing is estimated or benchmarked
against other products.
"""
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter

from app.db import connect

router = APIRouter(prefix="/api/v1/public", tags=["Public website"])
MIN_SAMPLE = 20
DAYS = 30


def _pct(values, p):
    v = sorted(values)
    k = (len(v) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return round(v[lo] + (v[hi] - v[lo]) * (k - lo), 1)


def _t(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None


def figures(db) -> dict:
    since = (datetime.now(timezone.utc) - timedelta(days=DAYS)).isoformat()
    out = {}
    delays = []
    if _t(db, "monitor_alerts"):
        for (d,) in db.execute("SELECT details_json FROM monitor_alerts WHERE created_at>=?", (since,)):
            try:
                v = json.loads(d or "{}").get("alert_delay_seconds")
            except ValueError:
                v = None
            if isinstance(v, (int, float)) and v >= 0:
                delays.append(float(v))
    out["alert_delay_seconds"] = ({"median": _pct(delays, 0.5), "p95": _pct(delays, 0.95), "sample": len(delays)}
                                  if len(delays) >= MIN_SAMPLE else {"sample": len(delays), "status": "not enough data"})
    if _t(db, "alert_outcomes"):
        c = dict(db.execute("SELECT outcome, COUNT(*) FROM alert_outcomes WHERE set_at>=? GROUP BY outcome", (since,)).fetchall())
        n = c.get("confirmed", 0) + c.get("false_positive", 0)
        out["alert_false_positive_rate"] = ({"rate": round(c.get("false_positive", 0) / n, 3), "sample": n}
                                            if n >= MIN_SAMPLE else {"sample": n, "status": "not enough data"})
    else:
        out["alert_false_positive_rate"] = {"sample": 0, "status": "not enough data"}
    if _t(db, "evidence_files"):
        total, ok = db.execute("SELECT COUNT(*), SUM(CASE WHEN coalesce(last_verification_result,'')='intact' THEN 1 ELSE 0 END) "
                               "FROM evidence_files WHERE deleted_at IS NULL").fetchone()
        out["evidence_integrity_pass_rate"] = ({"rate": round((ok or 0) / total, 4), "sample": total}
                                               if total >= MIN_SAMPLE else {"sample": total, "status": "not enough data"})
    else:
        out["evidence_integrity_pass_rate"] = {"sample": 0, "status": "not enough data"}
    return out


@router.get("/quality")
def public_quality():
    with connect() as db:
        f = {k: v for k, v in figures(db).items() if v.get("status") != "not enough data"}
    return {"window_days": DAYS, "min_sample": MIN_SAMPLE, "figures": f, "generated_at": datetime.now(timezone.utc).isoformat(),
            "note": "Measured from AMLPro's own records across all workspaces, aggregates only. Figures below the minimum "
                    "sample are withheld. Alert outcomes are analysts' judgements."}
