"""Group related alerts into one case instead of opening a case per alert (roadmap S8.11.02).

For one alert AMLPro looks up, from its own records, the open cases the investigator can edit that already involve the same wallet or
transaction, and the other unresolved alerts on the same wallet or transaction that have no case yet. Each match states its reason.
Nothing is grouped on its own: the investigator picks the case and the alerts, then the alerts are recorded in the case together.
Sharing a wallet or transaction is a reason to look at alerts together, not proof that they are one event.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.base import now_iso
from app.db import connect
from app.intel.labels import norm

router = APIRouter(prefix="/monitoring/alerts", tags=["Monitoring and alerts"])
MAX_ALERTS, MAX_CASES = 50, 10


class GroupIn(BaseModel):
    model_config = {"extra": "forbid"}
    case_id: str = Field(min_length=3, max_length=80)
    alert_ids: list[str] = Field(default_factory=list, max_length=MAX_ALERTS)


def _is_tx(tx: str | None) -> bool:
    """Alerts about gaps, pending transfers or the wallet itself store a marker here, not a transaction."""
    return bool(tx) and tx != "self" and ":" not in tx


def _related_alerts(db, alert, user: dict) -> list[dict]:
    from app.intel import monitoring
    where, params = monitoring._alert_scope(user)
    rows = db.execute(f"""SELECT id, title, severity, status, tx_hash, network, address, created_at FROM monitor_alerts
        WHERE {where} AND id<>? AND status<>'resolved' AND case_id IS NULL AND network=? AND (address=? OR (?<>'' AND tx_hash=?))
        ORDER BY created_at DESC, id DESC LIMIT ?""",
                      (*params, alert["id"], alert["network"], alert["address"], *([alert["tx_hash"] if _is_tx(alert["tx_hash"]) else ""] * 2), MAX_ALERTS))
    return [{**dict(r), "reason": "same transaction" if _is_tx(r["tx_hash"]) and r["tx_hash"] == alert["tx_hash"] else "same wallet"} for r in rows]


def _related_cases(db, alert, user: dict) -> list[dict]:
    from app.case_management import can_edit_case
    from app.case_report import ensure_schema as ensure_links
    ensure_links(db)
    network, wallet, tx = alert["network"], norm(alert["network"], alert["address"]), alert["tx_hash"]
    reasons: dict[str, list[str]] = {}

    def add(case_id, reason):
        if reason not in reasons.setdefault(case_id, []):
            reasons[case_id].append(reason)
    tenant = alert["tenant_id"]
    for r in db.execute("SELECT id, subject_address FROM cases WHERE tenant_id=? AND network=? AND status<>'closed' AND subject_address<>''", (tenant, network)):
        if norm(network, r["subject_address"]) == wallet:
            add(r["id"], "the case is about this wallet")
    for r in db.execute("""SELECT l.case_id, l.kind, l.reference FROM case_links l JOIN cases c ON c.id=l.case_id
                           WHERE c.tenant_id=? AND c.status<>'closed' AND l.network=? AND l.kind IN ('wallet','transaction')""", (tenant, network)):
        if r["kind"] == "wallet" and norm(network, r["reference"]) == wallet:
            add(r["case_id"], "this wallet is linked to the case")
        elif r["kind"] == "transaction" and _is_tx(tx) and r["reference"].lower() == tx.lower():
            add(r["case_id"], "this transaction is linked to the case")
    for r in db.execute("""SELECT DISTINCT a.case_id FROM monitor_alerts a JOIN cases c ON c.id=a.case_id
                           WHERE a.tenant_id=? AND c.status<>'closed' AND a.network=? AND a.address=?""", (tenant, network, alert["address"])):
        add(r["case_id"], "an earlier alert on this wallet is in the case")
    out = []
    for case_id, why in reasons.items():
        case = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if can_edit_case(case, user):       # a case the user cannot edit is not mentioned at all
            out.append({"id": case_id, "title": case["title"], "status": case["status"], "updated_at": case["updated_at"], "reasons": why})
    return sorted(sorted(out, key=lambda c: c["updated_at"], reverse=True), key=lambda c: -len(c["reasons"]))[:MAX_CASES]


@router.get("/{alert_id}/related")
def related(alert_id: str, user=Depends(get_current_user)):
    from app.intel import monitoring
    with connect() as db:
        monitoring.ensure_schema(db)
        alert = monitoring._get_alert(db, alert_id, user)
        return {"alert_id": alert_id, "case_id": alert["case_id"], "cases": _related_cases(db, alert, user), "alerts": _related_alerts(db, alert, user),
                "note": "Sharing a wallet or transaction is a reason to look at alerts together, not proof that they are one event."}


@router.post("/{alert_id}/group", status_code=201)
def group(alert_id: str, payload: GroupIn, user=Depends(get_current_user)):
    """Add this alert, and any related ones the investigator ticked, to an existing open case."""
    from app.case_management import ensure_case, record_event, utc_now
    from app.intel import monitoring
    with connect() as db:
        monitoring.ensure_schema(db)
        ensure_case(db, payload.case_id, user)
        db.execute("BEGIN IMMEDIATE")
        case = ensure_case(db, payload.case_id, user)
        if case["status"] == "closed":
            raise HTTPException(status_code=409, detail="This case is closed. Reopen it before adding alerts")
        rows = [monitoring._get_alert(db, a, user) for a in dict.fromkeys([alert_id, *payload.alert_ids])]
        if any(r["tenant_id"] != case["tenant_id"] for r in rows):
            raise HTTPException(status_code=404, detail="Alert not found")
        taken = [r["title"] for r in rows if r["case_id"]]
        if taken:
            raise HTTPException(status_code=409, detail="Already in a case: " + "; ".join(taken)[:300])
        allowed = {r["id"] for r in _related_alerts(db, rows[0], user)}
        if any(r["id"] not in allowed for r in rows[1:]):
            raise HTTPException(status_code=422, detail="Only alerts on the same wallet or transaction can be added together")
        ids, stamp = [r["id"] for r in rows], utc_now()
        for r in rows:
            body = (f"Monitoring alert ({r['severity']}): {r['title']}\nNetwork: {r['network']}\nAddress: {r['address']}\nTransaction: {r['tx_hash'] or '-'}\n"
                    f"Raised: {r['created_at']}\nAlert: {r['id']}\nDetails: {r['details_json']}")
            db.execute("INSERT INTO case_notes (id, case_id, author, body, created_at) VALUES (?,?,?,?,?)", (str(uuid.uuid4()), case["id"], user["email"], body[:10000], stamp))
        from app import case_alert_rules
        rule = case_alert_rules.for_cases(db, {case["id"]}).get(case["id"])
        for r in rows:   # S6.18.02: under a case deadline, an open alert waits for someone on the case to acknowledge it
            status = "acknowledged" if r["status"] == "open" and not case_alert_rules.covers(r["severity"], rule) else r["status"]
            db.execute("UPDATE monitor_alerts SET case_id=?, status=?, updated_at=? WHERE id=?", (case["id"], status, now_iso(), r["id"]))
        db.execute("UPDATE cases SET updated_at=? WHERE id=?", (stamp, case["id"]))
        record_event(db, case["id"], "alerts_added", user["email"], {"alert_ids": ids}, user=user)
        audit.record(db, "monitoring.alerts_grouped", actor=user, target_type="case", target_id=case["id"], details={"alert_ids": ids})
    return {"case_id": payload.case_id, "added": len(ids)}
