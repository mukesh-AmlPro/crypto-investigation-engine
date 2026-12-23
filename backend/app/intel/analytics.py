"""Workspace analytics: screening results, search volume, alerts, cases and watchlist, over a period.

Every figure is counted from AMLPro's own records (audit log, search usage, alerts, cases, watchlist). Nothing is
estimated. An investigator sees their own activity; a Super Admin sees the whole tenant. The written summary is
built from the same numbers with fixed rules, so it can always be checked against the charts.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/analytics", tags=["Analytics"])

RISKY = ("Official Sanctions Match", "Verified Illicit Attribution", "High-Risk Exposure", "Suspicious / Under Review")
SEVERITIES = ("critical", "high", "medium", "low")


def _table_exists(db, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _columns(db, name: str) -> set[str]:
    return {r[1] for r in db.execute(f"PRAGMA table_info({name})").fetchall()}


def _days(start: date, n: int) -> list[str]:
    return [(start + timedelta(days=i)).isoformat() for i in range(n)]


def _screening(db, tenant: str, user_id: str | None, since: str, until: str) -> dict:
    by_status, by_network, by_day = Counter(), Counter(), Counter()
    if not _table_exists(db, "audit_log"):
        return {"by_status": {}, "by_network": {}, "by_day": {}, "total": 0, "runs": 0}
    sql = ("SELECT created_at, action, target_id, details_json FROM audit_log WHERE tenant_id=? AND created_at>=? "
           "AND created_at<? AND action IN ('screening.run','screening.transaction_run') AND outcome='success'")
    params: list = [tenant, since, until]
    if user_id:
        sql += " AND actor_user_id=?"
        params.append(user_id)
    runs = 0
    for row in db.execute(sql, params).fetchall():
        runs += 1
        try:
            details = json.loads(row["details_json"] or "{}")
        except ValueError:
            details = {}
        counts = details.get("counts") or {}
        network = (row["target_id"] or "").split(":", 1)[0] or "unknown"
        n = sum(int(v) for v in counts.values() if isinstance(v, int))
        for status, value in counts.items():
            if isinstance(value, int):
                by_status[status] += value
        by_network[network] += n
        by_day[row["created_at"][:10]] += n
    return {"by_status": dict(by_status), "by_network": dict(by_network.most_common()), "by_day": dict(by_day),
            "total": sum(by_status.values()), "runs": runs}


def _searches(db, tenant: str, user_id: str | None, since: str, until: str) -> dict:
    out = defaultdict(lambda: {"wallet": 0, "transaction": 0})
    if not _table_exists(db, "search_usage"):
        return {}
    sql = ("SELECT substr(created_at,1,10) d, metric, COUNT(*) c FROM search_usage WHERE tenant_id=? AND status='consumed' "
           "AND created_at>=? AND created_at<?")
    params: list = [tenant, since, until]
    if user_id:
        sql += " AND user_id=?"
        params.append(user_id)
    for r in db.execute(sql + " GROUP BY d, metric", params).fetchall():
        out[r["d"]]["wallet" if r["metric"] == "wallet_searches" else "transaction"] += r["c"]
    return dict(out)


def _alerts(db, tenant: str, user_id: str | None, since: str, until: str) -> dict:
    empty = {"by_severity": {}, "by_status": {}, "by_network": {}, "raised": 0, "open_now": 0, "median_hours_to_resolve": None}
    if not _table_exists(db, "monitor_alerts"):
        return empty
    scope, params = "tenant_id=?", [tenant]
    if user_id:
        scope += " AND (owner_user_id=? OR assigned_user_id=?)"
        params += [user_id, user_id]
    rows = db.execute(f"SELECT severity, status, network, created_at, resolved_at, "
                      f"json_extract(details_json,'$.muted.muted_until') AS muted_until FROM monitor_alerts WHERE {scope} "
                      "AND created_at>=? AND created_at<?", (*params, since, until)).fetchall()
    open_now = db.execute(f"SELECT COUNT(*) FROM monitor_alerts WHERE {scope} AND status!='resolved'", params).fetchone()[0]
    hours = []
    for r in rows:
        if r["resolved_at"] and not r["muted_until"]:   # a muted alert was not resolved by a person
            try:
                a = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))
                b = datetime.fromisoformat(r["resolved_at"].replace("Z", "+00:00"))
                hours.append(max(0.0, (b - a).total_seconds() / 3600))
            except ValueError:
                pass
    hours.sort()
    median = round(hours[len(hours) // 2], 1) if hours else None
    return {"by_severity": dict(Counter(r["severity"] for r in rows)), "by_status": dict(Counter(r["status"] for r in rows)),
            "by_network": dict(Counter(r["network"] for r in rows).most_common()), "raised": len(rows),
            "open_now": open_now, "median_hours_to_resolve": median}


def _cases(db, tenant: str, user_id: str | None, since: str, until: str) -> dict:
    if not _table_exists(db, "cases"):
        return {"opened": 0, "closed": 0, "by_status": {}, "by_priority": {}}
    cols = _columns(db, "cases")
    scope, params = ("tenant_id=?", [tenant]) if "tenant_id" in cols else ("1=1", [])
    if user_id and "owner_user_id" in cols:
        scope += " AND (owner_user_id=? OR assigned_user_id=?)"
        params += [user_id, user_id]
    opened = db.execute(f"SELECT status, priority FROM cases WHERE {scope} AND created_at>=? AND created_at<?",
                        (*params, since, until)).fetchall()
    closed = db.execute(f"SELECT COUNT(*) FROM cases WHERE {scope} AND closed_at>=? AND closed_at<?",
                        (*params, since, until)).fetchone()[0]
    return {"opened": len(opened), "closed": closed, "by_status": dict(Counter(r["status"] for r in opened)),
            "by_priority": dict(Counter(r["priority"] for r in opened))}


def _watchlist(db, tenant: str, user_id: str | None) -> dict:
    if not _table_exists(db, "watchlist"):
        return {}
    cols = _columns(db, "watchlist")
    where, params = [], []
    if "tenant_id" in cols:
        where.append("tenant_id=?"); params.append(tenant)
    if user_id and "owner_user_id" in cols:
        where.append("owner_user_id=?"); params.append(user_id)
    sql = "SELECT network, COUNT(*) c FROM watchlist" + (" WHERE " + " AND ".join(where) if where else "") + " GROUP BY network"
    return {r["network"]: r["c"] for r in db.execute(sql, params).fetchall()}


def _pct(now: int, before: int) -> str | None:
    if before == 0:
        return None
    change = round((now - before) / before * 100)
    return f"{'+' if change >= 0 else ''}{change}%"


def summary(current: dict, previous: dict, days: int) -> list[str]:
    lines = []
    s, p = current["screening"], previous["screening"]
    if s["total"]:
        risky = sum(s["by_status"].get(k, 0) for k in RISKY)
        change = _pct(s["total"], p["total"])
        lines.append(f"{s['total']} address result(s) screened in the last {days} days"
                     + (f" ({change} vs the previous {days} days)" if change else "") + f"; {risky} were flagged.")
        if s["by_status"].get("Official Sanctions Match"):
            lines.append(f"{s['by_status']['Official Sanctions Match']} official sanctions match(es) need documented review.")
        if s["by_network"]:
            top, n = next(iter(s["by_network"].items()))
            lines.append(f"Most screening was on {top} ({n} result(s)).")
    else:
        lines.append(f"No screening in the last {days} days.")
    a = current["alerts"]
    if a["raised"]:
        hi = a["by_severity"].get("critical", 0) + a["by_severity"].get("high", 0)
        lines.append(f"{a['raised']} alert(s) raised, {hi} high or critical; {a['open_now']} still open.")
        if a["median_hours_to_resolve"] is not None:
            lines.append(f"Median time to resolve an alert: {a['median_hours_to_resolve']} h.")
    elif a["open_now"]:
        lines.append(f"No new alerts; {a['open_now']} older alert(s) still open.")
    c = current["cases"]
    if c["opened"] or c["closed"]:
        lines.append(f"{c['opened']} case(s) opened and {c['closed']} closed.")
    return lines


def build(db, user: dict, days: int, today: date | None = None) -> dict:
    tenant = user.get("tenant_id", "default")
    team = user.get("role") == SUPER_ADMIN
    user_id = None if team else user["id"]
    today = today or datetime.now(timezone.utc).date()
    start = today - timedelta(days=days - 1)
    prev_start = start - timedelta(days=days)
    since, until, prev_since = start.isoformat(), (today + timedelta(days=1)).isoformat(), prev_start.isoformat()

    def period(a: str, b: str) -> dict:
        return {"screening": _screening(db, tenant, user_id, a, b), "searches": _searches(db, tenant, user_id, a, b),
                "alerts": _alerts(db, tenant, user_id, a, b), "cases": _cases(db, tenant, user_id, a, b)}

    current, previous = period(since, until), period(prev_since, since)
    labels = _days(start, days)
    series = [{"date": d, "wallet": current["searches"].get(d, {}).get("wallet", 0),
               "transaction": current["searches"].get(d, {}).get("transaction", 0),
               "screened": current["screening"]["by_day"].get(d, 0)} for d in labels]
    return {"scope": "team" if team else "mine", "days": days, "from": since, "to": today.isoformat(),
            "series": series, "screening": current["screening"], "alerts": current["alerts"], "cases": current["cases"],
            "watchlist": _watchlist(db, tenant, user_id),
            "previous": {"screened": previous["screening"]["total"], "alerts": previous["alerts"]["raised"],
                         "searches": sum(v["wallet"] + v["transaction"] for v in previous["searches"].values())},
            "totals": {"searches": sum(x["wallet"] + x["transaction"] for x in series),
                       "screened": current["screening"]["total"],
                       "flagged": sum(current["screening"]["by_status"].get(k, 0) for k in RISKY),
                       "alerts": current["alerts"]["raised"]},
            "summary": summary(current, previous, days),
            "note": "Counted from AMLPro's own records for this period. The summary is generated from the same numbers."}


@router.get("")
def analytics(days: int = Query(default=30, ge=7, le=180), user=Depends(get_current_user)):
    with connect() as db:
        return build(db, user, days)
