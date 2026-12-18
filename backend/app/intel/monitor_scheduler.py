"""Adaptive, quota-aware monitoring schedule (roadmap S6.15).

The scheduled monitoring cycle used to check every enabled watch in creation order. On free provider tiers that
spends the same quota on a dormant wallet as on a wallet with an open critical alert, and keeps calling a provider
that is already refusing requests. Each scheduled cycle is now planned first:

  priority  watches with open critical/high alerts, then recent failures, then recent activity, then the rest
  quiet     a watch with no activity for AMLPRO_MONITOR_QUIET_DAYS (default 30) is checked at most every
            AMLPRO_MONITOR_QUIET_INTERVAL_MINUTES (default 360); new watches and watches never checked always run
  paused    a watch whose network's provider host is paused by the circuit breaker is deferred to a later cycle
  budget    at most AMLPRO_MONITOR_MAX_CHECKS_PER_NETWORK (default 50) checks per network per cycle

Deferred watches are reported with their reason; nothing is dropped, and checkpoints plus missed-transfer
reconciliation (S6.19.02) recover anything a deferral delays. Manual runs and block-event runs are not planned:
they check what was asked.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit


def _env_int(name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(os.getenv(name, "").strip() or default)))
    except ValueError:
        return default


def settings() -> dict:
    return {"quiet_days": _env_int("AMLPRO_MONITOR_QUIET_DAYS", 30, 1, 3650),
            "quiet_interval_minutes": _env_int("AMLPRO_MONITOR_QUIET_INTERVAL_MINUTES", 360, 5, 10080),
            "max_checks_per_network": _env_int("AMLPRO_MONITOR_MAX_CHECKS_PER_NETWORK", 50, 1, 10000)}


def _ts(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")) if v else None
    except ValueError:
        return None


def _paused_networks(networks: set[str]) -> set[str]:
    from app.chains.base import breaker_state
    from app.chains.registry import get_adapter
    open_hosts = {h for h, s in breaker_state().items() if s.get("open")}
    paused = set()
    for net in networks:
        try:
            adapter = get_adapter(net)
        except Exception:  # noqa: BLE001
            continue
        hosts = {urlsplit(u).hostname for u in [getattr(adapter, "base_url", "") or "",
                                                 getattr(adapter, "history_url", "") or ""] if u}
        if hosts and hosts <= open_hosts | {None}:
            paused.add(net)
    return paused


def plan(db, watch_ids: list[str], now: datetime | None = None) -> dict:
    """Order watches by priority and defer the ones this cycle should skip. Returns {'run': [...], 'deferred': [...]}."""
    from app.intel import monitor_behaviour
    monitor_behaviour.ensure_schema(db)
    cfg, now = settings(), now or datetime.now(timezone.utc)
    if not watch_ids:
        return {"run": [], "deferred": [], "settings": cfg}
    marks = ",".join("?" * len(watch_ids))
    rows = db.execute(f"""SELECT w.id, w.network, w.created_at, r.last_checked_at, r.last_error, r.baseline_done,
                                 b.last_activity_at,
                                 (SELECT COUNT(*) FROM monitor_alerts a WHERE a.watch_id=w.id AND a.status!='resolved'
                                    AND a.severity IN ('critical','high')) AS serious_open
                          FROM watchlist w LEFT JOIN monitor_rules r ON r.watch_id=w.id
                          LEFT JOIN monitor_behaviour_state b ON b.watch_id=w.id WHERE w.id IN ({marks})""",
                      watch_ids).fetchall()
    paused = _paused_networks({r["network"] for r in rows})

    def rank(r):
        activity = _ts(r["last_activity_at"])
        return (0 if r["serious_open"] else 1, 0 if r["last_error"] else 1,
                -(activity.timestamp() if activity else 0), r["created_at"] or "")

    run, deferred, per_network = [], [], {}
    for r in sorted(rows, key=rank):
        if r["network"] in paused:
            deferred.append({"watch_id": r["id"], "network": r["network"], "reason": "provider paused after repeated failures"})
            continue
        activity, checked = _ts(r["last_activity_at"]), _ts(r["last_checked_at"])
        quiet = (r["baseline_done"] and not r["serious_open"] and not r["last_error"] and checked is not None
                 and (activity is None or now - activity >= timedelta(days=cfg["quiet_days"])))
        if quiet and now - checked < timedelta(minutes=cfg["quiet_interval_minutes"]):
            deferred.append({"watch_id": r["id"], "network": r["network"], "reason": "quiet wallet: checked on a slower cycle"})
            continue
        if per_network.get(r["network"], 0) >= cfg["max_checks_per_network"]:
            deferred.append({"watch_id": r["id"], "network": r["network"], "reason": "network check budget for this cycle used"})
            continue
        per_network[r["network"]] = per_network.get(r["network"], 0) + 1
        run.append(r["id"])
    return {"run": run, "deferred": deferred, "settings": cfg}
