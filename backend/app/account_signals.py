"""Suspicious account activity detection (roadmap S1.13.01).

When a full session is created, the sign-in is compared with the same user's sign-ins of the last 90 days.
Each signal is a fact about this sign-in, not a verdict:

  new_device          a browser/operating-system family not seen for this user before
  new_network         a network (IPv4 /24, IPv6 /48) not seen for this user before
  recent_failures     3 or more failed password or MFA attempts for this account in the last 24 hours
  many_networks       active sessions from 3 or more different networks at the same time

A first sign-in (no history) builds the baseline and raises nothing. Signals are written to the audit log and
to account_security_events, which the user can read and acknowledge; a Super Admin can read them for their
organisation. Nothing is blocked automatically: an unusual sign-in is common (travel, a new laptop) and the
user or administrator decides, for example by revoking sessions. Only the network prefix and the browser family
are stored in the event, not the full address or user-agent string.
"""
from __future__ import annotations

import ipaddress
import json
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

HISTORY_DAYS = 90
FAILURE_WINDOW_HOURS = 24
FAILURE_THRESHOLD = 3
NETWORK_THRESHOLD = 3
SIGNAL_TEXT = {
    "new_device": "Sign-in from a browser or device type not seen on this account in the last 90 days",
    "new_network": "Sign-in from a network not seen on this account in the last 90 days",
    "recent_failures": "Several failed sign-in or MFA attempts on this account in the last 24 hours",
    "many_networks": "Active sessions from three or more different networks at the same time",
}


def ensure_schema(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS account_security_events (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        tenant_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        signals_json TEXT NOT NULL,
        network TEXT NOT NULL,
        device TEXT NOT NULL,
        acknowledged_at TEXT,
        acknowledged_by TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_account_security_events_user ON account_security_events(tenant_id, user_id, created_at)")


def network_of(ip: str) -> str:
    try:
        address = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return "unknown"
    prefix = 24 if address.version == 4 else 48
    return str(ipaddress.ip_network(f"{address}/{prefix}", strict=False))


def device_of(user_agent: str) -> str:
    ua = user_agent or ""
    browser = next((name for pattern, name in ((r"Edg/", "Edge"), (r"OPR/|Opera", "Opera"), (r"Firefox/", "Firefox"),
                                                (r"Chrome/|CriOS/", "Chrome"), (r"Safari/", "Safari")) if re.search(pattern, ua)),
                   "other browser")
    system = next((name for pattern, name in ((r"Android", "Android"), (r"iPhone|iPad|iOS", "iOS"),
                                               (r"Windows", "Windows"), (r"Mac OS X|Macintosh", "macOS"),
                                               (r"Linux", "Linux")) if re.search(pattern, ua)), "other system")
    return f"{browser} on {system}"


def assess(db: sqlite3.Connection, user_row, ip: str, user_agent: str, at: datetime | None = None) -> list[str]:
    """Signals for a sign-in about to be recorded; call before the new session row is inserted."""
    at = at or datetime.now(timezone.utc)
    since = (at - timedelta(days=HISTORY_DAYS)).isoformat()
    history = db.execute("SELECT ip, user_agent, revoked_at, expires_at FROM auth_sessions WHERE user_id=? AND created_at>=? "
                         "AND scope='full'", (user_row["id"], since)).fetchall()
    if not history:
        return []
    signals = []
    network, device = network_of(ip), device_of(user_agent)
    if device not in {device_of(h["user_agent"]) for h in history}:
        signals.append("new_device")
    if network not in {network_of(h["ip"]) for h in history}:
        signals.append("new_network")
    failures_since = (at - timedelta(hours=FAILURE_WINDOW_HOURS)).isoformat()
    failures = db.execute(
        "SELECT COUNT(*) FROM audit_log WHERE created_at>=? AND outcome='failure' AND "
        "((action='auth.login' AND lower(target_id)=lower(?)) OR (action='auth.mfa_verify' AND target_id=?))",
        (failures_since, user_row["email"], user_row["id"])).fetchone()[0]
    if failures >= FAILURE_THRESHOLD:
        signals.append("recent_failures")
    active = {network_of(h["ip"]) for h in history if h["revoked_at"] is None and h["expires_at"] > at.isoformat()}
    if len(active | {network}) >= NETWORK_THRESHOLD:
        signals.append("many_networks")
    return signals


def record(db: sqlite3.Connection, user_row, ip: str, user_agent: str, signals: list[str]) -> dict | None:
    if not signals:
        return None
    from app import audit
    ensure_schema(db)
    event = {"id": uuid.uuid4().hex, "created_at": datetime.now(timezone.utc).isoformat(),
             "signals": signals, "network": network_of(ip), "device": device_of(user_agent)}
    tenant = user_row["tenant_id"] if "tenant_id" in user_row.keys() else "default"
    db.execute("INSERT INTO account_security_events (id,user_id,tenant_id,created_at,signals_json,network,device) "
               "VALUES (?,?,?,?,?,?,?)", (event["id"], user_row["id"], tenant or "default", event["created_at"],
                                          json.dumps(signals), event["network"], event["device"]))
    audit.record(db, "auth.suspicious_sign_in", target_type="user", target_id=user_row["id"], tenant_id=tenant,
                 details={"signals": signals, "network": event["network"], "device": event["device"]})
    return event


def public_event(row) -> dict:
    signals = json.loads(row["signals_json"])
    return {"id": row["id"], "user_id": row["user_id"], "created_at": row["created_at"], "signals": signals,
            "explanations": [SIGNAL_TEXT.get(s, s) for s in signals], "network": row["network"], "device": row["device"],
            "acknowledged_at": row["acknowledged_at"], "acknowledged_by": row["acknowledged_by"]}
