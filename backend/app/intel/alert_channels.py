"""Alert delivery channels: Slack, Discord, Microsoft Teams (S6.18.03), Telegram and signed webhooks.

Each user adds their own channels. The target (webhook URL or bot token) is a secret: it is stored encrypted,
never returned by the API (only a short hint), and never written to logs or the audit trail.

Outbound rules (docs/SECURITY_BOUNDARIES.md, "User-supplied URLs"):
* Slack, Discord and Telegram targets must be on the provider's own host.
* Microsoft Teams targets are links of its Workflows app, on Microsoft's Power Automate hosts. The older connector links were
  switched off by Microsoft in May 2026 and are refused with that reason. A link is a secret: it holds its own key.
* A generic webhook must be https on port 443 with no credentials in the URL; its host must not be, or resolve
  to, a private, loopback, link-local or reserved address. Redirects are not followed.
* Generic webhooks are signed: X-AMLPro-Signature = sha256=HMAC(signing secret, timestamp + "." + body).
  The signing secret is shown once, when the channel is created.

Messages leave from a saved queue (final roadmap M03-06, M04-03): the alert and one row for each message are saved first, and nothing is
sent before that commit. A message that was being sent when the server stopped is sent again and says that it can be a repeat. The in-app
alert always exists; a message that failed for good stays in the list of failed deliveries.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import socket
import time
import uuid
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.base import now_iso
from app.crypto_utils import decrypt_text, encrypt_text
from app.db import connect
from app.provider_config import private_url_host

log = logging.getLogger("amlpro.alerts")
router = APIRouter(prefix="/monitoring/channels", tags=["Monitoring and alerts"])

KINDS = ("slack", "discord", "teams", "telegram", "webhook")
TEAMS_HOSTS = (".logic.azure.com", ".api.powerplatform.com")  # each organisation has its own name below these
SEVERITY = {"low": 1, "medium": 2, "high": 3, "critical": 4}
MAX_CHANNELS = 10
TIMEOUT = 6.0
SLACK_RE = re.compile(r"^https://hooks\.slack\.com/services/[A-Za-z0-9/_-]{20,200}$")
DISCORD_RE = re.compile(r"^https://(?:discord\.com|discordapp\.com)/api/webhooks/\d{5,25}/[A-Za-z0-9_-]{20,120}$")
TELEGRAM_TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,60}$")
TELEGRAM_CHAT_RE = re.compile(r"^(-?\d{3,20}|@[A-Za-z][A-Za-z0-9_]{4,31})$")
TELEGRAM_API = "https://api.telegram.org"


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS alert_channels (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL,
        config_enc TEXT NOT NULL, hint TEXT NOT NULL, min_severity TEXT NOT NULL DEFAULT 'high',
        enabled INTEGER NOT NULL DEFAULT 1, last_status TEXT, last_sent_at TEXT, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_alert_channels_user ON alert_channels(user_id)")
    if "brief" not in {r[1] for r in db.execute("PRAGMA table_info(alert_channels)")}:
        db.execute("ALTER TABLE alert_channels ADD COLUMN brief INTEGER NOT NULL DEFAULT 0")


# ------------------------------------------------------------------------------------------- validation

def teams_url(url: str) -> str:
    if ".webhook.office.com" in url or "outlook.office" in url:
        raise ValueError("Microsoft switched these connector links off in May 2026. In Teams, make a link with a webhook template of the Workflows app")
    url = public_webhook_url(url, longest=1500)
    parts = urlsplit(url)
    if not (parts.hostname or "").lower().endswith(TEAMS_HOSTS) or "/workflows/" not in parts.path or "sig=" not in parts.query:
        raise ValueError("Paste the link that the Teams Workflows app gives (it holds /workflows/ and sig=)")
    return url


def public_webhook_url(url: str, longest: int = 500) -> str:
    """Shape and host checks for a generic webhook. DNS is checked again at send time."""
    url = (url or "").strip()
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("Webhook URL must start with https://")
    if parts.username or parts.password:
        raise ValueError("Webhook URL must not contain a user name or password")
    if parts.port not in (None, 443):
        raise ValueError("Webhook URL must use the standard https port")
    if private_url_host(parts.hostname):
        raise ValueError("Webhook URL must point to a public host")
    if len(url) > longest or any(c.isspace() for c in url):
        raise ValueError("Webhook URL is not valid")
    return url


def resolves_public(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    addresses = {info[4][0] for info in infos}
    return bool(addresses) and not any(private_url_host(a) for a in addresses)


def build_config(kind: str, target: str, chat_id: str | None) -> tuple[dict, str]:
    target = (target or "").strip()
    if kind == "slack":
        if not SLACK_RE.fullmatch(target):
            raise ValueError("Paste a Slack incoming-webhook URL (https://hooks.slack.com/services/…)")
        return {"url": target}, "hooks.slack.com/…" + target[-4:]
    if kind == "discord":
        if not DISCORD_RE.fullmatch(target):
            raise ValueError("Paste a Discord webhook URL (https://discord.com/api/webhooks/…)")
        return {"url": target}, "discord.com/…" + target[-4:]
    if kind == "teams":
        return {"url": teams_url(target)}, "Microsoft Teams workflow"
    if kind == "telegram":
        chat = (chat_id or "").strip()
        if not TELEGRAM_TOKEN_RE.fullmatch(target):
            raise ValueError("Paste the bot token from @BotFather (digits:letters)")
        if not TELEGRAM_CHAT_RE.fullmatch(chat):
            raise ValueError("Enter the chat ID (a number, or @channelname)")
        return {"token": target, "chat_id": chat}, f"bot …{target[-4:]} → {chat}"
    url = public_webhook_url(target)
    host = urlsplit(url).hostname
    return {"url": url, "signing_secret": secrets.token_urlsafe(32)}, f"{host}/…"


# --------------------------------------------------------------------------------------------- delivery

REPEAT = "This message can be a repeat: the server stopped while it was being sent."


def alert_link(alert: dict) -> str:
    from app.intel.monitoring import dashboard_url
    base = dashboard_url()
    return f"{base}?alert={alert['id']}#watchlist" if base and alert.get("id") else ""


def alert_text(alert: dict) -> str:
    """The title, network, address and transaction of the alert, never its details, labels or notes. A brief channel gets the severity and a link only (M03-07)."""
    if alert.get("brief"):
        return (f"AMLPro: a new alert ({str(alert.get('severity', '')).upper()}).\n{alert_link(alert) or 'Open AMLPro → Watchlist → Alerts to review it.'}"
                + (f"\n{REPEAT}" if alert.get("may_repeat") else ""))
    return (f"AMLPro alert ({str(alert.get('severity', '')).upper()}): {alert.get('title', '')}\n"
            f"Network: {alert.get('network', '')}\nAddress: {alert.get('address', '')}\n"
            f"Transaction: {alert.get('tx_hash') or '-'}\nOpen AMLPro → Watchlist → Alerts to review it."
            + (f"\n{REPEAT}" if alert.get("may_repeat") else ""))


def teams_card(alert: dict) -> dict:
    """An Adaptive Card. TextBlock reads a little Markdown, so the characters that could make a link are taken out of alert data."""
    lines = [re.sub(r"[\[\]()<>*_`]", " ", line) for line in alert_text(alert).split("\n")]
    return {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None, "content": {
        "type": "AdaptiveCard", "version": "1.4",
        "body": [{"type": "TextBlock", "text": line[:500], "wrap": True, **({"weight": "Bolder"} if i == 0 else {})} for i, line in enumerate(lines)]}}]}


def alert_payload(alert: dict) -> dict:
    keys = ("id", "severity", "created_at") if alert.get("brief") else ("id", "alert_type", "severity", "title", "network", "address", "tx_hash", "created_at")
    return {"event": "monitoring.alert", **{k: alert.get(k) for k in keys}, **({"may_repeat": True} if alert.get("may_repeat") else {})}


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def send(kind: str, config: dict, alert: dict, client: httpx.Client | None = None) -> str:
    """Deliver one alert. Returns 'ok' or a short error string (never the target)."""
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT, follow_redirects=False)
    try:
        if kind == "slack":
            r = client.post(config["url"], json={"text": alert_text(alert)})
        elif kind == "discord":
            r = client.post(config["url"], json={"content": alert_text(alert)[:1900]})
        elif kind == "teams":
            if not resolves_public(urlsplit(config["url"]).hostname or ""):
                return "error: webhook host does not resolve to a public address"
            r = client.post(config["url"], json=teams_card(alert))
        elif kind == "telegram":
            r = client.post(f"{TELEGRAM_API}/bot{config['token']}/sendMessage",
                            json={"chat_id": config["chat_id"], "text": alert_text(alert), "disable_web_page_preview": True})
        else:
            host = urlsplit(config["url"]).hostname or ""
            if not resolves_public(host):
                return "error: webhook host does not resolve to a public address"
            body = json.dumps(alert_payload(alert), separators=(",", ":"), default=str).encode()
            ts = str(int(time.time()))
            r = client.post(config["url"], content=body, headers={
                "Content-Type": "application/json", "User-Agent": "AMLPro-Alerts/1",
                "X-AMLPro-Timestamp": ts, "X-AMLPro-Signature": sign(config["signing_secret"], ts, body)})
        return "ok" if 200 <= r.status_code < 300 else f"error: HTTP {r.status_code}"
    except httpx.HTTPError as exc:
        return f"error: {type(exc).__name__}"
    finally:
        if own:
            client.close()


RETRY_DELAYS_SECONDS = (60, 300, 1800)   # S6.18: up to three retries after the first attempt
LEASE_SECONDS = 120      # a message that is being sent belongs to one sender for this long
EMAIL = "email"          # the row of the e-mail to the owner of the alert


def _ensure_delivery_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS alert_deliveries (
        alert_id TEXT NOT NULL, channel_id TEXT NOT NULL, attempts INTEGER NOT NULL, status TEXT NOT NULL,
        last_attempt_at TEXT NOT NULL, next_retry_at TEXT, delivered_at TEXT, PRIMARY KEY (alert_id, channel_id))""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_alert_deliveries_due ON alert_deliveries(next_retry_at)")


def _transient(status: str) -> bool:
    """Worth retrying: network errors, timeouts, rate limits and server errors; not refused or invalid targets."""
    m = re.match(r"error: HTTP (\d{3})", status)
    if m:
        code = int(m.group(1))
        return code == 429 or code >= 500
    return status.startswith("error: ") and "does not resolve" not in status and "refused" not in status


def _record_delivery(db, alert_id: str, channel_id: str, status: str) -> None:
    _ensure_delivery_schema(db)
    row = db.execute("SELECT attempts FROM alert_deliveries WHERE alert_id=? AND channel_id=?", (alert_id, channel_id)).fetchone()
    attempts = (row["attempts"] if row else 0) + 1
    stamp = now_iso()
    retry_at = None
    if status != "ok" and _transient(status) and attempts <= len(RETRY_DELAYS_SECONDS):
        retry_at = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + RETRY_DELAYS_SECONDS[attempts - 1]))
    db.execute("""INSERT INTO alert_deliveries (alert_id, channel_id, attempts, status, last_attempt_at, next_retry_at, delivered_at)
                  VALUES (?,?,?,?,?,?,?) ON CONFLICT(alert_id, channel_id) DO UPDATE SET attempts=excluded.attempts,
                  status=excluded.status, last_attempt_at=excluded.last_attempt_at, next_retry_at=excluded.next_retry_at,
                  delivered_at=COALESCE(alert_deliveries.delivered_at, excluded.delivered_at)""",
               (alert_id, channel_id, attempts, status, stamp, retry_at, stamp if status == "ok" else None))


def _time(now: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now))


def _queue(db, alert_id: str, channel_id: str) -> None:
    _ensure_delivery_schema(db)
    stamp = _time(time.time())
    db.execute("INSERT OR IGNORE INTO alert_deliveries (alert_id, channel_id, attempts, status, last_attempt_at, next_retry_at) VALUES (?,?,0,'queued',?,?)",
               (alert_id, channel_id, stamp, stamp))
    db.after_commit(send_due)


def _claim(now: float) -> tuple | None:
    """Take the next message that is due, and save that it is being sent before anything leaves."""
    with connect() as db:
        ensure_schema(db)
        _ensure_delivery_schema(db)
        db.execute("BEGIN IMMEDIATE")
        item = db.execute("""SELECT alert_id, channel_id, status FROM alert_deliveries WHERE next_retry_at IS NOT NULL AND next_retry_at<=? AND delivered_at IS NULL
                             ORDER BY next_retry_at, alert_id, channel_id LIMIT 1""", (_time(now),)).fetchone()
        if item is None:
            return None
        key = (item["alert_id"], item["channel_id"])
        alert = db.execute("SELECT * FROM monitor_alerts WHERE id=?", key[:1]).fetchone()
        channel = None if key[1] == EMAIL else db.execute("SELECT * FROM alert_channels WHERE id=? AND enabled=1", key[1:]).fetchone()
        if alert is None or (channel is None and key[1] != EMAIL):
            db.execute("UPDATE alert_deliveries SET next_retry_at=NULL, status='abandoned: channel or alert removed' WHERE alert_id=? AND channel_id=?", key)
            return key, None, None
        db.execute("UPDATE alert_deliveries SET status='sending', next_retry_at=? WHERE alert_id=? AND channel_id=?", (_time(max(now, time.time()) + LEASE_SECONDS), *key))
        return key, {**dict(alert), **({"may_repeat": True} if item["status"] == "sending" else {}), "brief": bool(channel and channel["brief"])}, channel and dict(channel)


def send_due(client: httpx.Client | None = None, now: float | None = None) -> int:
    """Send every queued message that is due, each outside a database transaction. Called after the commit that raised the alert and by the monitoring loop."""
    sent = 0
    for _ in range(500):
        found = _claim(time.time() if now is None else now)
        if found is None:
            break
        key, alert, channel = found
        if alert is None:
            continue
        try:
            if channel:
                status = send(channel["kind"], json.loads(decrypt_text(channel["config_enc"])), alert, client)
            else:
                from app.intel.monitoring import send_alert_email
                status = send_alert_email(alert)
        except Exception as exc:  # noqa: BLE001 - a broken channel must not stop monitoring
            status = f"error: {type(exc).__name__}"
        if status != "ok":
            log.warning("alert channel %s delivery failed: %s", key[1], status)
        with connect() as db:
            _record_delivery(db, *key, status)
            if channel:
                db.execute("UPDATE alert_channels SET last_status=?, last_sent_at=? WHERE id=?", (status, now_iso(), channel["id"]))
        sent += status == "ok"
    return sent


retry_due = send_due


def deliveries_for(db, alert_id: str) -> list[dict]:
    _ensure_delivery_schema(db)
    ensure_schema(db)
    rows = db.execute("""SELECT d.*, c.kind, c.label FROM alert_deliveries d LEFT JOIN alert_channels c ON c.id=d.channel_id
                         WHERE d.alert_id=? ORDER BY c.label""", (alert_id,)).fetchall()
    return [{"channel": r["label"] or r["kind"] or ("E-mail" if r["channel_id"] == EMAIL else "removed channel"), "kind": r["kind"] or (EMAIL if r["channel_id"] == EMAIL else None), "attempts": r["attempts"],
             "status": r["status"], "last_attempt_at": r["last_attempt_at"], "next_retry_at": r["next_retry_at"],
             "delivered_at": r["delivered_at"]} for r in rows]


def deliver(db, owner_user_id: str, alert: dict, kinds: tuple | None = None) -> int:
    """Queue an alert for every enabled channel of its owner at or above the channel's severity (only channels of `kinds` if given). It is sent after the commit."""
    ensure_schema(db)
    from app.features import is_enabled  # switched off by the Super Admin → in-app alerts only
    if not is_enabled(db, alert.get("tenant_id") or "default", "alert_channels"):
        return 0
    rows = db.execute("SELECT * FROM alert_channels WHERE user_id=? AND enabled=1", (owner_user_id,)).fetchall()
    wanted = [r for r in rows if SEVERITY.get(alert.get("severity"), 0) >= SEVERITY.get(r["min_severity"], 3) and (not kinds or r["kind"] in kinds)]
    for row in wanted:
        _queue(db, alert["id"], row["id"])
    return len(wanted)


