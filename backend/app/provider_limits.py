"""Provider quota exhaustion alerts (roadmap S11.7.01).

AMLPro runs on free provider tiers. When one of them starts refusing requests, the Super Admin should hear it from
AMLPro rather than from investigators. Three events are recorded per provider host:

  rate_limited      the provider answered HTTP 429/430 after AMLPro's own retries
  circuit_open      AMLPro stopped calling the host for a while after repeated failures (circuit breaker)
  budget_exhausted  one request reached AMLPro's per-request provider-call ceiling (S1.16) at this host

Events are stored in provider_limit_events, at most one row per host, kind and minute (so a burst cannot flood the
database), and only the host name is kept: no URL, query, address or key. A recording problem never affects the
request. summary() turns the last 24 hours into per-host counts and plain-language alerts for the Control centre.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

from app.db import connect

log = logging.getLogger("amlpro.provider_limits")
KINDS = ("rate_limited", "circuit_open", "budget_exhausted")
RATE_LIMIT_ALERT = 5       # rate-limited minutes in 24 hours before the host is called "exhausted"
_LAST_WRITE: dict[tuple[str, str], int] = {}
ADVICE = {
    "rate_limited": "The free tier is refusing requests. Add the provider's free API key in Control centre → Data "
                    "providers if it offers one, or lower monitoring frequency; AMLPro never moves to a paid plan.",
    "circuit_open": "AMLPro paused calls to this host after repeated failures and retries automatically; other "
                    "configured sources are used meanwhile.",
    "budget_exhausted": "A single request hit the per-request provider-call ceiling. Investigators should narrow the "
                        "search (fewer hops or pages); raise AMLPRO_PROVIDER_CALL_BUDGET_PER_REQUEST only if needed.",
}


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS provider_limit_events (
        host TEXT NOT NULL, kind TEXT NOT NULL, minute INTEGER NOT NULL, count INTEGER NOT NULL,
        created_at TEXT NOT NULL, PRIMARY KEY (host, kind, minute)) WITHOUT ROWID""")


def record(host: str, kind: str, now: float | None = None) -> None:
    """Count one event. Best effort and cheap: at most one database write per host, kind and minute per process."""
    if kind not in KINDS or not host:
        return
    now = time.time() if now is None else now
    minute = int(now // 60)
    key = (host[:120], kind)
    if _LAST_WRITE.get(key) == minute:
        return
    _LAST_WRITE[key] = minute
    try:
        with connect() as db:
            ensure_schema(db)
            db.execute("INSERT INTO provider_limit_events (host, kind, minute, count, created_at) VALUES (?,?,?,1,?) "
                       "ON CONFLICT(host, kind, minute) DO UPDATE SET count=count+1",
                       (key[0], kind, minute, datetime.fromtimestamp(now, timezone.utc).isoformat()))
            db.execute("DELETE FROM provider_limit_events WHERE minute < ?", (minute - 60 * 24 * 30,))
    except Exception as exc:  # never let bookkeeping break a provider call
        log.warning("provider limit event not recorded: %s", type(exc).__name__)


def summary(hours: int = 24, now: float | None = None) -> dict:
    from app.chains.base import breaker_state
    now = time.time() if now is None else now
    since = int(now // 60) - hours * 60
    hosts: dict[str, dict] = {}
    with connect() as db:
        ensure_schema(db)
        for row in db.execute("SELECT host, kind, COUNT(*) AS minutes, MAX(created_at) AS last_at FROM provider_limit_events "
                              "WHERE minute >= ? GROUP BY host, kind", (since,)):
            h = hosts.setdefault(row["host"], {"host": row["host"], **{k: 0 for k in KINDS}, "last_at": None})
            h[row["kind"]] = row["minutes"]
            h["last_at"] = max(filter(None, [h["last_at"], row["last_at"]]))
    for host, state in breaker_state().items():
        h = hosts.setdefault(host, {"host": host, **{k: 0 for k in KINDS}, "last_at": None})
        h["circuit_open_now"] = bool(state.get("open"))
    alerts = []
    for h in sorted(hosts.values(), key=lambda x: (-x["rate_limited"], x["host"])):
        h.setdefault("circuit_open_now", False)
        if h["rate_limited"] >= RATE_LIMIT_ALERT:
            alerts.append({"host": h["host"], "level": "exhausted", "kind": "rate_limited",
                           "message": f"{h['host']} refused requests in {h['rate_limited']} separate minutes in the last "
                                      f"{hours} hours.", "advice": ADVICE["rate_limited"]})
        elif h["rate_limited"]:
            alerts.append({"host": h["host"], "level": "warning", "kind": "rate_limited",
                           "message": f"{h['host']} rate-limited AMLPro in {h['rate_limited']} minute(s).",
                           "advice": ADVICE["rate_limited"]})
        if h["circuit_open_now"]:
            alerts.append({"host": h["host"], "level": "warning", "kind": "circuit_open",
                           "message": f"Calls to {h['host']} are paused right now.", "advice": ADVICE["circuit_open"]})
        if h["budget_exhausted"]:
            alerts.append({"host": h["host"], "level": "info", "kind": "budget_exhausted",
                           "message": f"The per-request call ceiling was reached at {h['host']} in "
                                      f"{h['budget_exhausted']} minute(s).", "advice": ADVICE["budget_exhausted"]})
    return {"window_hours": hours, "hosts": sorted(hosts.values(), key=lambda x: x["host"]), "alerts": alerts,
            "note": "Counts are minutes with at least one event, per worker process that recorded it; only host names "
                    "are stored. No paid fallback is ever used."}
