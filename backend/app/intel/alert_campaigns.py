"""Open alerts that report the same outside address or the same transaction, across wallets and rules (roadmap S6.17.02).

A view only: no alert is removed, merged or closed here, and nothing is sent. Addresses labelled as services (exchanges, bridges and so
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
        if re.fullmatch(r"(0x)?[0-9a-fA-F]{64}|[1-9A-HJ-NP-Za-km-z]{80,90}", r["tx_hash"] or ""):  # not a marker such as "gap:…"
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


@router.get("")
def list_campaigns(user=Depends(get_current_user)):
    with connect() as db:
        return campaigns(db, user)