def failed(db, tenant_id: str, limit: int = 100) -> dict:
    """Messages that will not be tried again, newest first. Neither the target nor the text of the message is shown."""
    ensure_schema(db)
    _ensure_delivery_schema(db)
    where = "FROM alert_deliveries d JOIN monitor_alerts a ON a.id=d.alert_id LEFT JOIN alert_channels c ON c.id=d.channel_id LEFT JOIN users u ON u.id=a.owner_user_id WHERE a.tenant_id=? AND d.delivered_at IS NULL"
    rows = db.execute(f"""SELECT d.alert_id, a.title, a.severity, a.created_at, CASE WHEN d.channel_id='{EMAIL}' THEN 'email' ELSE c.kind END AS kind, c.label, u.email AS owner,
                          d.attempts, d.status, d.last_attempt_at {where} AND d.next_retry_at IS NULL ORDER BY d.last_attempt_at DESC, d.alert_id LIMIT ?""", (tenant_id, limit)).fetchall()
    total, waiting = (db.execute(f"SELECT COUNT(*) {where} AND d.next_retry_at IS {x}", (tenant_id,)).fetchone()[0] for x in ("NULL", "NOT NULL"))
    return {"items": [dict(r) for r in rows], "failed": total, "waiting": waiting,
            "note": "The alerts themselves are all in AMLPro. These messages about them did not arrive: the channel refused them, or every retry failed."}


