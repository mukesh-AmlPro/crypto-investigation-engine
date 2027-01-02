"""What an alert keeps about its own decision (final roadmap M03-01, M03-03, M03-04, M03-09, M05-09).

Every alert stores the version of the rules that raised it and, when a transfer raised it, that transfer as AMLPro read it. The rules of a version are saved once
and never changed, so the decision can be read and repeated later, also when the rules of the wallet are different by then.
"""
from __future__ import annotations

import hashlib
import json
import logging
from contextvars import ContextVar
from decimal import Decimal

log = logging.getLogger("amlpro.monitoring")
SEVERITY_TABLE = "severity-1"     # raise it with every change of a severity; the table is pinned in test_alert_record.py
WHY = {
    "sanctions_match": "An exact match with an official sanctions list.",
    "counterparty_designated": "A past counterparty is now on an official sanctions list.",
    "high_risk_counterparty": "The other address has a sourced label of a high-risk category.",
    "flagged_inflow": "The sender is flagged by your organisation or an accepted report.",
    "flagged_outflow": "The receiver is flagged by your organisation or an accepted report.",
    "flagged_inflow_indirect": "The sender received from a flagged address shortly before. That is one step away, so it is not high.",
    "risk_band_increased": "A new assessment is in a higher risk band than the one before.",
    "contract_control_changed": "Who controls the contract, or which code it runs, has changed.",
    "contract_mint_spike": "Far more tokens were created than usual. There can be an ordinary reason.",
    "safe_sanctions_counterparty": "A Safe transaction names an address of an official sanctions list.",
    "safe_pending_high_risk": "A waiting Safe transaction would do something that is hard to undo.",
    "safe_config_changed": "Owners, threshold or modules of the Safe have changed.",
    "safe_pending_transaction": "A Safe transaction waits for confirmations.",
    "safe_execution_failed": "A Safe transaction was executed and failed.",
    "safe_executed": "For information: a Safe transaction was executed.",
    "large_transaction": "The amount reaches a limit that you or the customer's settings name.",
    "custom_rule": "A rule that you wrote matches.",
    "pending_transaction": "The transfer is not confirmed and can still be replaced.",
    "coverage_gap": "Transfers can have been missed, so silence says nothing for that time.",
    "dormant_reactivated": "A pattern in the transfers. It is a lead, not a finding.",
    "velocity_spike": "A pattern in the transfers. It is a lead, not a finding.",
    "possible_structuring": "A pattern in the transfers. It is a lead, not a finding.",
    "rapid_pass_through": "A pattern in the transfers. It is a lead, not a finding.",
    "circular_flow": "A pattern in the transfers. It is a lead, not a finding.",
    "coordinated_wallets": "Several of your wallets acted alike. It is a lead, not a finding.",
    "correlated_alerts": "Several different alerts on one wallet came close together.",
    "exchange_deposit": "Funds reached a service that can hold records about its customer.",
    "bridge_deposit": "Funds are leaving this network through a bridge.",
    "new_counterparty": "For information: the first transfer with this address.",
    "activity": "For information: you asked for every transfer.",
    "stablecoin_frozen": "The issuer froze this address. Its stablecoins cannot move now.",
    "stablecoin_unfrozen": "For information: the issuer lifted the freeze.",
    "stablecoin_anomaly": "A stablecoin of this wallet moved away from its peg or its supply changed fast.",
    "stablecoin_anomaly_serious": "A stablecoin of this wallet is far from its peg or cannot be redeemed as usual.",
    "new_risky_approval": "A new permission lets another address take tokens from this wallet.",
    "delegation_changed": "The code that acts for this wallet has changed.",
    "delegation_risky": "The code that acts for this wallet is known from thefts, or can move everything.",
    "governance_proposal": "A vote is open that can change a protocol you watch.",
    "governance_proposal_flagged": "An open vote would do something that is hard to undo.",
    "bridge_large_transfer": "A very large amount went through a bridge you watch.",
    "bridge_holdings_fell": "What the bridge holds fell fast. It can be a theft or a planned move.",
    "entity_large_transfer": "A very large amount moved at an entity you watch.",
    "entity_holdings_fell": "What the entity holds fell fast. It can be a run, a theft or a planned move.",
    "entity_addresses_changed": "For information: the list of addresses of the entity changed.",
    "counterparty_flagged_illicit": "An address that this wallet dealt with was flagged later.",
    "watched_address_flagged": "The watched address itself was flagged.",
    "domain_changed": "Public records of the domain changed. Check what it means before acting.",
    "domain_disappeared": "The site is gone, so evidence on it can be lost.",
    "monitoring_ended": "For information: the last day of this temporary watch has passed.",
}
DEFAULT_WHY = "The severity that the table gives to this alert type."

