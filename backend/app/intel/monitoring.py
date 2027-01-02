"""Wallet monitoring and alerts (master prompt section 28).

How it works (disclosed to users in the dashboard and at /monitoring/status):
* Every watched address ("watch" items in the Watchlist) can have monitoring rules.
* A background job polls each monitored address every AMLPRO_MONITOR_INTERVAL_MINUTES
  (default 15; 0 turns the job off) and also runs on demand ("Check now").
* Each check reads the most recent history page (about 50 transfers). Activity
  bursts larger than that between two checks can be missed. This is polling,
  NOT real-time monitoring.
* The first check of an address records a baseline and raises no activity
  alerts for existing history.
* Funds from or to a flagged address (organisation blacklist, accepted incident report, open case subject) raise
  an alert; optionally also one hop back (app.intel.flagged_inflow).
Alerts can be acknowledged, assigned, resolved and turned into cases.
"""
import asyncio
from contextvars import ContextVar
import base64
import binascii
import hashlib
import json
import logging
import os
import uuid
from urllib.parse import urlsplit
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator

from app import audit
from app.auth import get_current_user
from app.chains.base import ChainError, RepeatedRows, now_iso, one_form_text
from app.chains.registry import get_adapter
from app.db import connect
from app.intel import alert_escalation, alert_mutes, alert_record, chain_check, custom_rules, customer_limits, finality, flagged_inflow, sanctions
from app.intel.burn_addresses import is_burn
from app.intel.labels import labels_for
from app.intel.risk import HIGH_RISK_CATEGORIES
from app.intel.workspace import ensure_schema as ensure_workspace_schema
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/monitoring", tags=["Monitoring and alerts"])
log = logging.getLogger("amlpro.monitoring")
SEVERITY = {"low": 1, "medium": 2, "high": 3, "critical": 4}
ALERT_TYPES = {
    "sanctions_match": "critical", "high_risk_counterparty": "high", "large_transaction": "medium",
    "new_counterparty": "low", "activity": "low",
    # Safe multisig monitoring (app.intel.safe_monitor) reuses this alert lifecycle.
    "safe_pending_high_risk": "high", "safe_pending_transaction": "medium", "safe_executed": "low",
    "safe_execution_failed": "medium", "safe_config_changed": "high", "safe_sanctions_counterparty": "critical",
}
MONITOR_NOISE_FLAGS = {"zero_value", "lookalike_address", "lookalike_token", "dust_token", "advert_token"}
SUPPRESSION_AUDIT_PREVIEW_LIMIT = 50
STATE = {"last_run_at": None, "last_run_summary": None, "next_run_at": None,
         "run_in_progress": False, "run_started_at": None}
# Raised when a check could not reach already-seen activity: transfers between checks may be missing.
ALERT_TYPES["coverage_gap"] = "medium"
ALERT_TYPES.update({"contract_control_changed": "high", "contract_mint_spike": "medium"})
# Opt-in: an unconfirmed transfer in the provider's mempool (Esplora networks). Not settled; may be replaced or dropped.
ALERT_TYPES["pending_transaction"] = "medium"
# Flagged funds arriving (app.intel.flagged_inflow): sender is flagged, or (opt-in) the sender recently received from one.
ALERT_TYPES["flagged_inflow"] = "high"
ALERT_TYPES["flagged_inflow_indirect"] = "medium"
ALERT_TYPES["flagged_outflow"] = "high"   # S7.16.05: the watched wallet sent funds to a flagged address.
# KYT rescreening (S6.19.01): a counterparty of a watched wallet appears in a new sanctions designation.
ALERT_TYPES["counterparty_designated"] = "critical"
# S6.11: a new assessment moved a watched wallet into a higher risk band.
ALERT_TYPES["risk_band_increased"] = "high"
# S6.14 behavioural and multi-event detection (app.intel.behaviour).
ALERT_TYPES.update({"dormant_reactivated": "medium", "velocity_spike": "medium", "possible_structuring": "medium",
                    "rapid_pass_through": "medium", "circular_flow": "medium",
                    "correlated_alerts": "high", "coordinated_wallets": "medium"})
# S6.14.01 / S6.14.05: funds sent to a labelled exchange or bridge, where the trail changes hands.
ALERT_TYPES.update({"exchange_deposit": "medium", "bridge_deposit": "medium"})
DESTINATIONS = {"exchange": ("exchange_deposit", "Funds sent to a labelled exchange address"),
                "bridge": ("bridge_deposit", "Funds sent to a labelled bridge contract")}
DESTINATION_EVIDENCE = {"OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED", "PUBLICLY REPORTED", "COMMUNITY LABEL"}
ALERT_TYPES["custom_rule"] = "medium"     # S6.16: a rule the investigator wrote (app.intel.custom_rules)
# S6.13 expanded watch targets (app.intel.watch_targets).
ALERT_TYPES.update({"stablecoin_frozen": "critical", "stablecoin_unfrozen": "low", "stablecoin_anomaly": "medium", "stablecoin_anomaly_serious": "high", "new_risky_approval": "high",
                    "delegation_changed": "high", "delegation_risky": "critical",
                    "governance_proposal": "medium", "governance_proposal_flagged": "high",
                    "bridge_large_transfer": "high", "bridge_holdings_fell": "high", "entity_large_transfer": "medium", "entity_holdings_fell": "high", "entity_addresses_changed": "low"})
# S6.17 crime early warning (app.intel.early_warning).
ALERT_TYPES.update({"counterparty_flagged_illicit": "high", "watched_address_flagged": "critical"})
# S10.9 OSINT monitoring of watched domains (app.intel.domain_watch).
ALERT_TYPES["domain_changed"] = "medium"
ALERT_TYPES["monitoring_ended"] = "low"   # S6.15.01: a temporary watch passed its last day; checks stopped.
ALERT_TYPES["domain_disappeared"] = "high"
PAGE_SIZE = 50
BSC_EVENT_NETWORK = "bnb-smart-chain"
BSC_WS_DEFAULT = "wss://bsc-rpc.publicnode.com"
EVENT_RECHECK_SECONDS = 300
# Free keyless new-block WebSockets (S6.5). A new block only schedules a history check of that network's watched
# addresses (at most every EVENT_RECHECK_SECONDS); facts still come from the normal history sources.
EVENT_NETWORKS = {
    "bnb-smart-chain": "wss://bsc-rpc.publicnode.com",
    "ethereum": "wss://ethereum-rpc.publicnode.com",
    "polygon": "wss://polygon-bor-rpc.publicnode.com",
    "arbitrum-one": "wss://arbitrum-one-rpc.publicnode.com",
    "optimism": "wss://optimism-rpc.publicnode.com",
    "avalanche-c": "wss://avalanche-c-chain-rpc.publicnode.com",
}


def _new_state() -> dict:
    return {"status": "idle", "connected": False, "subscribed": False,
            "last_event_at": None, "last_check_at": None, "last_block": None, "last_error": None}


SUBSCRIPTION_STATES = {n: _new_state() for n in EVENT_NETWORKS}
SUBSCRIPTION_STATE = SUBSCRIPTION_STATES[BSC_EVENT_NETWORK]  # kept for the BNB-shaped status field
# Providers index blocks late: a transfer mined just before the previous check can appear after it, with an older
# timestamp. The timestamp boundary therefore keeps reading this far before the previous successful check.
INDEXING_LAG = timedelta(minutes=30)


RECONCILE_PAGES = 40
_CATCHUP_OVERRIDE: ContextVar[int | None] = ContextVar("amlpro_monitor_catchup_override", default=None)


def catchup_pages() -> int:
    """Pages read per check, at most, to reach activity seen by the previous check (missed-page recovery)."""
    override = _CATCHUP_OVERRIDE.get()
    if override:
        return override
    try:
        return min(20, max(1, int(os.getenv("AMLPRO_MONITOR_CATCHUP_PAGES", "5"))))
    except ValueError:
        return 5


def _legacy_tx_key(t: dict) -> str:
    return f"{t['tx_hash']}|{t.get('from_address')}|{t.get('to_address')}|{t.get('asset')}"


def _tx_key(t: dict) -> str:
    return json.dumps([t["tx_hash"], t.get("from_address"), t.get("to_address"), t.get("asset"),
                       t.get("kind"), t.get("contract") or None], separators=(",", ":"))


def _already_seen(t: dict, seen: set) -> bool:
    # Older records had no contract identity. Keep those boundaries to avoid replaying alerts.
    return _legacy_tx_key(t) in seen or _tx_key(t) in seen


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


async def _reached_time(adapter, page: dict):
    """How far back an explorer page without any transfer read: the time of the oldest block that every one of its
    lists reached (S6 monitoring, 2027-01-02). A contract used only for calls fills whole pages with transactions that
    move nothing; without this bound such pages were counted as missed transfers. None when it cannot be known."""
    reached = page.get("read_from")
    if not isinstance(reached, dict) or not reached or not all(type(v) is int and v >= 0 for v in reached.values()):
        return None
    height = max(reached.values())          # every list reached back at least this far
    block = getattr(adapter, "block", None)
    if height <= 0 or not callable(block):
        return None
    try:
        return _parse_time((await block(height)).get("timestamp"))
    except (ChainError, AttributeError, TypeError, ValueError):
        return None


async def read_since_last_check(adapter, address: str, seen: set, covered_until, baseline: bool) -> dict:
    """Read newest-first history pages until the previous check's coverage is reached.

    Coverage is reached when a page contains an already-seen transfer, or reaches transfers older than the last
    successful check, or the provider reports no further page. Bounded by catchup_pages(); when the bound or a
    provider error stops the walk first, the result says so (`gap`) instead of silently dropping transfers.
    """
    items, cursor, pages, gap, reason, repeats = [], None, 0, False, None, RepeatedRows()
    requested_cursors = set()
    while True:
        try:
            page = await adapter.history(address, PAGE_SIZE, cursor) if cursor else await adapter.history(address, PAGE_SIZE)
        except ChainError as exc:
            if pages == 0:
                raise
            gap, reason = True, f"a later history page failed: {exc}"
            break
        pages += 1
        batch = page.get("items", []) or []
        items += repeats.page(batch)
        cursor = page.get("next_cursor")
        if baseline:
            break
        if any(_already_seen(t, seen) for t in batch if t.get("tx_hash")):
            break
        timestamps = [_parse_time(t.get("timestamp")) for t in batch]
        # A block scan can read a range without any transfer; the time of its oldest block still bounds what was read.
        timestamps.append(_parse_time((page.get("scanned_range") or {}).get("from_time")))
        if covered_until and not batch and cursor not in (None, ""):
            timestamps.append(await _reached_time(adapter, page))
        oldest = min((stamp for stamp in timestamps if stamp is not None), default=None)
        if covered_until and oldest and oldest <= covered_until - INDEXING_LAG:
            break
        if cursor in (None, ""):
            if page.get("partial_source") or page.get("history_coverage") == "bounded":
                gap, reason = True, "the provider returned bounded history without a continuation cursor"
            break
        if not isinstance(cursor, str) or cursor in requested_cursors:
            gap, reason = True, "the provider returned an invalid or repeated history cursor"
            break
        if pages >= catchup_pages():
            gap, reason = True, ((f"more than {pages * PAGE_SIZE} transfers arrived since the last check; "
                                  f"older transfers in that window were not read") if len(items) >= pages * PAGE_SIZE else
                                 (f"{pages} history pages ({len(items)} transfers) did not reach the last check; "
                                  f"older transfers in that window were not read"))
            break
        requested_cursors.add(cursor)
    return {"items": items, "pages": pages, "gap": gap, "gap_reason": reason}


def interval_minutes() -> int:
    try:
        return max(0, int(os.getenv("AMLPRO_MONITOR_INTERVAL_MINUTES", "15")))
    except ValueError:
        return 15


def subscription_networks() -> list[str]:
    """Networks with a new-block accelerator. AMLPRO_MONITOR_SUBSCRIPTION_NETWORKS (comma-separated) chooses them;
    AMLPRO_MONITOR_BSC_SUBSCRIPTIONS=false still switches BNB off. Nothing runs when the background job is off."""
    if interval_minutes() <= 0:
        return []
    raw = os.getenv("AMLPRO_MONITOR_SUBSCRIPTION_NETWORKS", ",".join(EVENT_NETWORKS))
    nets = [n.strip() for n in raw.split(",") if n.strip() in EVENT_NETWORKS]
    if os.getenv("AMLPRO_MONITOR_BSC_SUBSCRIPTIONS", "true").strip().lower() in {"0", "false", "off", "no"}:
        nets = [n for n in nets if n != BSC_EVENT_NETWORK]
    from app.chains.registry import ORDER
    return [n for n in dict.fromkeys(nets) if n in ORDER]