# ----------------------------------------------------------------------------------------------- routes

class ChannelIn(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str = Field(pattern="^(slack|discord|teams|telegram|webhook)$")
    label: str = Field(default="", max_length=60)
    target: str = Field(min_length=10, max_length=500)
    chat_id: str | None = Field(default=None, max_length=40)
    min_severity: str = Field(default="high", pattern="^(low|medium|high|critical)$")
    brief: bool = False      # only the severity and a link leave AMLPro


class ChannelPatch(BaseModel):
    model_config = {"extra": "forbid"}
    label: str | None = Field(default=None, max_length=60)
    min_severity: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")
    enabled: bool | None = None
    brief: bool | None = None


def public(row) -> dict:
    return {"id": row["id"], "kind": row["kind"], "label": row["label"], "hint": row["hint"],
            "min_severity": row["min_severity"], "enabled": bool(row["enabled"]), "brief": bool(row["brief"]), "last_status": row["last_status"],
            "last_sent_at": row["last_sent_at"], "created_at": row["created_at"]}


def own_channel(db, user, channel_id: str):
    row = db.execute("SELECT * FROM alert_channels WHERE id=? AND user_id=? AND tenant_id=?",
                     (channel_id, user["id"], user.get("tenant_id", "default"))).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Channel not found")
    return row


@router.get("")
def list_channels(user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("SELECT * FROM alert_channels WHERE user_id=? ORDER BY created_at", (user["id"],)).fetchall()
    return {"channels": [public(r) for r in rows], "kinds": list(KINDS), "max": MAX_CHANNELS}


@router.post("", status_code=201)
def add_channel(payload: ChannelIn, user=Depends(get_current_user)):
    try:
        config, hint = build_config(payload.kind, payload.target, payload.chat_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    label = (payload.label or "").strip() or payload.kind.capitalize()
    row = {"id": str(uuid.uuid4()), "tenant_id": user.get("tenant_id", "default"), "user_id": user["id"],
           "kind": payload.kind, "label": label, "config_enc": encrypt_text(json.dumps(config)), "hint": hint,
           "min_severity": payload.min_severity, "brief": int(payload.brief), "created_at": now_iso()}
    with connect() as db:
        ensure_schema(db)
        count = db.execute("SELECT COUNT(*) FROM alert_channels WHERE user_id=?", (user["id"],)).fetchone()[0]
        if count >= MAX_CHANNELS:
            raise HTTPException(status_code=409, detail=f"At most {MAX_CHANNELS} channels per user")
        db.execute("""INSERT INTO alert_channels (id,tenant_id,user_id,kind,label,config_enc,hint,min_severity,brief,created_at)
                      VALUES (:id,:tenant_id,:user_id,:kind,:label,:config_enc,:hint,:min_severity,:brief,:created_at)""", row)
        audit.record(db, "monitoring.channel_added", actor=user, target_type="alert_channel", target_id=row["id"],
                     details={"kind": payload.kind, "min_severity": payload.min_severity})
        saved = db.execute("SELECT * FROM alert_channels WHERE id=?", (row["id"],)).fetchone()
    out = public(saved)
    if payload.kind == "webhook":
        out["signing_secret"] = config["signing_secret"]
        out["signing_note"] = ("Shown once. Verify X-AMLPro-Signature = sha256=HMAC-SHA256(secret, "
                               "X-AMLPro-Timestamp + '.' + raw body).")
    return out


@router.patch("/{channel_id}")
def update_channel(channel_id: str, payload: ChannelPatch, user=Depends(get_current_user)):
    changes = payload.model_dump(exclude_none=True)
    with connect() as db:
        ensure_schema(db)
        own_channel(db, user, channel_id)
        for flag in {"enabled", "brief"} & set(changes):
            changes[flag] = int(changes[flag])
        if "label" in changes:
            changes["label"] = changes["label"].strip() or "Channel"
        for key, value in changes.items():
            db.execute(f"UPDATE alert_channels SET {key}=? WHERE id=?", (value, channel_id))
        audit.record(db, "monitoring.channel_updated", actor=user, target_type="alert_channel", target_id=channel_id,
                     details={k: v for k, v in changes.items()})
        return public(own_channel(db, user, channel_id))


@router.delete("/{channel_id}", status_code=204)
def delete_channel(channel_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        own_channel(db, user, channel_id)
        db.execute("DELETE FROM alert_channels WHERE id=?", (channel_id,))
        audit.record(db, "monitoring.channel_deleted", actor=user, target_type="alert_channel", target_id=channel_id)


@router.post("/{channel_id}/test")
def test_channel(channel_id: str, user=Depends(get_current_user)):
    sample = {"id": "test", "alert_type": "test", "severity": "high", "title": "Test alert from AMLPro",
              "network": "ethereum", "address": "0x0000000000000000000000000000000000000000", "tx_hash": "",
              "created_at": now_iso()}
    with connect() as db:
        ensure_schema(db)
        row = own_channel(db, user, channel_id)
        status = send(row["kind"], json.loads(decrypt_text(row["config_enc"])), {**sample, "brief": bool(row["brief"])})
        db.execute("UPDATE alert_channels SET last_status=?, last_sent_at=? WHERE id=?", (status, now_iso(), channel_id))
        audit.record(db, "monitoring.channel_tested", actor=user, target_type="alert_channel", target_id=channel_id,
                     details={"ok": status == "ok"})
    return {"ok": status == "ok", "status": status}