# A status may only change along these lines. "Resolved" opens again first, so nobody works on an alert that reads as closed.
CHANGES = {"open": ("acknowledged", "resolved"), "acknowledged": ("open", "resolved"), "resolved": ("open",)}
NEEDS_OUTCOME = ("medium", "high", "critical")
TRANSFER: ContextVar[dict | None] = ContextVar("amlpro_alert_transfer", default=None)   # the transfer that is being looked at


def ensure_schema(db) -> None:
    have = {r[1] for r in db.execute("PRAGMA table_info(monitor_alerts)")}
    for name in ("rule_version", "severity_table", "record_json", "acknowledged_at"):
        if name not in have:
            db.execute(f"ALTER TABLE monitor_alerts ADD COLUMN {name} TEXT")
    db.execute("CREATE TABLE IF NOT EXISTS monitor_rule_versions (version TEXT PRIMARY KEY, rules_json TEXT NOT NULL, first_used_at TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS alert_outcome_log (id INTEGER PRIMARY KEY AUTOINCREMENT, alert_id TEXT NOT NULL, tenant_id TEXT NOT NULL, outcome TEXT NOT NULL,
                  reason TEXT NOT NULL, set_by TEXT NOT NULL, set_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_alert_outcome_log ON alert_outcome_log(alert_id, id)")


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def rule_set(db, watch) -> dict:
    """Everything that decides about a transfer of this wallet now: its switches, the limits that apply, its own rules and the severities."""
    from app.intel import custom_rules, customer_limits, monitoring
    rules = monitoring._rules(db, watch["id"])
    lines = customer_limits.effective(db, watch, rules)
    kept = {k: rules[k] for k in ("direction", "assets", "large_threshold", "alert_activity", "alert_new_counterparty", "alert_high_risk", "alert_sanctions", "alert_pending",
                                  "alert_flagged_inflow", "alert_flagged_hop", "alert_destinations") if k in rules}
    return {"rules": kept, "applied": lines, "own_rules": custom_rules.load(db, watch["id"]), "severity_table": SEVERITY_TABLE, "severities": dict(sorted(monitoring.ALERT_TYPES.items()))}


def stamp(db, watch, now: str) -> dict:
    """The fields that a new alert gets. Rules that cannot be read leave the version empty; they never stop the alert."""
    version = None
    try:
        text = canonical(rule_set(db, watch))
        version = digest(text)[:16]
        db.execute("INSERT OR IGNORE INTO monitor_rule_versions (version, rules_json, first_used_at) VALUES (?,?,?)", (version, text, now))
    except Exception as exc:  # noqa: BLE001
        log.warning("the rules of an alert could not be saved: %s", type(exc).__name__)
    seen = TRANSFER.get()
    return {"rule_version": version, "severity_table": SEVERITY_TABLE, "record_json": canonical(seen) if seen else None}


def why(alert_type: str) -> str:
    return WHY.get(alert_type, DEFAULT_WHY)


def check_change(old: str, new: str) -> None:
    from fastapi import HTTPException
    if new != old and new not in CHANGES[old]:
        raise HTTPException(status_code=409, detail=f"An alert that is {old} cannot become {new}. Possible: {', '.join(CHANGES[old])}.")


def save_outcome(db, alert, outcome: str, reason: str, user: dict, now: str) -> None:
    """The newest outcome stands beside the alert; every outcome stays in the log."""
    from app.intel import alert_outcomes
    alert_outcomes.ensure_schema(db)
    db.execute("""INSERT INTO alert_outcomes (alert_id,tenant_id,alert_type,outcome,reason,set_by,set_at) VALUES (?,?,?,?,?,?,?) ON CONFLICT(alert_id) DO UPDATE SET
                  outcome=excluded.outcome, reason=excluded.reason, set_by=excluded.set_by, set_at=excluded.set_at""",
               (alert["id"], alert["tenant_id"], alert["alert_type"], outcome, reason, user["email"], now))
    db.execute("INSERT INTO alert_outcome_log (alert_id,tenant_id,outcome,reason,set_by,set_at) VALUES (?,?,?,?,?,?)", (alert["id"], alert["tenant_id"], outcome, reason, user["email"], now))


def has_outcome(db, alert_id: str) -> bool:
    from app.intel import alert_outcomes
    alert_outcomes.ensure_schema(db)
    return db.execute("SELECT 1 FROM alert_outcomes WHERE alert_id=? AND trim(reason)<>''", (alert_id,)).fetchone() is not None


# ------------------------------------------------------------------ the decision again, from the saved record alone
def repeat(alert: dict, rules: dict | None, record: dict | None) -> dict:
    """Decide once more with the saved rules and the saved transfer. same is None when the alert type needs records that are not in the alert."""
    from app.intel import custom_rules, customer_limits
    kind = alert["alert_type"]
    if not rules:
        return {"same": None, "reason": "This alert is older than rule versions, so its rules were not saved."}
    severity = (rules.get("severities") or {}).get(kind)
    if kind != "custom_rule" and severity != alert["severity"]:
        return {"same": False, "reason": f"The saved table gives this type the severity {severity}, and the alert has {alert['severity']}."}
    if not record:
        return {"same": None, "reason": "No single transfer raised this alert, so only its severity was compared."}
    t, switches = record["transfer"], rules["rules"]
    if switches["direction"] != "both" and t.get("direction") != switches["direction"]:
        return {"same": False, "reason": "The rules leave out transfers in this direction."}
    wanted = {a.strip().lower() for a in (switches.get("assets") or "").split(",") if a.strip()}
    if wanted and not wanted & {str(t.get("asset") or "").lower(), str(t.get("contract") or "").lower()}:
        return {"same": False, "reason": "The rules leave out this asset."}
    applied = {x["field"]: x["value"] for x in rules["applied"] if x["field"] in customer_limits.ALERTS}
    if kind == "large_transaction":
        line = customer_limits.amount_line(rules["applied"], t)
        same = bool(line) and t.get("amount") is not None and Decimal(str(t["amount"])) >= Decimal(str(line["value"]))
        return {"same": same, "reason": f"{t.get('amount')} {t.get('asset')} against a limit of {line['value'] if line else 'none'}."}
    if kind == "custom_rule":
        named = {m["name"] for m in record.get("matched_rules") or []}
        if any(c["field"] == "window" for r in rules["own_rules"] if r["name"] in named for g in r["groups"] for c in g):
            return {"same": None, "reason": "A rule with a window also needs the earlier transfers of the wallet, which are not in the alert."}
        found = custom_rules.matches(rules["own_rules"], t, record["labels"], record["new_counterparty"])
        high = "high" if any(m["severity"] == "high" for m in found) else "medium"
        return {"same": bool(found) and high == alert["severity"], "reason": f"Matching rules: {', '.join(m['name'] for m in found) or 'none'}."}
    if kind == "new_counterparty":
        return {"same": bool(record["new_counterparty"] and applied.get("alert_new_counterparty")), "reason": "Whether the address was new to the wallet is part of the saved record."}
    if kind == "activity":
        return {"same": bool(applied.get("alert_activity")), "reason": "The rules ask for every transfer." if applied.get("alert_activity") else "The rules do not ask for every transfer."}
    if kind == "high_risk_counterparty":
        from app.intel.risk import HIGH_RISK_CATEGORIES
        found = sorted({x["category"] for x in record["labels"] if HIGH_RISK_CATEGORIES.get(x.get("category"), 0) >= 60})
        return {"same": bool(found and switches.get("alert_high_risk")), "reason": f"High-risk categories in the saved labels: {', '.join(found) or 'none'}."}
    return {"same": None, "reason": "This type also needs lists or earlier transfers that are not in the alert. Its evidence is in the details."}


def export(db, alert: dict) -> dict:
    """One alert as a record that can be checked elsewhere: the alert, its rules, the transfer, and a hash over all of it."""
    row = db.execute("SELECT rules_json, first_used_at FROM monitor_rule_versions WHERE version=?", (alert.get("rule_version"),)).fetchone()
    rules, record = json.loads(row["rules_json"]) if row else None, json.loads(alert["record_json"]) if alert.get("record_json") else None
    body = {"format": "amlpro-alert-1", "alert": {k: alert[k] for k in ("id", "network", "address", "alert_type", "severity", "title", "tx_hash", "created_at")},
            "details": json.loads(alert["details_json"]), "rule_version": alert.get("rule_version"), "rules": rules, "severity_table": alert.get("severity_table"), "why_this_severity": why(alert["alert_type"]),
            "transfer": record}
    return {**body, "sha256": digest(canonical(body)), "decision_repeated": repeat(alert, rules, record),
            "note": "sha256 is over this record without the fields sha256, decision_repeated and note, as JSON with sorted keys and no spaces."}