def subscription_enabled(network: str = BSC_EVENT_NETWORK) -> bool:
    return network in subscription_networks()


def any_subscription_enabled() -> bool:
    return bool(subscription_networks())


def subscription_url(network: str = BSC_EVENT_NETWORK) -> str:
    env = "AMLPRO_SOURCE_" + network.upper().replace("-", "_") + "_WS_URL"
    legacy = os.getenv("BNB_SMART_CHAIN_WS_URL") if network == BSC_EVENT_NETWORK else None
    return (os.getenv(env) or legacy or EVENT_NETWORKS[network]).strip()


def subscription_provider(network: str = BSC_EVENT_NETWORK) -> str:
    try:
        return urlsplit(subscription_url(network)).hostname or "configured WebSocket"
    except ValueError:
        return "configured WebSocket"


def subscription_status(network: str = BSC_EVENT_NETWORK) -> dict:
    on = subscription_enabled(network)
    st = SUBSCRIPTION_STATES[network]
    return {
        "enabled": on,
        "network": network,
        "provider": subscription_provider(network),
        "event": "newHeads",
        "recheck_interval_seconds": EVENT_RECHECK_SECONDS,
        "status": st["status"] if on else "disabled",
        "connected": bool(st["connected"]) if on else False,
        "subscribed": bool(st["subscribed"]) if on else False,
        "last_event_at": st["last_event_at"],
        "last_check_at": st["last_check_at"],
        "last_block": st["last_block"],
        "last_error": st["last_error"],
        "fallback": "periodic address-history polling",
    }


def coverage_statement() -> str:
    minutes = interval_minutes()
    timing = f"every {minutes} minutes" if minutes else "only when someone presses Check now (the background job is off)"
    pages = catchup_pages()
    return (f"AMLPro checks monitored addresses {timing}, reading recent history from each network's public data source "
            f"newest first and paging back (up to {pages} pages of about {PAGE_SIZE} transfers) until it reaches activity "
            "the previous check already saw. This is polling, not real-time monitoring: alerts can arrive up to one interval "
            "late and source outages delay checks. If the page bound or a source error stops a check before it reaches the "
            "previous check, a 'coverage gap' alert says transfers may have been missed. The first check of an address "
            "records a baseline and does not alert on older activity." +
            (f" For {', '.join(subscription_networks())}, a keyless WebSocket new-block subscription can trigger a "
             f"history-based check at most every {EVENT_RECHECK_SECONDS} seconds; it accelerates polling but does not "
             "stream transaction evidence directly. If a WebSocket is unavailable, the regular polling schedule remains active."
             if any_subscription_enabled() else ""))


# ------------------------------------------------------------------ schema

