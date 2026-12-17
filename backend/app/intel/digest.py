"""Daily wallet digest (roadmap S6.19.03).

One summary per investigator of the last 24 hours on their watched wallets: new alerts by severity, the newest
alerts, alerts still open, and watches whose last check failed. Available in the app at any time
(GET /api/v1/monitoring/digest) and, when the investigator turns it on, e-mailed once per UTC day, only if there is
something to report. Built from AMLPro's own records; no provider is called.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

log = logging.getLogger("amlpro.digest")
SEVERITIES = ("critical", "high", "medium", "low")


def ensure_schema(db) -> None:
    from app.intel.monitoring import ensure_schema as monitoring_schema
    monitoring_schema(db)
    cols = {r[1] for r in db.execute("PRAGMA table_info(notification_prefs)")}
    if "digest_enabled" not in cols:
        db.execute("ALTER TABLE notification_prefs ADD COLUMN digest_enabled INTEGER NOT NULL DEFAULT 0")
    if "last_digest_on" not in cols:
        db.execute("ALTER TABLE notification_prefs ADD COLUMN last_digest_on TEXT")


def build(db, user_id: str, hours: int = 24, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(hours=hours)).isoformat()
    new = db.execute("""SELECT id, severity, alert_type, title, network, address, created_at FROM monitor_alerts
                        WHERE owner_user_id=? AND created_at>=? ORDER BY created_at DESC""", (user_id, since)).fetchall()
    by_severity = {s: 0 for s in SEVERITIES}
    for a in new:
        by_severity[a["severity"]] = by_severity.get(a["severity"], 0) + 1
    open_alerts = db.execute("SELECT COUNT(*) FROM monitor_alerts WHERE owner_user_id=? AND status='open'",
                             (user_id,)).fetchone()[0]
    watches = db.execute("""SELECT w.network, w.address, r.last_error, r.last_success_at, r.enabled FROM watchlist w
                            LEFT JOIN monitor_rules r ON r.watch_id=w.id WHERE w.owner_user_id=? AND w.kind='watch'""",
                         (user_id,)).fetchall()
    failing = [{"network": w["network"], "address": w["address"], "error": w["last_error"][:200]}
               for w in watches if w["enabled"] != 0 and w["last_error"]]
    return {"period_hours": hours, "generated_at": now.isoformat(), "watches": len(watches),
            "new_alerts": len(new), "new_by_severity": by_severity, "open_alerts": open_alerts,
            "latest": [dict(a) for a in new[:5]], "failing_watches": failing[:10],
            "has_news": bool(new or failing),
            "note": "Counted from AMLPro's own monitoring records. A quiet day means no alert was raised, not that the "
                    "wallets carry no risk."}


def text(d: dict) -> str:
    lines = [f"AMLPro daily digest ({d['period_hours']} hours to {d['generated_at'][:16]} UTC)",
             f"Watched wallets: {d['watches']}. New alerts: {d['new_alerts']} "
             f"(critical {d['new_by_severity']['critical']}, high {d['new_by_severity']['high']}, "
             f"medium {d['new_by_severity']['medium']}, low {d['new_by_severity']['low']}). Open alerts: {d['open_alerts']}."]
    for a in d["latest"]:
        lines.append(f"- [{a['severity']}] {a['title']} ({a['network']} {a['address']})")
    for w in d["failing_watches"]:
        lines.append(f"- Check failing: {w['network']} {w['address']}: {w['error']}")
    lines.append(d["note"])
    return "\n".join(lines)


def send_due(now: datetime | None = None) -> int:
    """E-mail the digest once per UTC day to investigators who turned it on, when there is something to report."""
    from app.auth import _send_email, smtp_configured
    from app.db import connect
    if not smtp_configured():
        return 0
    now = now or datetime.now(timezone.utc)
    today, sent = now.date().isoformat(), 0
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("""SELECT p.user_id, u.email FROM notification_prefs p JOIN users u ON u.id=p.user_id
                             WHERE p.digest_enabled=1 AND u.is_active=1 AND (p.last_digest_on IS NULL OR p.last_digest_on<?)""",
                          (today,)).fetchall()
        for row in rows:
            d = build(db, row["user_id"], now=now)
            db.execute("UPDATE notification_prefs SET last_digest_on=? WHERE user_id=?", (today, row["user_id"]))
            if not d["has_news"]:
                continue
            try:
                _send_email(row["email"], f"AMLPro daily digest: {d['new_alerts']} new alert(s)", text(d))
                sent += 1
            except Exception as exc:  # e-mail is best effort; the digest stays available in the app
                log.warning("digest email failed: %s", type(exc).__name__)
    return sent
