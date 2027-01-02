"""One e-mail to the Super Admins when something that AMLPro rests on stops, and one when it works again (final roadmap S04-09, R05-04).

A notice has a key. It is sent once when the trouble begins and once when it ends, never again in between. It goes through the same provider as sign-in codes; without
one the trouble still shows on the admin pages. It holds no address, no case and no customer.
"""
from __future__ import annotations

import logging
import shutil
from datetime import datetime, timezone

from app import audit
from app.db import connect, database_path
from app.roles import SUPER_ADMIN

log = logging.getLogger("amlpro.notice")
LOW_DISK = 0.10      # of the volume
FAILURES = 2


def ensure_schema(db) -> None:
    db.execute("CREATE TABLE IF NOT EXISTS operator_notices (key TEXT PRIMARY KEY, subject TEXT NOT NULL, began_at TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0)")


def _mail(subject: str, text: str) -> int:
    from app.auth import _send_email, smtp_configured
    if not smtp_configured():
        return 0
    with connect() as db:
        people = [r[0] for r in db.execute("SELECT email FROM users WHERE role=? AND is_active=1", (SUPER_ADMIN,))]
    sent = 0
    for email in people:
        try:
            _send_email(email, subject, text)
            sent += 1
        except Exception as exc:  # noqa: BLE001 - the notice is best effort; the admin pages show the same
            log.warning("operator notice failed: %s", type(exc).__name__)
    return sent


def report(key: str, trouble: bool, subject: str, text: str) -> str | None:
    """Begin, go on with or end a notice. Returns "began" or "ended" when one of the two e-mails was due."""
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_schema(db)
        if trouble:
            new = db.execute("INSERT OR IGNORE INTO operator_notices (key, subject, began_at) VALUES (?,?,?)", (key, subject, now)).rowcount
            began = now
        else:
            row = db.execute("SELECT began_at, subject FROM operator_notices WHERE key=?", (key,)).fetchone()
            new = db.execute("DELETE FROM operator_notices WHERE key=?", (key,)).rowcount
            began, subject = (row["began_at"], row["subject"]) if row else (now, subject)
        if new:
            audit.record(db, "system.notice_began" if trouble else "system.notice_ended", actor={"email": "system:notice"}, target_type="notice", target_id=key, details={"began_at": began})
    if not new:
        return None
    if trouble:
        sent = _mail(f"AMLPro: {subject}", f"{text}\n\nYou get one more e-mail when this is over.")
        with connect() as db:
            db.execute("UPDATE operator_notices SET sent=? WHERE key=?", (sent, key))
        return "began"
    _mail(f"AMLPro: over: {subject}", f"This works again. It began at {began[:16].replace('T', ' ')} UTC.")
    return "ended"


def open_notices(db) -> list[dict]:
    ensure_schema(db)
    return [dict(r) for r in db.execute("SELECT key, subject, began_at, sent FROM operator_notices ORDER BY began_at")]


def sanctions_list() -> str | None:
    from app.intel import sanctions
    with connect() as db:
        failed = sanctions.failures_in_a_row(db)
        last = sanctions.list_info(db)["last_successful_sync"]
    return report("sanctions-list", failed >= FAILURES, "the OFAC list could not be refreshed",
                  f"The last {failed} tries to read the OFAC list failed. Screening goes on with the list of {(last or 'never')[:16].replace('T', ' ')} UTC.")


def disk() -> str | None:
    use = shutil.disk_usage(database_path().parent)
    return report("low-disk", use.free < use.total * LOW_DISK, "little room is left on the volume",
                  f"{use.free / 1e9:.1f} GB of {use.total / 1e9:.1f} GB are free. Imports and backups stop before the volume is full. Delete old backups or exports that you no longer need.")


def networks() -> str | None:
    """Every network that AMLPro checks is down at once: that is our side or the connection, not one source."""
    from app.chains.health import ensure_health_schema
    with connect() as db:
        ensure_health_schema(db)
        checked = [r[0] for r in db.execute("SELECT status FROM network_health")]
    down = [status for status in checked if status == "OFFLINE"]
    return report("networks", len(checked) >= 5 and len(down) * 2 >= len(checked), "half of the networks or more cannot be read",
                  f"{len(down)} of {len(checked)} networks failed their last check.")