def ensure_schema(db):
    ensure_workspace_schema(db)
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_rules (
        watch_id TEXT PRIMARY KEY REFERENCES watchlist(id) ON DELETE CASCADE,
        enabled INTEGER NOT NULL DEFAULT 1,
        direction TEXT NOT NULL DEFAULT 'both' CHECK(direction IN ('in','out','both')),
        large_threshold TEXT,
        assets TEXT NOT NULL DEFAULT '',
        alert_activity INTEGER NOT NULL DEFAULT 0,
        alert_new_counterparty INTEGER NOT NULL DEFAULT 1,
        alert_high_risk INTEGER NOT NULL DEFAULT 1,
        alert_sanctions INTEGER NOT NULL DEFAULT 1,
        baseline_done INTEGER NOT NULL DEFAULT 0,
        last_checked_at TEXT, last_error TEXT, updated_at TEXT NOT NULL)""")
    rule_columns = {row[1] for row in db.execute("PRAGMA table_info(monitor_rules)").fetchall()}
    if "last_attempt_at" not in rule_columns:
        db.execute("ALTER TABLE monitor_rules ADD COLUMN last_attempt_at TEXT")
    if "last_success_at" not in rule_columns:
        db.execute("ALTER TABLE monitor_rules ADD COLUMN last_success_at TEXT")
    if "last_alert_delay_seconds" not in rule_columns:
        db.execute("ALTER TABLE monitor_rules ADD COLUMN last_alert_delay_seconds REAL")
    if "last_alert_delay_measured_at" not in rule_columns:
        db.execute("ALTER TABLE monitor_rules ADD COLUMN last_alert_delay_measured_at TEXT")
    if "alert_pending" not in rule_columns:
        db.execute("ALTER TABLE monitor_rules ADD COLUMN alert_pending INTEGER NOT NULL DEFAULT 0")
    if "alert_flagged_inflow" not in rule_columns:
        db.execute("ALTER TABLE monitor_rules ADD COLUMN alert_flagged_inflow INTEGER NOT NULL DEFAULT 1")
    if "alert_flagged_hop" not in rule_columns:
        db.execute("ALTER TABLE monitor_rules ADD COLUMN alert_flagged_hop INTEGER NOT NULL DEFAULT 0")
    if "alert_destinations" not in rule_columns:
        db.execute("ALTER TABLE monitor_rules ADD COLUMN alert_destinations INTEGER NOT NULL DEFAULT 1")
    if "last_error_code" not in rule_columns:
        db.execute("ALTER TABLE monitor_rules ADD COLUMN last_error_code TEXT")
        db.execute("ALTER TABLE monitor_rules ADD COLUMN pause_reason TEXT")
    db.execute("CREATE TABLE IF NOT EXISTS monitor_leases (watch_id TEXT PRIMARY KEY, holder TEXT NOT NULL, until TEXT NOT NULL)")
    if "ends_on" not in rule_columns:
        db.execute("ALTER TABLE monitor_rules ADD COLUMN ends_on TEXT")
    if "own_fields" not in rule_columns:
        customer_limits.add_own_fields(db)
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_seen (
        watch_id TEXT NOT NULL, tx_key TEXT NOT NULL, PRIMARY KEY (watch_id, tx_key))""")
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_counterparties (
        watch_id TEXT NOT NULL, address TEXT NOT NULL, PRIMARY KEY (watch_id, address))""")
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_alerts (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, owner_user_id TEXT NOT NULL, watch_id TEXT NOT NULL,
        network TEXT NOT NULL, address TEXT NOT NULL, alert_type TEXT NOT NULL, severity TEXT NOT NULL,
        title TEXT NOT NULL, details_json TEXT NOT NULL DEFAULT '{}', tx_hash TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','acknowledged','resolved')),
        assigned_user_id TEXT, case_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, resolved_at TEXT,
        UNIQUE(watch_id, alert_type, tx_hash))""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_alerts_owner ON monitor_alerts(owner_user_id, status, created_at)")
    db.execute("""CREATE TABLE IF NOT EXISTS monitor_alert_comments (
        id TEXT PRIMARY KEY, alert_id TEXT NOT NULL, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL,
        body TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_alert_comments ON monitor_alert_comments(alert_id, created_at)")
    db.execute("""CREATE TABLE IF NOT EXISTS notification_prefs (
        user_id TEXT PRIMARY KEY, email_enabled INTEGER NOT NULL DEFAULT 0,
        min_severity TEXT NOT NULL DEFAULT 'high', updated_at TEXT NOT NULL)""")
    alert_mutes.ensure_table(db)
    custom_rules.ensure_table(db)
    alert_escalation.ensure_table(db)
    alert_record.ensure_schema(db)


def _rules(db, watch_id: str) -> dict:
    row = db.execute("SELECT * FROM monitor_rules WHERE watch_id=?", (watch_id,)).fetchone()
    if row:
        return dict(row)
    return {"watch_id": watch_id, "enabled": 1, "direction": "both", "large_threshold": None, "assets": "",
            "alert_activity": 0, "alert_new_counterparty": 1, "alert_high_risk": 1, "alert_sanctions": 1,
            "alert_pending": 0, "alert_flagged_inflow": 1, "alert_flagged_hop": 0, "alert_destinations": 1, "baseline_done": 0, "last_checked_at": None, "last_attempt_at": None, "last_success_at": None, "last_error": None, "last_error_code": None, "pause_reason": None,
            "last_alert_delay_seconds": None, "last_alert_delay_measured_at": None, "ends_on": None, "own_fields": None}


def _save_rules(db, r: dict):
    db.execute("""INSERT INTO monitor_rules (watch_id,enabled,direction,large_threshold,assets,alert_activity,alert_new_counterparty,
                  alert_high_risk,alert_sanctions,alert_pending,alert_flagged_inflow,alert_flagged_hop,alert_destinations,baseline_done,last_checked_at,last_attempt_at,last_success_at,
                  last_error,last_error_code,pause_reason,ends_on,own_fields,updated_at)
                  VALUES (:watch_id,:enabled,:direction,:large_threshold,:assets,:alert_activity,:alert_new_counterparty,
                  :alert_high_risk,:alert_sanctions,:alert_pending,:alert_flagged_inflow,:alert_flagged_hop,:alert_destinations,:baseline_done,:last_checked_at,:last_attempt_at,
                  :last_success_at,:last_error,:last_error_code,:pause_reason,:ends_on,:own_fields,:updated_at)
                  ON CONFLICT(watch_id) DO UPDATE SET enabled=excluded.enabled, direction=excluded.direction,
                  large_threshold=excluded.large_threshold, assets=excluded.assets, alert_activity=excluded.alert_activity,
                  alert_new_counterparty=excluded.alert_new_counterparty, alert_high_risk=excluded.alert_high_risk,
                  alert_sanctions=excluded.alert_sanctions, alert_pending=excluded.alert_pending,
                  alert_flagged_inflow=excluded.alert_flagged_inflow, alert_flagged_hop=excluded.alert_flagged_hop, alert_destinations=excluded.alert_destinations,
                  baseline_done=excluded.baseline_done,
                  last_checked_at=excluded.last_checked_at, last_attempt_at=excluded.last_attempt_at,
                  last_success_at=excluded.last_success_at, last_error=excluded.last_error, last_error_code=excluded.last_error_code, pause_reason=excluded.pause_reason, ends_on=excluded.ends_on, own_fields=excluded.own_fields,
                  updated_at=excluded.updated_at""",
               {"last_error_code": None, "pause_reason": None, "alert_pending": 0, "alert_flagged_inflow": 1, "alert_flagged_hop": 0, "alert_destinations": 1, "ends_on": None, "own_fields": None, **r, "updated_at": now_iso()})


def _d(v):
    try:
        value = Decimal(str(v)) if v not in (None, "") else None
        return value if value is not None and value.is_finite() else None
    except InvalidOperation:
        return None


# ------------------------------------------------------------------ alert creation + notification

def dashboard_url() -> str:
    """Public dashboard address for links in emails: AMLPRO_PUBLIC_URL, else the password-reset page's address."""
    from urllib.parse import urlsplit
    explicit = os.getenv("AMLPRO_PUBLIC_URL", "").strip().rstrip("/")
    if explicit:
        return explicit + "/dashboard/"
    reset = urlsplit(os.getenv("AMLPRO_PASSWORD_RESET_URL", "").strip())
    return f"{reset.scheme}://{reset.netloc}/dashboard/" if reset.scheme == "https" and reset.netloc else ""


def _notify(db, owner_user_id: str, alert: dict, repeat: dict | None = None):
    """Queue the alert for its owner's channels and e-mail; it leaves after the commit. A repeat of an open campaign (S6.17.02) goes to machine webhooks only."""
    from app.intel import alert_channels
    try:  # Slack / Discord / Telegram / webhook channels, each with its own severity threshold
        alert_channels.deliver(db, owner_user_id, alert, kinds=("webhook",) if repeat else None)
    except Exception as exc:
        log.warning("alert channel delivery failed: %s", type(exc).__name__)
    if repeat:
        return
    prefs = db.execute("SELECT * FROM notification_prefs WHERE user_id=?", (owner_user_id,)).fetchone()
    from app.auth import smtp_configured
    if prefs and prefs["email_enabled"] and SEVERITY[alert["severity"]] >= SEVERITY[prefs["min_severity"]] and smtp_configured():
        alert_channels._queue(db, alert["id"], alert_channels.EMAIL)


def send_alert_email(alert: dict) -> str:
    """One e-mail from the queue, through the same provider as sign-in codes (Brevo HTTPS or SMTP)."""
    from app.auth import _send_email, smtp_configured
    with connect() as db:
        user = db.execute("SELECT email FROM users WHERE id=?", (alert["owner_user_id"],)).fetchone()
    if not user or not smtp_configured():
        return "refused: no e-mail address or no e-mail provider"
    base = dashboard_url()
    link = (f"\n\nOpen this alert (acknowledge, assign or create a case in one click):\n"
            f"{base}?alert={alert['id']}#watchlist") if base else "\n\nOpen AMLPro → Watchlist → Alerts to review it."
    from app.intel.alert_channels import REPEAT
    _send_email(user["email"], f"AMLPro alert ({alert['severity']}): {alert['title']}",
                f"{alert['title']}\nNetwork: {alert['network']}\nAddress: {alert['address']}\n"
                f"Transaction: {alert['tx_hash'] or '-'}{link}" + (f"\n\n{REPEAT}" if alert.get("may_repeat") else ""))
    return "ok"


def _raise_alert(db, watch, alert_type: str, title: str, details: dict, tx_hash: str = "", severity: str | None = None) -> bool:
    """severity: only for your own rules, which name their severity. Every other type has the one of the table."""
    severity = severity or ALERT_TYPES[alert_type]
    created_at = now_iso()
    details = dict(details)
    source_stamp = _parse_time(details.get("timestamp"))
    measured_delay = None
    if source_stamp is not None:
        measured_delay = (datetime.now(timezone.utc) - source_stamp).total_seconds()
        if measured_delay < 0:
            measured_delay = None
        else:
            details["alert_delay_seconds"] = round(measured_delay, 3)
            details["alert_delay_basis"] = "observed transfer timestamp to AMLPro alert insertion"
    if CHECK_LIMIT.get() and alert_type != "coverage_gap":  # that alert is the gap itself
        details.setdefault("check_limit", CHECK_LIMIT.get())
    mute = alert_mutes.active(db, watch["id"], alert_type, severity)
    if mute:
        details["muted"] = mute
    alert = {"id": str(uuid.uuid4()), "tenant_id": watch["tenant_id"], "owner_user_id": watch["owner_user_id"],
             "watch_id": watch["id"], "network": watch["network"], "address": watch["address"], "alert_type": alert_type,
             "severity": severity, "title": title, "details_json": json.dumps(details, default=str), "tx_hash": tx_hash or "",
             "created_at": created_at, "updated_at": created_at, **alert_record.stamp(db, watch, created_at)}
    cur = db.execute("""INSERT OR IGNORE INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,
                        severity,title,details_json,tx_hash,created_at,updated_at,rule_version,severity_table,record_json) VALUES (:id,:tenant_id,:owner_user_id,:watch_id,
                        :network,:address,:alert_type,:severity,:title,:details_json,:tx_hash,:created_at,:updated_at,:rule_version,:severity_table,:record_json)""", alert)
    if cur.rowcount:
        if measured_delay is not None:
            db.execute("""UPDATE monitor_rules
                          SET last_alert_delay_seconds=?, last_alert_delay_measured_at=?
                          WHERE watch_id=?""", (round(measured_delay, 3), created_at, watch["id"]))
        audit.record(db, "monitoring.alert_raised", actor={"email": "system:monitoring"}, tenant_id=watch["tenant_id"],
                     target_type="alert", target_id=alert["id"],
                     details={"type": alert_type, "address": f"{watch['network']}:{watch['address']}", "tx": tx_hash,
                              **({"muted_until": mute["muted_until"]} if mute else {})})
        if mute:
            db.execute("UPDATE monitor_alerts SET status='resolved', resolved_at=? WHERE id=?", (created_at, alert["id"]))
        else:
            repeat = None
            try:
                from app.intel.alert_campaigns import repeat_of
                repeat = repeat_of(db, alert)
            except Exception as exc:  # grouping must never stop a notification
                log.warning("alert campaign check failed: %s", type(exc).__name__)
            if repeat:
                details["notification_grouped_with"] = repeat
                alert["details_json"] = json.dumps(details, default=str)
                db.execute("UPDATE monitor_alerts SET details_json=? WHERE id=?", (alert["details_json"], alert["id"]))
            _notify(db, watch["owner_user_id"], alert, repeat)
    return bool(cur.rowcount)


# ------------------------------------------------------------------ KYT rescreening after a sanctions update

def rescreen_after_sanctions_update(version_id: str) -> dict:
    """Re-check watched wallets and their known counterparties against addresses newly designated in a sanctions
    version (S6.19.01 / S6.10). Runs right after the update, without waiting for the next activity check and without
    any provider call: only AMLPro's own records are compared. Alerts reuse the normal lifecycle and are idempotent."""
    started = datetime.now(timezone.utc)
    raised = {"sanctions_match": 0, "counterparty_designated": 0}
    with connect() as db:
        ensure_schema(db)
        sanctions.ensure_schema(db)
        added = db.execute("SELECT address, currency_code, entity_name FROM sanctions_changes WHERE version_id=? AND change='added'",
                           (version_id,)).fetchall()
        if not added:
            return {"version_id": version_id, "designations_checked": 0, "alerts": raised}
        designated: dict[tuple[str, str], dict] = {}
        for row in added:
            for net in sanctions.networks_for(row["address"], row["currency_code"]):
                designated[(net, sanctions.key_for(row["address"]))] = dict(row)
        watches = db.execute("SELECT * FROM watchlist WHERE kind='watch'").fetchall()
        for watch in watches:
            rules = _rules(db, watch["id"])
            if not rules["enabled"] or not rules["alert_sanctions"]:
                continue
            hit = designated.get((watch["network"], sanctions.key_for(watch["address"])))
            if hit:
                raised["sanctions_match"] += _raise_alert(
                    db, watch, "sanctions_match", "Watched address was added to an official sanctions list",
                    {"matches": [hit], "sanctions_version": version_id, "found_by": "rescreening after sanctions update"},
                    "self")
            stored = sorted((r[0] for r in db.execute(
                "SELECT address FROM monitor_counterparties WHERE watch_id=?", (watch["id"],))), reverse=True)
            # One row per wallet. The checksum form sorts first and wins, so earlier alert keys stay the same.
            for cp in {one_form_text(a): a for a in stored}.values():
                hit = designated.get((watch["network"], sanctions.key_for(cp)))
                if hit:
                    raised["counterparty_designated"] += _raise_alert(
                        db, watch, "counterparty_designated",
                        "A past counterparty of this wallet was added to an official sanctions list",
                        {"counterparty": cp, "designation": hit, "sanctions_version": version_id,
                         "found_by": "rescreening after sanctions update",
                         "note": "Earlier transfers with this counterparty happened before the designation; review them."},
                        "cp:" + cp)
        from app.intel import designation_notices
        beyond_watches = designation_notices.scan(db, designated, version_id, sanctions.key_for)
        audit.record(db, "monitoring.kyt_rescreened", actor={"email": "system:monitoring"}, target_type="dataset",
                     target_id=version_id, details={"designations": len(added), "watches": len(watches), **raised,
                                                    **beyond_watches})
    return {"version_id": version_id, "designations_checked": len(added), "watches_checked": len(watches),
            "alerts": raised, **beyond_watches, "seconds": round((datetime.now(timezone.utc) - started).total_seconds(), 3)}


# ------------------------------------------------------------------ the check

CHECK_LIMIT: ContextVar[str | None] = ContextVar("amlpro_monitor_check_limit", default=None)  # said in every alert of a check that could not read everything


LEASE = timedelta(minutes=10)   # longer than any check; a check that died frees the wallet after this time


def claim(watch_id: str, holder: str, now: datetime | None = None) -> bool:
    """Take a wallet for one check in a single statement, so "Check now", a new block and the loop never check it at the same time (M01-03)."""
    now = now or datetime.now(timezone.utc)
    with connect() as db:
        ensure_schema(db)
        return db.execute("""INSERT INTO monitor_leases (watch_id, holder, until) VALUES (?,?,?) ON CONFLICT(watch_id) DO UPDATE SET holder=excluded.holder, until=excluded.until
                             WHERE monitor_leases.until<=?""", (watch_id, holder, (now + LEASE).isoformat(), now.isoformat())).rowcount == 1


def release(watch_id: str, holder: str) -> None:
    with connect() as db:
        db.execute("DELETE FROM monitor_leases WHERE watch_id=? AND holder=?", (watch_id, holder))


async def check_watch(watch_id: str) -> dict:
    holder = str(uuid.uuid4())
    if not claim(watch_id, holder):
        return {"watch_id": watch_id, "status": "busy", "alerts": 0, "note": "Another check of this wallet is running. Its result counts."}
    token = CHECK_LIMIT.set(None)
    try:
        return await _check_watch(watch_id)
    finally:
        CHECK_LIMIT.reset(token)
        alert_record.TRANSFER.set(None)
        release(watch_id, holder)


async def _check_watch(watch_id: str) -> dict:
    with connect() as db:
        ensure_schema(db)
        watch = db.execute("SELECT * FROM watchlist WHERE id=? AND kind='watch'", (watch_id,)).fetchone()
        if watch is None:
            return {"watch_id": watch_id, "status": "missing"}
        rules = _rules(db, watch_id)
    if not rules["enabled"]:
        return {"watch_id": watch_id, "status": "disabled"}
    with connect() as db:
        seen_before = {one_form_text(r[0]) for r in db.execute("SELECT tx_key FROM monitor_seen WHERE watch_id=?", (watch_id,))}
    try:
        page = await read_since_last_check(get_adapter(watch["network"]), watch["address"], seen_before,
                                           _parse_time(rules.get("last_success_at")), not rules["baseline_done"])
        error = error_code = None
    except ChainError as exc:
        page, error, error_code = {"items": [], "pages": 0, "gap": False, "gap_reason": None}, str(exc), exc.code
    if page["gap"]:
        CHECK_LIMIT.set("This check could not read every transfer since the one before, so others may be missing" + (f": {page['gap_reason']}" if page["gap_reason"] else "."))
    raised = 0
    suppressed_noise_alerts = 0
    suppressed_noise_records = []
    with connect() as db:
        ensure_schema(db)
        rules = _rules(db, watch_id)
        # The watched address itself: exact sanctions match.
        if rules["alert_sanctions"]:
            own = sanctions.screen_address(db, watch["network"], watch["address"])
            if own["classification"] == "Confirmed sanctions address match":
                raised += _raise_alert(db, watch, "sanctions_match", "Watched address is on an official sanctions list",
                                       {"matches": own["confirmed"]}, "self")
        if error:
            rules.update(last_attempt_at=now_iso(), last_error=error, last_error_code=error_code)
            _save_rules(db, rules)
            return {"watch_id": watch_id, "status": "error", "error": error, "alerts": raised}
        items = [t for t in page.get("items", []) if t.get("direction") in ("in", "out")]
        assets = {a.strip().lower() for a in (rules["assets"] or "").split(",") if a.strip()}
        limits = customer_limits.effective(db, watch, rules)   # S6.16.03: wallet, then customer, then default
        applied = customer_limits.applied(rules, limits)
        known = {one_form_text(r[0]) for r in db.execute("SELECT address FROM monitor_counterparties WHERE watch_id=?", (watch_id,))}
        seen = {one_form_text(r[0]) for r in db.execute("SELECT tx_key FROM monitor_seen WHERE watch_id=?", (watch_id,))}
        baseline = not rules["baseline_done"]
        confirmation_by_tx = {}
        if not baseline and items:
            monitor_adapter = get_adapter(watch["network"])
            if finality.supports_height_depth(watch["network"], getattr(monitor_adapter, "family", None)):
                latest_block = None
                try:
                    latest_block = (await monitor_adapter.status()).get("latest_block")
                except Exception as exc:
                    log.info("monitor confirmation head unavailable for %s: %s",
                             watch["network"], type(exc).__name__)
                confirmation_by_tx = {
                    _tx_key(t): finality.confirmation_evidence(
                        watch["network"], getattr(monitor_adapter, "family", None), t, latest_block
                    ) for t in items
                }
        cps = [t.get("to_address") if t["direction"] == "out" else t.get("from_address") for t in items]
        labels = labels_for(db, watch["network"], [c for c in cps if c], watch["tenant_id"])
        # An exchange or bridge moving funds between its own wallets is not a deposit.
        own_labels = labels_for(db, watch["network"], [watch["address"]], watch["tenant_id"])
        own_service = any(l.get("category") in DESTINATIONS for group in own_labels.values() for l in group)
        own_rules = custom_rules.load(db, watch_id)
        flags = flagged_inflow.flagged(db, watch["tenant_id"], watch["network"], [cp for cp in cps if cp], watch["owner_user_id"]) \
            if rules.get("alert_flagged_inflow", 1) and not baseline else {}
        hop_candidates, loop_pairs = [], []
        behaviour_events, own_events = [], []
        from app.intel import monitor_behaviour as behaviour
        previous_activity = behaviour.note_activity(db, watch_id, items)
        watch_started = _parse_time(watch["created_at"])
        this_check: set[str] = set()
        for t, cp in zip(items, cps):
            key = _tx_key(t)
            # A transaction can pay the same address twice. The second payment has the key of the first one, and a limit may fit only the second.
            if key not in this_check:
                if _already_seen(t, seen):
                    continue
                if not page["gap"]:
                    claimed = db.execute("INSERT OR IGNORE INTO monitor_seen (watch_id, tx_key) VALUES (?,?)", (watch_id, key))
                    if claimed.rowcount != 1:
                        continue
                this_check.add(key)
            # Partial results may raise alerts, but they must not become the next coverage boundary.
            seen.add(key)
            is_new_cp = bool(cp) and cp not in known and not is_burn(watch["network"], cp)
            if cp:
                db.execute("INSERT OR IGNORE INTO monitor_counterparties (watch_id, address) VALUES (?,?)", (watch_id, cp))
                known.add(cp)
            if baseline:
                continue
            # Activity from before the address was put on watch is history, not an event: a later page from another
            # provider can reach further back than the baseline page did (production check 2026-12-12).
            stamp = _parse_time(t.get("timestamp"))
            if stamp and watch_started and stamp < watch_started - INDEXING_LAG:  # grace for late-indexed transfers
                continue
            if rules["direction"] != "both" and t["direction"] != rules["direction"]:
                continue
            if assets and (t.get("asset") or "").lower() not in assets and (t.get("contract") or "").lower() not in assets:
                continue
            info = {"direction": t["direction"], "counterparty": cp, "asset": t.get("asset"), "amount": t.get("amount"),
                    "timestamp": t.get("timestamp"), "source": t.get("source"), "block": t.get("block"),
                    "confirmation": confirmation_by_tx.get(
                        key, {"status": "not_checked", "confirmations": None,
                              "note": "No confirmation-depth observation was recorded for this alert."})}
            raw_noise_flags = t.get("flags")
            noise_flags = sorted({flag for flag in raw_noise_flags if isinstance(flag, str)} & MONITOR_NOISE_FLAGS) \
                if isinstance(raw_noise_flags, (list, tuple, set)) else []
            alert_record.TRANSFER.set({"transfer": t, "labels": [{k: l.get(k) for k in ("label", "category", "classification", "source")} for l in labels.get(cp, [])], "new_counterparty": is_new_cp})
            if not noise_flags:
                behaviour_events.append((t, info))
                own_events.append((t, info, cp, is_new_cp, alert_record.TRANSFER.get()))
            if rules["alert_sanctions"] and cp:
                s = sanctions.screen_address(db, watch["network"], cp)
                if s["classification"] == "Confirmed sanctions address match":
                    raised += _raise_alert(db, watch, "sanctions_match", "Transfer with an officially sanctioned address",
                                           {**info, "matches": s["confirmed"]}, t["tx_hash"])
            if t["direction"] == "in" and cp in flags:
                raised += _raise_alert(db, watch, "flagged_inflow", "Incoming funds from a flagged address",
                                       {**info, "flagged": flags[cp], "hops": 1}, t["tx_hash"])
            elif t["direction"] == "out" and cp in flags and not noise_flags:  # a spoofed zero-value "outgoing" transfer sent nothing
                raised += _raise_alert(db, watch, "flagged_outflow", "Funds sent to a flagged address",
                                       {**info, "flagged": flags[cp], "hops": 1}, t["tx_hash"])
            elif t["direction"] == "in" and cp and applied["alert_flagged_hop"]:
                hop_candidates.append((t, cp, info))
            risky = [l for l in labels.get(cp, []) if HIGH_RISK_CATEGORIES.get(l.get("category"), 0) >= 60]
            if rules["alert_high_risk"] and risky:
                only_frozen = all(l["category"] == "issuer-freeze" for l in risky)
                raised += _raise_alert(db, watch, "high_risk_counterparty", "Transfer with an address that Tether or Circle froze" if only_frozen else "Transfer with a high-risk labelled address",
                                       {**info, "labels": [{"label": l["label"], "category": l["category"],
                                                            "classification": l["classification"], "source": l.get("source")}
                                                           for l in risky]}, t["tx_hash"])
            if applied["alert_destinations"] and t["direction"] == "out" and cp and not noise_flags and not own_service:
                for category, (kind, title) in DESTINATIONS.items():
                    named = [l for l in labels.get(cp, []) if l.get("category") == category and l.get("classification") in DESTINATION_EVIDENCE]
                    if named:
                        raised += _raise_alert(db, watch, kind, title, {**info, "service": named[0].get("entity") or named[0]["label"],
                                               "labels": [{"label": l["label"], "classification": l["classification"], "source": l.get("source")}
                                                          for l in named[:5]]}, t["tx_hash"])
            amount = _d(t.get("amount"))
            limit = customer_limits.amount_line(limits, t)
            if limit and amount is not None and amount >= _d(limit["value"]):
                raised += _raise_alert(db, watch, "large_transaction",
                                       f"Large {t['direction'] == 'in' and 'incoming' or 'outgoing'} transfer: {t.get('amount')} {t.get('asset')}",
                                       {**info, "threshold": str(_d(limit["value"])), "limit": customer_limits.source(limit)}, t["tx_hash"])
            suppressed_types = []
            if applied["alert_new_counterparty"] and is_new_cp:
                if noise_flags:
                    suppressed_types.append("new_counterparty")
                else:
                    raised += _raise_alert(db, watch, "new_counterparty", "Transfer with a new counterparty", info, t["tx_hash"])
            if applied["alert_activity"]:
                if noise_flags:
                    suppressed_types.append("activity")
                else:
                    raised += _raise_alert(db, watch, "activity", f"New {t['direction'] == 'in' and 'incoming' or 'outgoing'} transfer",
                                           info, t["tx_hash"])
            if suppressed_types:
                suppressed_noise_alerts += len(suppressed_types)
                suppressed_noise_records.append({
                    "tx_hash": str(t.get("tx_hash") or "")[:160],
                    "flags": noise_flags,
                    "suppressed_alert_types": suppressed_types,
                })
        if own_events and any(r["enabled"] for r in own_rules):   # after the loop, because a window needs every transfer of this check
            fresh = [behaviour._flow_row(stamp, t) if (stamp := _parse_time(t.get("timestamp"))) else None for t, *_ in own_events]
            flow = custom_rules.Flow([*({**behaviour._stored_flow(db, watch_id), **{r["key"]: r for r in fresh if r}}).values()], custom_rules.categories_of(db, watch["network"], watch["tenant_id"]))
            for (t, info, cp, is_new_cp, seen_transfer), row in zip(own_events, fresh):
                matched = custom_rules.matches(own_rules, t, labels.get(cp, []), is_new_cp, flow, row)
                if matched:
                    alert_record.TRANSFER.set({**seen_transfer, "matched_rules": matched})
                    raised += _raise_alert(db, watch, "custom_rule", ("Your rule matched: " + ", ".join(m["name"] for m in matched))[:200],
                                           {**info, "rules": matched}, t["tx_hash"], severity=max((m["severity"] for m in matched), key=SEVERITY.get))
        alert_record.TRANSFER.set(None)
        if suppressed_noise_records:
            canonical = json.dumps(suppressed_noise_records, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
            fingerprint = hashlib.sha256(canonical.encode("ascii")).hexdigest()
            audit.ensure_audit_schema(db)
            already_audited = db.execute(
                "SELECT 1 FROM audit_log WHERE action=? AND target_type=? AND target_id=? LIMIT 1",
                ("monitoring.noise_alerts_suppressed", "monitor_alert_suppression", fingerprint),
            ).fetchone()
            if not already_audited:
                audit.record(
                    db, "monitoring.noise_alerts_suppressed", actor={"email": "system:monitoring"},
                    tenant_id=watch["tenant_id"], target_type="monitor_alert_suppression", target_id=fingerprint,
                    details={
                        "watch_id": watch_id,
                        "network": watch["network"],
                        "suppressed_alert_count": suppressed_noise_alerts,
                        "transfer_count": len(suppressed_noise_records),
                        "transfers": suppressed_noise_records[:SUPPRESSION_AUDIT_PREVIEW_LIMIT],
                        "omitted_transfer_count": max(0, len(suppressed_noise_records) - SUPPRESSION_AUDIT_PREVIEW_LIMIT),
                        "coverage_complete": not bool(page.get("gap")),
                        "scope": ["activity", "new_counterparty"],
                        "method": "existing adapter poisoning flags; heuristic suppression only",
                        "limitations": "No sanctions, flagged-inflow, high-risk-counterparty, or threshold alerts are suppressed.",
                    },
                )
        if not baseline and behaviour_events:
            raised += behaviour.analyse(db, watch, behaviour_events, previous_activity,
                                        lambda t: _d((customer_limits.amount_line(limits, t) or {}).get("value")), gap=bool(page.get("gap")))
            loop_pairs = behaviour.loops_to_check(db, watch, behaviour_events)
        checked_at = now_iso()
        if page.get("gap") and not baseline:
            # Always raised (not a rule toggle): the investigator must know this window is incomplete.
            raised += _raise_alert(db, watch, "coverage_gap", "Monitoring coverage gap: transfers may have been missed",
                                   {"reason": page.get("gap_reason"), "pages_read": page.get("pages"),
                                    "previous_check": rules.get("last_success_at"), "this_check": checked_at,
                                    "transfers_read": len(items)}, f"gap:{rules.get('last_success_at') or 'initial'}")
        rules.update(baseline_done=1, last_checked_at=checked_at, last_attempt_at=checked_at,
                     last_error=page["gap_reason"] if page["gap"] else None, last_error_code="gap" if page["gap"] else None)
        if not page["gap"]:
            rules["last_success_at"] = checked_at
        _save_rules(db, rules)
    histories, loops = {}, None
    if hop_candidates:
        histories = await flagged_inflow.sender_histories(get_adapter(watch["network"]), [cp for _, cp, _ in hop_candidates])
        with connect() as db:
            exposed = flagged_inflow.one_hop(db, watch, histories)
            for t, cp, info in hop_candidates:
                if cp in exposed:
                    alert_record.TRANSFER.set({"transfer": t, "labels": [], "new_counterparty": None})
                    raised += _raise_alert(db, watch, "flagged_inflow_indirect",
                                           "Incoming funds from a sender that recently received from a flagged address",
                                           {**info, "exposure": exposed[cp], "hops": 2}, t["tx_hash"])
        alert_record.TRANSFER.set(None)
    if loop_pairs:  # S6.14.12: only now, with no database connection open, and only for pairs that already fit
        senders = [s for s in dict.fromkeys(back["counterparty"] for _, back in loop_pairs) if s not in histories][:behaviour.MAX_LOOP_SENDERS]
        histories = {**histories, **await flagged_inflow.sender_histories(get_adapter(watch["network"]), senders)}
        with connect() as db:
            loops = behaviour.loop_alerts(db, watch, loop_pairs, histories)
        raised += loops["raised"]
    pending = await _pending_alerts(watch, rules) if rules.get("alert_pending") and not baseline else None
    if pending:
        raised += pending["alerts"]
    try:
        rechecked = await chain_check.recheck_alerts(watch)
    except Exception as exc:  # this only adds to alerts that exist; the check itself is done
        log.warning("alert transactions of %s could not be checked again: %s", watch_id, type(exc).__name__)
        rechecked = None
    return {"watch_id": watch_id, "status": "baseline" if baseline else "checked", "alerts": raised,
            "suppressed_noise_alerts": suppressed_noise_alerts,
            "transfers_seen": len(items), "pages_read": page.get("pages", 0), "coverage_gap": bool(page.get("gap")),
            **({"alerts_rechecked": rechecked} if rechecked and rechecked["checked"] else {}), **({"pending": pending} if pending else {}), **({"loops": loops} if loops else {})}


async def _pending_alerts(watch, rules: dict) -> dict:
    """Raise one pending_transaction alert per new unconfirmed transfer in the provider's mempool snapshot.
    A failed snapshot is reported in the check result and never fails the watch's confirmed-history check."""
    adapter = get_adapter(watch["network"])
    if not callable(getattr(adapter, "pending", None)):
        return {"status": "not_supported", "alerts": 0}
    try:
        snapshot = await adapter.pending(watch["address"])
    except ChainError as exc:
        return {"status": "error", "error": str(exc), "alerts": 0}
    raised = 0
    with connect() as db:
        for tx in snapshot.get("transactions", []):
            for t in tx.get("transfers", []):
                if t.get("direction") not in ("in", "out"):
                    continue
                if rules["direction"] != "both" and t["direction"] != rules["direction"]:
                    continue
                cp = t.get("to_address") if t["direction"] == "out" else t.get("from_address")
                raised += _raise_alert(db, watch, "pending_transaction",
                                       f"Unconfirmed {t['direction'] == 'in' and 'incoming' or 'outgoing'} transfer: "
                                       f"{t.get('amount')} {t.get('asset')}",
                                       {"direction": t["direction"], "counterparty": cp, "asset": t.get("asset"),
                                        "amount": t.get("amount"), "fee": tx.get("fee"), "inputs": tx.get("inputs", []),
                                        "observed_at": snapshot.get("observed_at"), "source": snapshot.get("source"),
                                        "note": ("Seen in the provider's mempool, not confirmed. It can still be replaced "
                                                 "or dropped; check its lifecycle with the recorded inputs.")},
                                       "pending:" + tx["txid"])
                break  # one alert per transaction
    return {"status": "checked", "transactions": snapshot.get("transaction_count", 0), "alerts": raised}


def end_expired(db, today: str | None = None) -> int:
    """S6.15.01: switch off temporary watches whose last day (UTC) has passed and tell the owner, so the stop is never silent."""
    today = today or datetime.now(timezone.utc).date().isoformat()
    rows = db.execute("""SELECT w.*, r.ends_on FROM watchlist w JOIN monitor_rules r ON r.watch_id=w.id
                         WHERE w.kind='watch' AND r.enabled=1 AND r.ends_on IS NOT NULL AND r.ends_on<?""", (today,)).fetchall()
    for w in rows:
        db.execute("UPDATE monitor_rules SET enabled=0, updated_at=? WHERE watch_id=?", (now_iso(), w["id"]))
        _raise_alert(db, w, "monitoring_ended", f"Temporary monitoring ended after {w['ends_on']}",
                     {"last_day": w["ends_on"], "note": "This wallet is no longer checked. Set a new last day, or clear it, to continue."}, f"ended:{w['ends_on']}")
    return len(rows)


async def run_monitoring(owner_user_id: str | None = None, network_id: str | None = None) -> dict:
    full_cycle = owner_user_id is None and network_id is None
    if full_cycle:
        STATE.update(run_in_progress=True, run_started_at=now_iso(), next_run_at=None)
    try:
        with connect() as db:
            ensure_schema(db)
            end_expired(db)
            sql = """SELECT w.id FROM watchlist w LEFT JOIN monitor_rules r ON r.watch_id=w.id
                     WHERE w.kind='watch' AND COALESCE(r.enabled,1)=1"""
            params = []
            if owner_user_id:
                sql += " AND w.owner_user_id=?"; params.append(owner_user_id)
            if network_id:
                sql += " AND w.network=?"; params.append(network_id)
            rows = db.execute(sql, params).fetchall()
            deferred = []
            if full_cycle:  # S6.15: scheduled cycles are planned by priority, quiet interval, paused providers and budget
                from app.intel import monitor_scheduler
                planned = monitor_scheduler.plan(db, [r[0] for r in rows])
                rows, deferred = [(wid,) for wid in planned["run"]], planned["deferred"]
        results = []
        from app.intel import watch_targets
        for r in rows:
            try:
                results.append(await check_watch(r[0]))
                extra = await watch_targets.check_targets(r[0])
                if extra:
                    results[-1]["alerts"] = results[-1].get("alerts", 0) + extra
            except Exception as exc:  # one bad address must not stop the others
                log.warning("monitoring check failed for %s: %s", r[0], type(exc).__name__)
                results.append({"watch_id": r[0], "status": "error", "error": type(exc).__name__})
        if full_cycle:
            from app.intel import stablecoin_health
            await stablecoin_health.baseline()
        # A BNB block event only rechecks BNB address watches; Safe checks stay on the slower polling loop.
        if network_id is None:
            from app.intel import safe_monitor
            try:
                safe = await safe_monitor.run_safe_monitoring(owner_user_id)
                results.extend(safe["results"])
            except Exception as exc:
                log.warning("safe monitoring run failed: %s", type(exc).__name__)
        summary = {"checked": len(results), "alerts": sum(x.get("alerts", 0) for x in results),
                   "suppressed_noise_alerts": sum(x.get("suppressed_noise_alerts", 0) for x in results),
                   "errors": sum(x.get("status") == "error" for x in results),
                   "coverage_gaps": sum(bool(x.get("coverage_gap")) for x in results), "finished_at": now_iso(),
                   "deferred": len(deferred), "deferred_reasons": {
                       reason: sum(d["reason"] == reason for d in deferred) for reason in {d["reason"] for d in deferred}}}
        if owner_user_id is None:
            STATE.update(last_run_at=summary["finished_at"], last_run_summary=summary)
        return {**summary, "results": results}
    finally:
        if full_cycle:
            # Do not leave the due timestamp for this cycle visible as the next cycle.
            STATE.update(run_in_progress=False, run_started_at=None)
            minutes = interval_minutes()
            STATE["next_run_at"] = ((datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
                                    if minutes > 0 else None)


# ---- Fast unconfirmed-transfer checks ----------------------------------------------------------------------------
# Opt-in watches (alert_pending) on networks with a usable free source. Everything else stays on the normal cycle.
PENDING_NETWORKS = ("bitcoin", "litecoin", "ethereum")
PENDING_MAX_WATCHES = 20
PENDING_STATE = {"last_run_at": None, "last_summary": None}
_PENDING_CHECKED: dict[str, float] = {}
_NONCE_GAPS: dict[str, tuple[int, int]] = {}


def pending_interval_seconds() -> int:
    """Seconds between checks (AMLPRO_PENDING_INTERVAL_SECONDS, default 90, minimum 60, 0 turns the loop off)."""
    try:
        value = int(os.getenv("AMLPRO_PENDING_INTERVAL_SECONDS", "").strip() or 90)
    except ValueError:
        return 90
    return 0 if value <= 0 else max(60, value)


async def _nonce_gap_alert(watch) -> dict:
    """Ethereum: public nodes expose no mempool search, but a pending nonce above the mined one means the wallet has
    sent a transaction that is not mined yet. Two checks in a row must agree, because two nodes can be a block apart."""
    adapter = get_adapter(watch["network"])
    try:
        mined = int(await adapter.rpc("eth_getTransactionCount", [watch["address"], "latest"], cache=False), 16)
        queued = int(await adapter.rpc("eth_getTransactionCount", [watch["address"], "pending"], cache=False), 16)
    except (ChainError, TypeError, ValueError) as exc:
        _NONCE_GAPS.pop(watch["id"], None)
        return {"status": "error", "error": type(exc).__name__, "alerts": 0}
    previous = _NONCE_GAPS.get(watch["id"])
    _NONCE_GAPS[watch["id"]] = (mined, queued)
    if queued <= mined or previous != (mined, queued):
        return {"status": "checked", "alerts": 0}
    with connect() as db:
        raised = _raise_alert(db, watch, "pending_transaction",
                              f"{queued - mined} outgoing transaction(s) sent but not mined yet",
                              {"direction": "out", "mined_nonce": mined, "pending_nonce": queued, "observed_at": now_iso(),
                               "source": adapter.source_name(),
                               "note": "The node reports a pending nonce above the mined one. Recipient, amount and hash are "
                                       "not available this way, and incoming transfers cannot be seen before they are mined."},
                              f"pending-nonce:{mined}")
    return {"status": "checked", "alerts": int(raised)}


async def run_pending_checks() -> dict:
    """One fast cycle: least recently checked watches first, paused providers skipped."""
    from app.intel.monitor_scheduler import _paused_networks
    with connect() as db:
        ensure_schema(db)
        marks = ",".join("?" * len(PENDING_NETWORKS))
        watches = [dict(r) for r in db.execute(
            f"""SELECT w.* FROM watchlist w JOIN monitor_rules r ON r.watch_id=w.id
                WHERE w.kind='watch' AND r.enabled=1 AND r.alert_pending=1 AND r.baseline_done=1
                  AND w.network IN ({marks}) ORDER BY w.created_at, w.id""", PENDING_NETWORKS)]
    active = {w["id"] for w in watches}
    for cache in (_PENDING_CHECKED, _NONCE_GAPS):
        for gone in set(cache) - active:
            cache.pop(gone, None)
    paused = _paused_networks({w["network"] for w in watches})
    due = sorted((w for w in watches if w["network"] not in paused), key=lambda w: _PENDING_CHECKED.get(w["id"], 0.0))
    alerts = errors = 0
    for watch in due[:PENDING_MAX_WATCHES]:
        _PENDING_CHECKED[watch["id"]] = asyncio.get_running_loop().time()
        try:
            if watch["network"] == "ethereum":
                result = await _nonce_gap_alert(watch)
            else:
                with connect() as db:
                    rules = _rules(db, watch["id"])
                result = await _pending_alerts(watch, rules)
        except Exception as exc:  # one watch must not stop the others
            _NONCE_GAPS.pop(watch["id"], None)
            log.warning("pending check failed for %s: %s", watch["id"], type(exc).__name__)
            result = {"status": "error", "alerts": 0}
        alerts += result["alerts"]
        errors += result["status"] == "error"
    summary = {"eligible": len(watches), "checked": min(len(due), PENDING_MAX_WATCHES), "alerts": alerts, "errors": errors,
               "waiting": max(0, len(due) - PENDING_MAX_WATCHES), "paused": len(watches) - len(due)}
    PENDING_STATE.update(last_run_at=now_iso(), last_summary=summary)
    return summary


async def pending_loop():
    while (seconds := pending_interval_seconds()) > 0:
        await asyncio.sleep(seconds)
        try:
            await run_pending_checks()
        except Exception as exc:
            log.warning("pending checks failed: %s", type(exc).__name__)


async def background_loop():
    """Periodic polling remains enabled as the completeness and reconnection fallback."""
    while True:
        minutes = interval_minutes()
        if minutes <= 0:
            STATE["next_run_at"] = None
            return
        STATE["next_run_at"] = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
        await asyncio.sleep(minutes * 60)
        try:
            await run_monitoring()
        except Exception as exc:
            log.warning("monitoring run failed: %s", type(exc).__name__)
        try:  # S6.18: retry failed channel deliveries whose time has come
            from app.intel.alert_channels import retry_due
            await asyncio.to_thread(retry_due)
        except Exception as exc:
            log.warning("alert delivery retry failed: %s", type(exc).__name__)
        try:  # S6.18.01: open critical and high alerts past their deadline
            await asyncio.to_thread(alert_escalation.escalate_overdue)
        except Exception as exc:
            log.warning("alert escalation failed: %s", type(exc).__name__)
        try:  # S04-09: little room on the volume, or most networks unreadable
            from app import operator_notice
            await asyncio.to_thread(operator_notice.disk)
            await asyncio.to_thread(operator_notice.networks)
        except Exception as exc:
            log.warning("operator notice failed: %s", type(exc).__name__)
        try:  # S6.19.03: once per UTC day, only for investigators who asked for it
            from app.intel import digest
            await asyncio.to_thread(digest.send_due)
        except Exception as exc:
            log.warning("daily digest failed: %s", type(exc).__name__)


async def _has_watches(network: str = BSC_EVENT_NETWORK) -> bool:
    with connect() as db:
        ensure_schema(db)
        row = db.execute("""SELECT 1 FROM watchlist w LEFT JOIN monitor_rules r ON r.watch_id=w.id
                            WHERE w.kind='watch' AND w.network=? AND COALESCE(r.enabled,1)=1 LIMIT 1""",
                         (network,)).fetchone()
    return row is not None


_has_bsc_watches = _has_watches


async def process_new_head(message: dict, subscription_id: str, last_block: str | None,
                           last_check: float, now: float | None = None,
                           network: str = BSC_EVENT_NETWORK) -> tuple[str | None, float, bool]:
    """Validate a newHeads notification and trigger a bounded history check on that network's watches.

    Subscription notifications are only a scheduling hint. Alert facts still come from the normal history
    adapter and keep its source provenance and coverage limitations.
    """
    params = message.get("params") if isinstance(message, dict) else None
    result = params.get("result") if isinstance(params, dict) and params.get("subscription") == subscription_id else None
    if message.get("method") != "eth_subscription" or not isinstance(result, dict):
        return last_block, last_check, False
    block_hash = result.get("hash")
    if not isinstance(block_hash, str) or not block_hash.startswith("0x"):
        return last_block, last_check, False
    if block_hash == last_block:
        return last_block, last_check, False
    SUBSCRIPTION_STATES[network].update(status="active", last_event_at=now_iso(), last_block=result.get("number"),
                              last_error=None)
    tick = asyncio.get_running_loop().time() if now is None else now
    if tick - last_check < EVENT_RECHECK_SECONDS:
        return block_hash, last_check, True
    SUBSCRIPTION_STATES[network]["last_check_at"] = now_iso()
    summary = await run_monitoring(network_id=network)
    SUBSCRIPTION_STATES[network]["last_summary"] = {k: summary.get(k) for k in ("checked", "alerts", "errors")}
    return block_hash, tick, True


async def event_subscription_loop(network: str = BSC_EVENT_NETWORK):
    """Use a free keyless newHeads WebSocket as a bounded trigger for one network; polling remains authoritative."""
    delay = 5
    state = SUBSCRIPTION_STATES[network]
    while subscription_enabled(network):
        try:
            if not await _has_watches(network):
                state.update(status="idle", connected=False, subscribed=False)
                await asyncio.sleep(60)
                continue
            import websockets
            async with websockets.connect(subscription_url(network), open_timeout=10, close_timeout=3,
                                          ping_interval=20, ping_timeout=20, max_size=1_048_576) as ws:
                state.update(status="connected", connected=True, subscribed=False, last_error=None)
                await ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_subscribe", "params": ["newHeads"]}))
                ack = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))
                subscription_id = ack.get("result") if ack.get("id") == 1 and not ack.get("error") else None
                if not isinstance(subscription_id, str) or not subscription_id:
                    raise RuntimeError("subscription rejected")
                state.update(status="waiting_for_event", subscribed=False)
                last_block, last_check = None, 0.0
                received_event = False
                while True:
                    raw = await asyncio.wait_for(ws.recv(), timeout=35 if not received_event else None)
                    message = json.loads(raw)
                    last_block, last_check, handled = await process_new_head(
                        message, subscription_id, last_block, last_check, network=network)
                    if handled:
                        received_event = True
                        state.update(subscribed=True)
        except asyncio.CancelledError:
            state.update(status="stopped", connected=False, subscribed=False)
            raise
        except Exception as exc:
            state.update(status="polling_fallback", connected=False, subscribed=False,
                                      last_error=type(exc).__name__)
            log.info("%s event subscription unavailable; periodic polling remains active (%s)", network, type(exc).__name__)
            await asyncio.sleep(delay)
            delay = min(300, delay * 2)
        else:
            delay = 5


async def event_subscription_loops():
    """One bounded new-block loop per enabled network (S6.5)."""
    await asyncio.gather(*(event_subscription_loop(n) for n in subscription_networks()))


# ------------------------------------------------------------------ API

class RulesIn(BaseModel):
    model_config = {"extra": "forbid"}
    enabled: bool = True
    direction: str = Field(default="both", pattern="^(in|out|both)$")
    large_threshold: str | None = Field(default=None, max_length=40)
    assets: str = Field(default="", max_length=500)
    alert_activity: bool = False
    alert_new_counterparty: bool = True
    alert_high_risk: bool = True
    alert_sanctions: bool = True
    alert_pending: bool = False
    alert_flagged_inflow: bool = True
    alert_flagged_hop: bool = False
    alert_destinations: bool = True
    ends_on: str | None = Field(default=None, pattern=r"^(|\d{4}-\d{2}-\d{2})$")   # last day of temporary monitoring (UTC)
    pause_reason: str | None = Field(default=None, max_length=300)   # asked for when monitoring is switched off (M01-10)
    inherit: list[Literal[customer_limits.GOVERNED]] = Field(default_factory=list, max_length=20)   # leave to the customer or the default

    @field_validator("ends_on")
    @classmethod
    def real_date(cls, value):
        if value:
            date.fromisoformat(value)
        return value


def _own_watch(db, watch_id: str, user: dict):
    w = db.execute("SELECT * FROM watchlist WHERE id=? AND kind='watch'", (watch_id,)).fetchone()
    if w is None or w["owner_user_id"] != user["id"] or w["tenant_id"] != user.get("tenant_id", "default"):
        raise HTTPException(status_code=404, detail="Watched address not found")
    return w


async def reconcile_watch(watch_id: str, max_pages: int = RECONCILE_PAGES) -> dict:
    """Missed-transfer reconciliation (S6.19.02): re-run a watch's check with a deeper page budget so a window left
    incomplete by a coverage gap is read to its end. Transfers found there go through the normal alert rules
    (alerts are idempotent). When the window closes, open coverage-gap alerts of the watch are resolved with a note;
    when it does not, they stay open and the result says how far the walk got."""
    token = _CATCHUP_OVERRIDE.set(max(1, min(int(max_pages), RECONCILE_PAGES)))
    try:
        result = await check_watch(watch_id)
    finally:
        _CATCHUP_OVERRIDE.reset(token)
    closed = result.get("status") == "checked" and not result.get("coverage_gap")
    resolved = 0
    with connect() as db:
        ensure_schema(db)
        watch = db.execute("SELECT * FROM watchlist WHERE id=?", (watch_id,)).fetchone()
        if closed and watch is not None:
            stamp = now_iso()
            gaps = db.execute("SELECT id FROM monitor_alerts WHERE watch_id=? AND alert_type='coverage_gap' AND status!='resolved'",
                              (watch_id,)).fetchall()
            for (alert_id,) in gaps:
                db.execute("UPDATE monitor_alerts SET status='resolved', resolved_at=?, updated_at=? WHERE id=?",
                           (stamp, stamp, alert_id))
                db.execute("INSERT INTO monitor_alert_comments (id,alert_id,tenant_id,user_id,body,created_at) VALUES (?,?,?,?,?,?)",
                           (str(uuid.uuid4()), alert_id, watch["tenant_id"], "system:monitoring",
                            f"Reconciled: the missed window was read to its end ({result.get('pages_read', 0)} page(s), "
                            f"{result.get('transfers_seen', 0)} transfer(s)); alerts for missed transfers were raised by the normal rules.",
                            stamp))
                resolved += 1
        if watch is not None:
            audit.record(db, "monitoring.reconciled", actor={"email": "system:monitoring"}, tenant_id=watch["tenant_id"],
                         target_type="watch", target_id=watch_id,
                         details={"closed": closed, "pages_read": result.get("pages_read"), "alerts": result.get("alerts"),
                                  "gaps_resolved": resolved})
    return {**result, "window_closed": closed, "coverage_gaps_resolved": resolved,
            "note": None if closed else "The missed window is still not fully read; the coverage-gap alert stays open."}


@router.post("/watches/{watch_id}/reconcile")
async def reconcile(watch_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        _own_watch(db, watch_id, user)
    return await reconcile_watch(watch_id)


@router.get("/status")
def status(user=Depends(get_current_user), after_watch: str | None = Query(None, min_length=1, max_length=80)):
    return {"outage_summary": _outage_summary(user, after_watch),
            "interval_minutes": interval_minutes(), "background_job": interval_minutes() > 0,
            "last_run_at": STATE["last_run_at"], "last_run": STATE["last_run_summary"],
            "coverage": coverage_statement(), "real_time": False,
            "mode": "websocket_accelerated_polling" if subscription_enabled() else "polling",
            "event_subscription": subscription_status(),
            "event_subscriptions": [subscription_status(n) for n in EVENT_NETWORKS],
            "pending_checks": {"interval_seconds": pending_interval_seconds(), "networks": list(PENDING_NETWORKS),
                               "max_watches_per_cycle": PENDING_MAX_WATCHES, "last_run_at": PENDING_STATE["last_run_at"]},
            "missed_page_recovery": {"max_pages_per_check": catchup_pages(), "page_size": PAGE_SIZE},
            "next_run_at": STATE["next_run_at"]}


def _rules_view(db, watch) -> dict:
    rules = _rules(db, watch["id"])
    return {**rules, "own_fields": sorted(customer_limits.own_fields(rules)), "limits": customer_limits.effective(db, watch, rules),
            "limits_note": customer_limits.NOTE}


@router.get("/rules/{watch_id}")
def get_rules(watch_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        return _rules_view(db, _own_watch(db, watch_id, user))


@router.get("/health/{watch_id}")
def watch_health(watch_id: str, user=Depends(get_current_user)):
    """Return bounded operational health for one watch owned by the caller.

    The next check is an estimate based on the configured global polling cycle. A
    watch may run later in that cycle because checks are processed sequentially.
    Raw provider exception text is deliberately not returned from this endpoint.
    """
    with connect() as db:
        ensure_schema(db)
        watch = _own_watch(db, watch_id, user)
        rules = _rules(db, watch_id)
        open_gaps = db.execute(
            """SELECT COUNT(*) FROM monitor_alerts WHERE watch_id=? AND tenant_id=? AND owner_user_id=?
               AND alert_type='coverage_gap' AND status IN ('open', 'acknowledged')""",
            (watch_id, watch["tenant_id"], watch["owner_user_id"]),
        ).fetchone()[0]

    return _health_record(watch, rules, open_gaps, datetime.now(timezone.utc), interval_minutes())


def _outage_summary(user: dict, after_watch: str | None = None) -> dict:
    """Bound the dashboard query and never expose raw errors or other owners' watches."""
    limit = 100
    with connect() as db:
        ensure_schema(db)
        owner = (user.get("tenant_id", "default"), user["id"])
        after_time = None
        if after_watch is not None:
            anchor = db.execute(
                "SELECT created_at FROM watchlist WHERE kind='watch' AND tenant_id=? AND owner_user_id=? AND id=?",
                (*owner, after_watch),
            ).fetchone()
            if anchor is None:
                raise HTTPException(status_code=404, detail="Watch page unavailable. Reload the newest watches.")
            after_time = anchor["created_at"]
        rows = db.execute(
            """SELECT w.id, w.network, w.address, w.created_at, r.last_attempt_at, r.last_success_at,
                      r.last_error, COALESCE(r.enabled, 1) AS enabled,
                      (SELECT COUNT(*) FROM monitor_alerts a WHERE a.watch_id=w.id AND a.tenant_id=w.tenant_id
                       AND a.owner_user_id=w.owner_user_id AND a.alert_type='coverage_gap'
                       AND a.status IN ('open','acknowledged')) AS open_gaps
               FROM watchlist w LEFT JOIN monitor_rules r ON r.watch_id=w.id
               WHERE w.kind='watch' AND w.tenant_id=? AND w.owner_user_id=?
                 AND (? IS NULL OR w.created_at < ? OR (w.created_at = ? AND w.id > ?))
               ORDER BY w.created_at DESC, w.id LIMIT ?""",
            (*owner, after_time, after_time, after_time, after_watch, limit + 1),
        ).fetchall()
    now, minutes = datetime.now(timezone.utc), interval_minutes()
    counts, attention = {}, []
    for row in rows[:limit]:
        health = _health_record(row, dict(row), row["open_gaps"], now, minutes)
        state = health["outage_impact"]["status"]
        counts[state] = counts.get(state, 0) + 1
        if state in ("gap_reported", "check_failed", "overdue"):
            attention.append({"watch_id": row["id"], "network": row["network"], "address": row["address"],
                              "status": state, "missed_runs": health["missed_runs"],
                              "unresolved_gap_alerts": row["open_gaps"]})
    summary = {"assessed": min(len(rows), limit), "truncated": len(rows) > limit,
               "counts": counts, "attention": attention}
    if len(rows) > limit:
        summary["next_watch"] = rows[limit - 1]["id"]
    return summary


# M04-06: the stored code of the error, what the page calls it, and what the reader can do.
FAILURES = {
    "rate_limited": ("provider_rate_limited", "The data provider temporarily limited requests.", "Nothing to do now: the next check tries again. A free key in the Control centre raises the limit on some networks."),
    "provider_budget_exhausted": ("request_budget_used", "This check used all the requests that one check may send.", "Press Check now, or wait for the next check; it goes on from the saved place."),
    "not_configured": ("provider_refused", "The data provider refused the request: a key is missing or not valid, or it blocks this server.", "The Super Admin can check the key of this network in the Control centre."),
    "not_supported": ("not_supported", "The data source of this network has no history that AMLPro can read.", "Watch this address with another tool, or ask the Super Admin for another source."),
    "not_found": ("target_not_found", "The data source does not know this address.", "Check the address and the network of this watch. A new address appears after its first transfer."),
    "invalid_cursor": ("position_lost", "The saved place in the history is no longer valid.", "Press Check now. If it stays, read the missed transfers from the coverage gap alert."),
    "source_unavailable": ("provider_unavailable", "The data provider could not be reached or gave an unusable answer.", "Nothing to do now: the next check tries again. The network page shows whether the source is down for everybody."),
    "gap": ("history_gap", "The last check could not read every transfer since the check before.", "Open the coverage gap alert and choose Read missed transfers."),
}


def _health_record(watch, rules: dict, open_gaps: int, now: datetime, minutes: int) -> dict:
    watch_id = watch["id"]
    if not rules["enabled"]:
        minutes = 0
    last_attempt = _parse_time(rules.get("last_attempt_at"))
    run_started = _parse_time(STATE.get("run_started_at"))
    pending_current_cycle = bool(
        STATE.get("run_in_progress") and run_started and
        (last_attempt is None or last_attempt < run_started)
    )
    if minutes > 0:
        if last_attempt is not None:
            # Per-watch schedule takes precedence over a stale global due timestamp.
            per_watch_next = last_attempt + timedelta(minutes=minutes)
            global_next = _parse_time(STATE.get("next_run_at"))
            next_check = max(per_watch_next, global_next) if global_next and global_next > last_attempt else per_watch_next
        else:
            # With a cycle currently running the watch may still be queued; its exact turn is unknown.
            global_next = _parse_time(STATE.get("next_run_at"))
            created = _parse_time(watch["created_at"]) if watch["created_at"] else None
            next_check = global_next or (created + timedelta(minutes=minutes) if created else now + timedelta(minutes=minutes))
        if pending_current_cycle:
            next_check = None
        if last_attempt is None:
            missed_runs = None
        else:
            due_after_attempt = last_attempt + timedelta(minutes=minutes)
            missed_runs = (max(0, int((now - due_after_attempt).total_seconds() // (minutes * 60)) + 1)
                           if now >= due_after_attempt else 0)
            # A due poll already in progress is pending, not missed.
            if pending_current_cycle and missed_runs:
                missed_runs -= 1
    else:
        next_check, missed_runs = None, 0
        pending_current_cycle = False

    if minutes and not pending_current_cycle and missed_runs and missed_runs > 0:
        # The stored due time is already in the past; the exact next global run may vary.
        # Report an immediate estimate instead of presenting that stale timestamp as a future check.
        next_check = now

    has_error = bool(rules.get("last_error"))
    if not minutes:
        retry_state = "manual_retry_only" if has_error else "manual_checks_only"
    elif pending_current_cycle:
        retry_state = "retry_in_progress" if has_error else "check_in_progress"
    elif missed_runs and missed_runs > 0:
        retry_state = "retry_overdue" if has_error else "check_overdue"
    elif has_error:
        retry_state = "retry_on_next_poll"
    else:
        retry_state = "scheduled"

    failure = None
    if has_error:
        lowered, known = str(rules["last_error"]).lower(), FAILURES.get(rules.get("last_error_code"))
        if known:
            code, summary = known[:2]
        elif "timeout" in lowered or "timed out" in lowered:
            code, summary = "provider_timeout", "The data provider did not respond before the request timed out."
        elif "429" in lowered or "rate limit" in lowered or "too many requests" in lowered:
            code, summary = "provider_rate_limited", "The data provider temporarily limited requests."
        elif any(term in lowered for term in ("connection", "unavailable", "network error", "connecterror")):
            code, summary = "provider_unavailable", "The data provider could not be reached."
        else:
            code, summary = "provider_error", "The last monitoring check failed. Sensitive provider details are hidden."
        advice = next((a for c, _, a in FAILURES.values() if c == code), "Press Check now later. If it goes on failing, tell the Super Admin.")
        failure = {"code": code, "summary": summary, "advice": advice, "recorded_at": rules.get("last_attempt_at")}

    # A successful page read can coexist with unresolved gaps on later pages.
    last_success = _parse_time(rules.get("last_success_at"))
    elapsed = int((now - last_success).total_seconds()) if last_success and last_success <= now else None
    if open_gaps:
        impact = "gap_reported"
    elif not rules["enabled"]:
        impact = "disabled"
    elif has_error:
        impact = "check_failed"
    elif missed_runs:
        impact = "overdue"
    elif elapsed is None or missed_runs is None:
        impact = "unknown"
    else:
        impact = "no_disruption_reported"

    return {
        "watch_id": watch_id,
        "last_check_at": rules.get("last_checked_at"),
        "last_attempt_at": rules.get("last_attempt_at"),
        "last_success_at": rules.get("last_success_at"),
        "next_check_at": next_check.isoformat() if next_check else None,
        "next_check_is_estimate": bool(minutes),
        "check_state": ("manual_only" if not minutes else
                        "pending_current_cycle" if pending_current_cycle else
                        "overdue" if missed_runs and missed_runs > 0 else "scheduled"),
        "missed_runs": missed_runs,
        "outage_impact": {"status": impact, "unresolved_gap_alerts": open_gaps,
                          "seconds_since_success": elapsed},
        "retry_state": retry_state,
        "retry_after": next_check.isoformat() if has_error and next_check else None,
        "last_alert_delay_seconds": rules.get("last_alert_delay_seconds"),
        "last_alert_delay_measured_at": rules.get("last_alert_delay_measured_at"),
        "last_alert_delay_basis": "observed transfer timestamp to AMLPro alert insertion; provider indexing and source timestamp accuracy affect this measurement",
        "failure": failure,
    }


@router.put("/rules/{watch_id}")
def put_rules(watch_id: str, payload: RulesIn, user=Depends(get_current_user)):
    if payload.large_threshold not in (None, "") and (_d(payload.large_threshold) is None or _d(payload.large_threshold) <= 0):
        raise HTTPException(status_code=422, detail="Large-transaction threshold must be a positive number")
    with connect() as db:
        ensure_schema(db)
        watch = _own_watch(db, watch_id, user)
        r = _rules(db, watch_id)
        kept_end, was_on = r.get("ends_on"), bool(r["enabled"])
        r.update({k: (int(v) if isinstance(v, bool) else v) for k, v in payload.model_dump(exclude={"inherit", "pause_reason"}).items()})
        r["large_threshold"] = payload.large_threshold or None
        for field in payload.inherit:
            r[field] = int(customer_limits.ALERTS[field][1]) if field in customer_limits.ALERTS else None
        r["own_fields"] = json.dumps(sorted((payload.model_fields_set & set(customer_limits.GOVERNED)) - set(payload.inherit)))
        if was_on and not r["enabled"] and len((payload.pause_reason or "").strip()) < 5:
            raise HTTPException(status_code=422, detail="Say why monitoring of this wallet is paused (at least 5 characters)")
        r["pause_reason"] = None if r["enabled"] else ((payload.pause_reason or "").strip() or r.get("pause_reason"))
        r["ends_on"] = (payload.ends_on or None) if "ends_on" in payload.model_fields_set else kept_end
        if r["enabled"] and r["ends_on"] and r["ends_on"] < datetime.now(timezone.utc).date().isoformat():
            raise HTTPException(status_code=422, detail="The last day has passed. Choose a later day or clear it")
        _save_rules(db, r)
        audit.record(db, "monitoring.rules_updated", actor=user, target_type="watchlist", target_id=watch_id,
                     details=payload.model_dump())
        return _rules_view(db, watch)


@router.post("/run")
async def run_now(user=Depends(get_current_user)):
    """Check now: the signed-in user's monitored addresses (the Super Admin checks everyone's)."""
    result = await run_monitoring(None if user["role"] == SUPER_ADMIN else user["id"])
    audit.record_standalone("monitoring.run", actor=user, details={k: result[k] for k in ("checked", "alerts", "errors")})
    return result


def _alert_scope(user):
    if user["role"] == SUPER_ADMIN:
        return "tenant_id=?", [user.get("tenant_id", "default")]
    return "tenant_id=? AND (owner_user_id=? OR assigned_user_id=?)", [user.get("tenant_id", "default"), user["id"], user["id"]]


def _encode_alert_cursor(created_at: str, alert_id: str) -> str:
    raw = json.dumps([created_at, alert_id], separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_alert_cursor(cursor: str) -> tuple[str, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        value = json.loads(raw)
        if (not isinstance(value, list) or len(value) != 2
                or not all(isinstance(part, str) and part for part in value)):
            raise ValueError("invalid cursor shape")
        return value[0], value[1]
    except (ValueError, TypeError, binascii.Error, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid alert pagination cursor") from exc


def _alert_extras(db, alert_ids: list[str]) -> dict:
    """Assignee e-mail and comment count for a page of alerts."""
    if not alert_ids:
        return {}
    marks = ",".join("?" * len(alert_ids))
    out = {i: {"assignee_email": None, "comment_count": 0} for i in alert_ids}
    for r in db.execute(f"""SELECT a.id, u.email FROM monitor_alerts a JOIN users u ON u.id=a.assigned_user_id
                           WHERE a.id IN ({marks})""", alert_ids).fetchall():
        out[r[0]]["assignee_email"] = r[1]
    for r in db.execute(f"""SELECT alert_id, COUNT(*) FROM monitor_alert_comments WHERE alert_id IN ({marks})
                           GROUP BY alert_id""", alert_ids).fetchall():
        out[r[0]]["comment_count"] = r[1]
    for r in db.execute(f"SELECT alert_id, outcome, reason, set_by, set_at FROM alert_outcome_log WHERE alert_id IN ({marks}) ORDER BY id", alert_ids):
        out[r[0]].setdefault("outcomes", []).append({k: r[k] for k in ("outcome", "reason", "set_by", "set_at")})
    return out


@router.get("/alerts")
def list_alerts(status: str | None = Query(default=None, pattern="^(open|acknowledged|resolved)$"),
                network: str | None = Query(default=None, max_length=40),
                severity: str | None = Query(default=None, pattern="^(low|medium|high|critical)$"),
                assigned: str | None = Query(default=None, pattern="^(me|unassigned|any)$"),
                overdue: bool = False, limit: int = Query(default=100, ge=1, le=500),
                cursor: str | None = Query(default=None, max_length=512), user=Depends(get_current_user)):
    where, params = _alert_scope(user)
    evaluated_at = datetime.now(timezone.utc)
    late, late_params = alert_escalation.overdue_clause(evaluated_at)
    if overdue:
        where += f" AND {late}"; params.extend(late_params)
    if status:
        where += " AND status=?"; params.append(status)
    if severity:
        where += " AND severity=?"; params.append(severity)
    if assigned == "me":
        where += " AND assigned_user_id=?"; params.append(user["id"])
    elif assigned == "unassigned":
        where += " AND assigned_user_id IS NULL"
    if network:
        where += " AND network=?"; params.append(network)
    if cursor:
        created_at, alert_id = _decode_alert_cursor(cursor)
        where += " AND (created_at < ? OR (created_at = ? AND id < ?))"
        params.extend((created_at, created_at, alert_id))
    with connect() as db:
        ensure_schema(db)
        rows = db.execute(f"SELECT * FROM monitor_alerts WHERE {where} ORDER BY created_at DESC, id DESC LIMIT ?",
                          (*params, limit + 1)).fetchall()
        counts_where, counts_params = _alert_scope(user)
        counts = dict(db.execute(f"SELECT status, COUNT(*) FROM monitor_alerts WHERE {counts_where} GROUP BY status",
                                 counts_params).fetchall())
        overdue_count = db.execute(f"SELECT COUNT(*) FROM monitor_alerts WHERE {counts_where} AND {late}",
                                       (*counts_params, *late_params)).fetchone()[0]
        has_more = len(rows) > limit
        page = rows[:limit]
        escalations = alert_escalation.for_alerts(db, [dict(r) for r in page], now=evaluated_at)
        extra = _alert_extras(db, [r["id"] for r in page])
    next_cursor = _encode_alert_cursor(page[-1]["created_at"], page[-1]["id"]) if has_more and page else None
    return {"items": [{**_shown(r), "details": json.loads(r["details_json"]), **extra.get(r["id"], {}),
                       "escalation": escalations[r["id"]]} for r in page],
            "counts": counts, "overdue_count": overdue_count, "next_cursor": next_cursor, "has_more": has_more,
            "coverage": coverage_statement()}


def _shown(row) -> dict:
    """An alert for the pages: with the reason of its severity, without the stored transfer record."""
    return {**{k: row[k] for k in row.keys() if k != "record_json"}, "why_this_severity": alert_record.why(row["alert_type"])}


class AlertUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    status: str | None = Field(default=None, pattern="^(open|acknowledged|resolved)$")
    assigned_to: str | None = Field(default=None, max_length=254)
    outcome: str | None = Field(default=None, pattern="^(confirmed|false_positive|undetermined)$")
    reason: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def together(self):
        if (self.outcome or self.reason) and self.status != "resolved":
            raise ValueError("An outcome and its reason belong to resolving an alert")
        return self


def _get_alert(db, alert_id, user):
    where, params = _alert_scope(user)
    row = db.execute(f"SELECT * FROM monitor_alerts WHERE id=? AND {where}", (alert_id, *params)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    return row


@router.get("/alerts/{alert_id}/deliveries")
def alert_deliveries(alert_id: str, user=Depends(get_current_user)):
    """Delivery verification (S6.18): which channels received this alert, attempts and pending retries."""
    from app.intel.alert_channels import deliveries_for
    with connect() as db:
        ensure_schema(db)
        try:
            grouped = json.loads(_get_alert(db, alert_id, user)["details_json"] or "{}").get("notification_grouped_with")
        except (ValueError, AttributeError):
            grouped = None
        return {"alert_id": alert_id, "deliveries": deliveries_for(db, alert_id),
                "grouped_with": grouped if isinstance(grouped, dict) else None,
                "note": "In-app alerts are always kept; channels are retried up to three times (1, 5 and 30 minutes) on "
                        "network errors, rate limits and server errors."}


@router.get("/alerts/{alert_id}")
def get_alert(alert_id: str, user=Depends(get_current_user)):
    """One alert (the link in an alert email opens it directly). Same visibility rules as the list."""
    with connect() as db:
        ensure_schema(db)
        row = _get_alert(db, alert_id, user)
        extra = _alert_extras(db, [row["id"]]).get(row["id"], {})
        # The same deadline and escalation state as the list, so an alert opened from an e-mail link shows it too.
        escalation = alert_escalation.for_alerts(db, [dict(row)])[row["id"]]
    return {**_shown(row), "details": json.loads(row["details_json"]), **extra, "escalation": escalation}


@router.get("/alerts/{alert_id}/record")
def alert_as_record(alert_id: str, user=Depends(get_current_user)):
    """The alert with the rules and the transfer that raised it, a hash, and the same decision made once more from that record."""
    with connect() as db:
        ensure_schema(db)
        out = alert_record.export(db, dict(_get_alert(db, alert_id, user)))
        audit.record(db, "monitoring.alert_record_read", actor=user, target_type="alert", target_id=alert_id, details={"sha256": out["sha256"]})
    return out


def _apply_alert_update(db, alert_id, changes, user, *, expected=None, batch=None):
    row = _get_alert(db, alert_id, user)
    if expected is not None and row["updated_at"] != expected:
        raise HTTPException(status_code=409, detail="Alerts changed. Refresh and review your selection.")
    sets, values = ["updated_at=?"], [now_iso()]
    reopened = False
    if "status" in changes:
        alert_record.check_change(row["status"], changes["status"])
        reopened = row["status"] == "resolved" and changes["status"] == "open"
        if changes["status"] == "resolved" and row["status"] != "resolved":
            reason = (changes.get("reason") or "").strip()
            if changes.get("outcome") and len(reason) >= 5:
                alert_record.save_outcome(db, row, changes["outcome"], reason, user, now_iso())
            elif row["severity"] in alert_record.NEEDS_OUTCOME and not alert_record.has_outcome(db, alert_id):
                raise HTTPException(status_code=422, detail="Say what the alert turned out to be and why (at least 5 characters) before you resolve it")
        sets.append("status=?"); values.append(changes["status"])
        if changes["status"] == "acknowledged" and not row["acknowledged_at"]:
            sets.append("acknowledged_at=?"); values.append(now_iso())
        sets.append("resolved_at=?"); values.append(now_iso() if changes["status"] == "resolved" else None)
    if "assigned_to" in changes:
        email = changes["assigned_to"].strip().lower()
        if not email:
            assignee = None
        else:
            target = db.execute("SELECT id, email FROM users WHERE lower(email)=? AND tenant_id=? AND is_active=1",
                                (email, row["tenant_id"])).fetchone()
            if target is None:
                raise HTTPException(status_code=400, detail="Assignee must be an active user")
            if user["role"] != SUPER_ADMIN and target["id"] != user["id"]:
                raise HTTPException(status_code=403, detail="Investigators can assign alerts only to themselves")
            assignee = target["id"]
        sets.append("assigned_user_id=?"); values.append(assignee)
    db.execute(f"UPDATE monitor_alerts SET {', '.join(sets)} WHERE id=?", (*values, alert_id))
    audit.record(db, "monitoring.alert_updated", actor=user, target_type="alert", target_id=alert_id, details={**changes, **({"reopened": True} if reopened else {}), **(batch or {})})


class AlertSelection(BaseModel):
    model_config = {"extra": "forbid"}
    id: str = Field(min_length=1, max_length=128)
    updated_at: str = Field(min_length=1, max_length=64)


class BulkAlertUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    alerts: list[AlertSelection] = Field(min_length=1, max_length=50)
    changes: AlertUpdate


@router.post("/alerts/bulk")
def bulk_update_alerts(payload: BulkAlertUpdate, user=Depends(get_current_user)):
    changes = payload.changes.model_dump(exclude_none=True)
    if not changes or ("assigned_to" in changes and not changes["assigned_to"].strip()):
        raise HTTPException(status_code=422, detail="Choose a status or active assignee")
    if len({item.id for item in payload.alerts}) != len(payload.alerts):
        raise HTTPException(status_code=422, detail="Duplicate alerts")
    batch = {"batch_id": str(uuid.uuid4()), "batch_size": len(payload.alerts)}
    with connect() as db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        for item in payload.alerts:
            _apply_alert_update(db, item.id, changes, user, expected=item.updated_at, batch=batch)
    return batch


@router.patch("/alerts/{alert_id}")
def update_alert(alert_id: str, payload: AlertUpdate, user=Depends(get_current_user)):
    changes = payload.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Nothing to update")
    with connect() as db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        _apply_alert_update(db, alert_id, changes, user)
        r = db.execute("SELECT * FROM monitor_alerts WHERE id=?", (alert_id,)).fetchone()
        return {**_shown(r), "details": json.loads(r["details_json"])}


class CommentIn(BaseModel):
    model_config = {"extra": "forbid"}
    body: str = Field(min_length=1, max_length=2000)


def _comments(db, alert_id: str) -> list[dict]:
    rows = db.execute("""SELECT c.id, c.body, c.created_at, c.user_id, u.email FROM monitor_alert_comments c
                         LEFT JOIN users u ON u.id=c.user_id WHERE c.alert_id=? ORDER BY c.created_at, c.id""",
                      (alert_id,)).fetchall()
    return [{"id": r["id"], "body": r["body"], "created_at": r["created_at"], "author": r["email"] or "former user"}
            for r in rows]


@router.get("/alerts/{alert_id}/comments")
def list_alert_comments(alert_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_schema(db)
        _get_alert(db, alert_id, user)
        return {"items": _comments(db, alert_id)}


@router.post("/alerts/{alert_id}/comments", status_code=201)
def add_alert_comment(alert_id: str, payload: CommentIn, user=Depends(get_current_user)):
    body = payload.body.strip()
    if not body:
        raise HTTPException(status_code=422, detail="Comment is empty")
    with connect() as db:
        ensure_schema(db)
        row = _get_alert(db, alert_id, user)
        db.execute("INSERT INTO monitor_alert_comments (id,alert_id,tenant_id,user_id,body,created_at) VALUES (?,?,?,?,?,?)",
                   (str(uuid.uuid4()), alert_id, row["tenant_id"], user["id"], body, now_iso()))
        db.execute("UPDATE monitor_alerts SET updated_at=? WHERE id=?", (now_iso(), alert_id))
        audit.record(db, "monitoring.alert_commented", actor=user, target_type="alert", target_id=alert_id,
                     details={"length": len(body)})
        return {"items": _comments(db, alert_id)}


@router.get("/assignees")
def alert_assignees(user=Depends(get_current_user)):
    """Who an alert can be assigned to: any active user of the tenant for a Super Admin, otherwise only yourself."""
    if user["role"] != SUPER_ADMIN:
        return {"items": [{"email": user["email"], "self": True}]}
    with connect() as db:
        rows = db.execute("SELECT email FROM users WHERE tenant_id=? AND is_active=1 ORDER BY lower(email)",
                          (user.get("tenant_id", "default"),)).fetchall()
    return {"items": [{"email": r["email"], "self": r["email"] == user["email"]} for r in rows]}


@router.post("/alerts/{alert_id}/case", status_code=201)
def case_from_alert(alert_id: str, user=Depends(get_current_user)):
    from app.case_management import record_event, utc_now
    from datetime import datetime, timezone
    with connect() as db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        row = _get_alert(db, alert_id, user)
        if row["case_id"]:
            raise HTTPException(status_code=409, detail=f"A case already exists for this alert: {row['case_id']}")
        case_id = "AML-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:8].upper()
        ts = utc_now()
        priority = {"critical": "critical", "high": "high", "medium": "medium"}.get(row["severity"], "low")
        db.execute("""INSERT INTO cases (id,title,description,subject_address,network,status,priority,assigned_to,created_at,
                      updated_at,tenant_id,owner_user_id,assigned_user_id) VALUES (?,?,?,?,?,'open',?,'',?,?,?,?,NULL)""",
                   (case_id, f"Alert: {row['title']}"[:200], f"Created from monitoring alert {alert_id}.", row["address"],
                    row["network"], priority, ts, ts, row["tenant_id"], user["id"]))
        body = (f"Monitoring alert ({row['severity']}): {row['title']}\nNetwork: {row['network']}\nAddress: {row['address']}\n"
                f"Transaction: {row['tx_hash'] or '-'}\nRaised: {row['created_at']}\nDetails: {row['details_json']}")
        db.execute("INSERT INTO case_notes (id, case_id, author, body, created_at) VALUES (?,?,?,?,?)",
                   (str(uuid.uuid4()), case_id, user["email"], body[:10000], ts))
        record_event(db, case_id, "case_created", user["email"], {"from_alert": alert_id}, user=user)
        db.execute("UPDATE monitor_alerts SET case_id=?, status=CASE WHEN status='open' THEN 'acknowledged' ELSE status END, "
                   "updated_at=? WHERE id=?", (case_id, now_iso(), alert_id))
        audit.record(db, "monitoring.case_created", actor=user, target_type="alert", target_id=alert_id, details={"case_id": case_id})
    return {"case_id": case_id, "alert_id": alert_id}


class PrefsIn(BaseModel):
    model_config = {"extra": "forbid"}
    email_enabled: bool = False
    min_severity: str = Field(default="high", pattern="^(low|medium|high|critical)$")
    digest_enabled: bool = False


@router.get("/preferences")
def get_prefs(user=Depends(get_current_user)):
    from app.intel import digest
    with connect() as db:
        digest.ensure_schema(db)
        row = db.execute("SELECT * FROM notification_prefs WHERE user_id=?", (user["id"],)).fetchone()
    from app.auth import smtp_configured
    email_ready = smtp_configured()
    return {"in_app": True, "email_enabled": bool(row and row["email_enabled"]),
            "min_severity": row["min_severity"] if row else "high", "email_configured_on_server": email_ready,
            "digest_enabled": bool(row and row["digest_enabled"]),
            "note": "In-app alerts are always on." + ("" if email_ready else " Email is not configured on this server, so no emails are sent.")}


@router.get("/digest")
def my_digest(hours: int = Query(default=24, ge=1, le=168), user=Depends(get_current_user)):
    """Summary of the caller's watched wallets over the last hours (S6.19.03)."""
    from app.intel import digest
    with connect() as db:
        digest.ensure_schema(db)
        return digest.build(db, user["id"], hours)


@router.put("/preferences")
def put_prefs(payload: PrefsIn, user=Depends(get_current_user)):
    from app.intel import digest
    with connect() as db:
        digest.ensure_schema(db)
        db.execute("""INSERT INTO notification_prefs (user_id,email_enabled,min_severity,updated_at,digest_enabled)
                      VALUES (?,?,?,?,?)
                      ON CONFLICT(user_id) DO UPDATE SET email_enabled=excluded.email_enabled,
                      min_severity=excluded.min_severity, updated_at=excluded.updated_at,
                      digest_enabled=excluded.digest_enabled""",
                   (user["id"], int(payload.email_enabled), payload.min_severity, now_iso(), int(payload.digest_enabled)))
        audit.record(db, "monitoring.preferences_updated", actor=user, target_type="user", target_id=user["id"],
                     details=payload.model_dump())
    return get_prefs(user)
