"""Open alerts that report the same outside address or the same transaction, across wallets and rules (roadmap S6.17.02).

The view removes, merges and closes nothing. repeat_of() lets monitoring hold back the repeated email or chat message of a
campaign; the alert itself is always stored. Addresses labelled as services (exchanges, bridges and so
on) do not form a group, because unrelated wallets use them.
"""
import json
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.base import one_form
from app.db import connect
from app.intel import monitoring
from app.intel.labels import labels_for
from app.intel.risk import SERVICE_CATEGORIES

router = APIRouter(prefix="/monitoring/alert-campaigns", tags=["Monitoring"])
DAYS, MAX_ALERTS, MAX_GROUPS, MAX_IDS = 7, 2000, 50, 50  # MAX_IDS: what one bulk update takes
RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
NOTE = ("Grouped because the alerts name the same address or transaction. That does not show who controls it. Review the first alert, then "
        "acknowledge the repeats together; every alert stays on record.")


def _group(kind: str, value: str, network: str, alerts: list) -> dict:
    alerts = sorted(alerts, key=lambda a: (-RANK.get(a["severity"], 0), a["created_at"], a["id"]))
    times = [a["created_at"] for a in alerts]
    return {"kind": kind, "network": network, "value": value, "alert_count": len(alerts), "wallets": sorted({a["address"] for a in alerts})[:20],
            "wallet_count": len({a["address"] for a in alerts}), "alert_types": sorted({a["alert_type"] for a in alerts}),
            "highest_severity": alerts[0]["severity"], "first_at": min(times), "last_at": max(times), "first_to_review": alerts[0]["id"],
            "alerts": [{"id": a["id"], "updated_at": a["updated_at"]} for a in alerts if a["status"] == "open"][:MAX_IDS],
            "open_count": sum(a["status"] == "open" for a in alerts)}


def campaigns(db, user: dict, now: datetime | None = None) -> dict:
    monitoring.ensure_schema(db)
    where, params = monitoring._alert_scope(user)
    since = ((now or datetime.now(timezone.utc)) - timedelta(days=DAYS)).isoformat()
    rows = [dict(r) for r in db.execute(f"SELECT * FROM monitor_alerts WHERE {where} AND status<>'resolved' AND created_at>=? "
                                        "ORDER BY created_at DESC, id DESC LIMIT ?", (*params, since, MAX_ALERTS + 1))]
    truncated, rows = len(rows) > MAX_ALERTS, rows[:MAX_ALERTS]
    by_address, by_tx = {}, {}
    for r in rows:
        try:
            other = json.loads(r["details_json"]).get("counterparty")
        except (ValueError, AttributeError):
            other = None
        if isinstance(other, str) and other:
            by_address.setdefault((r["network"], one_form(other)), []).append(r)
        if _tx_key(r["tx_hash"]):
            by_tx.setdefault((r["network"], r["tx_hash"]), []).append(r)
    groups, used, services = [], set(), 0
    for (network, address), alerts in sorted(by_address.items(), key=lambda g: (-len(g[1]), g[0])):
        if len({a["address"] for a in alerts}) < 2:
            continue
        if any(l.get("category") in SERVICE_CATEGORIES for l in labels_for(db, network, [address], user.get("tenant_id", "default")).get(address, [])):
            services += 1
            continue
        groups.append(_group("address", address, network, alerts))
        used.update(a["id"] for a in alerts)
    for (network, tx), alerts in by_tx.items():
        if len(alerts) > 1 and not all(a["id"] in used for a in alerts):
            groups.append(_group("transaction", tx, network, alerts))
    groups.sort(key=lambda g: (-RANK.get(g["highest_severity"], 0), -g["alert_count"], g["value"]))
    return {"items": groups[:MAX_GROUPS], "group_count": len(groups), "alerts_read": len(rows), "days": DAYS, "partial": truncated,
            "services_left_out": services, "note": NOTE}


def _tx_key(tx_hash: str | None) -> bool:
    return bool(re.fullmatch(r"(0x)?[0-9a-fA-F]{64}|[1-9A-HJ-NP-Za-km-z]{80,90}", tx_hash or ""))  # not a marker such as "gap:…"


def repeat_of(db, alert: dict) -> dict | None:
    """The earlier open alert that already told the same owner about this campaign, or None.

    Same rule as the grouped view: the same outside address seen from another watched wallet (services left out), or the same
    transaction. Only an earlier alert of at least the same severity counts, so a more serious alert is still sent. The new
    alert is stored either way; only the repeated email or chat message is held back.
    """
    try:
        other = json.loads(alert.get("details_json") or "{}").get("counterparty")
    except (ValueError, AttributeError):
        other = None
    other = one_form(other) if isinstance(other, str) and other else None
    tx = alert.get("tx_hash") if _tx_key(alert.get("tx_hash")) else None
    if not other and not tx:
        return None
    since = (datetime.fromisoformat(alert["created_at"]) - timedelta(days=DAYS)).isoformat()
    rows = db.execute("""SELECT id, address, severity, tx_hash, details_json, created_at FROM monitor_alerts
                         WHERE tenant_id=? AND owner_user_id=? AND network=? AND id<>? AND status<>'resolved'
                         AND created_at>=? AND created_at<=? ORDER BY created_at, id LIMIT ?""",
                      (alert["tenant_id"], alert["owner_user_id"], alert["network"], alert["id"], since, alert["created_at"],
                       MAX_ALERTS)).fetchall()
    level, service = RANK.get(alert["severity"], 0), None
    for r in rows:
        if RANK.get(r["severity"], 0) < level:
            continue
        try:
            earlier = json.loads(r["details_json"] or "{}")
        except ValueError:
            earlier = {}
        earlier = earlier if isinstance(earlier, dict) else {}
        root = earlier.get("notification_grouped_with")
        sent_id = root["id"] if isinstance(root, dict) and isinstance(root.get("id"), str) else r["id"]  # the alert that was sent
        if tx and r["tx_hash"] == tx:
            return {"id": sent_id, "kind": "transaction", "value": tx}
        counterparty = earlier.get("counterparty")
        if not other or not isinstance(counterparty, str) or not counterparty or one_form(counterparty) != other:
            continue
        if one_form(r["address"]) == one_form(alert["address"]) and not isinstance(root, dict):
            continue  # one wallet seeing an address twice is not a campaign
        if service is None:
            service = any(l.get("category") in SERVICE_CATEGORIES for l in
                          labels_for(db, alert["network"], [other], alert["tenant_id"] or "default").get(other, []))
        if not service:
            return {"id": sent_id, "kind": "address", "value": other}
    return None


@router.get("")
def list_campaigns(user=Depends(get_current_user)):
    with connect() as db:
        return campaigns(db, user)
