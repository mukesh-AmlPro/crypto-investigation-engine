"""Customer-level consolidated risk (roadmap S7.21.11).

One read-only view of everything the investigator has saved about a customer's addresses:

- each address's standing result from the investigator's saved address screenings (the screening queue's rule: a later
  incomplete screening never hides a more serious earlier result), falling back to the customer's last "Screen all";
- the latest deposit and withdrawal screenings on those addresses, and whether a review was asked for;
- the KYT decisions recorded on those screenings (holds, escalations, rejections, approvals still awaited).

The consolidated result is the most serious of those results, in the screening queue's order. It is never a score and
never reads "No Direct Match Found" unless every address has a complete screening from the last ``STALE_DAYS`` days:
an unscreened, incomplete or out-of-date address makes it "Insufficient Data", because an unfinished check is not a
clean result. No provider is called; nothing is written.
"""
import json
from datetime import datetime, timedelta, timezone

from app.db import connect
from app.intel import customer_policy, kyt_decisions, screening_queue, transfer_screenings
from app.intel.screening_queue import NO_FINDING, PRIORITY

STALE_DAYS = 30
INSUFFICIENT = "Insufficient Data"
CLEAN = "No Direct Match Found"
NOTE = ("The consolidated result is the most serious saved result across this customer's addresses and transfers. It is "
        "a lead to review, not proof and not a score, and no direct match does not mean low risk. Only your own saved "
        "screenings and decisions are included.")


def rule(days: int = STALE_DAYS) -> str:
    return (f"Most serious result first, in the screening queue's order. It reads '{CLEAN}' only when every address has "
            f"a complete screening from the last {days} days; otherwise it reads '{INSUFFICIENT}'.")


RULE = rule()
OPEN_DECISIONS = ("hold", "escalate")


def _parse(value) -> datetime | None:
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _rank(status) -> int:
    return PRIORITY.get(status, PRIORITY["Suspicious / Under Review"])  # unknown statuses never read as clean


def _address_entry(addr, rows: list, cutoff: datetime) -> dict:
    """Standing result of one customer address. ``rows`` are this user's saved screenings of it, oldest first."""
    entry = {"id": addr["id"], "network": addr["network"], "address": addr["address"], "label": addr["label"],
             "screenings": len(rows), "result_id": None, "gaps": []}
    if rows:
        current, newest = screening_queue.effective(rows), rows[-1]
        entry.update({"status": current["status"], "source": "saved_screening", "result_id": current["id"],
                      "reasons": json.loads(current["reasons_json"]), "screened_at": newest["created_at"],
                      "complete": bool(newest["complete"])})
    elif addr["last_status"]:
        reasons = [addr["last_reasons"]] if addr["last_reasons"] else []
        entry.update({"status": addr["last_status"], "source": "customer_screen_all", "reasons": reasons,
                      "screened_at": addr["last_screened_at"], "complete": None})
    else:
        entry.update({"status": None, "source": None, "reasons": [], "screened_at": None, "complete": None})
        entry["gaps"].append("not_screened")
        return entry
    if entry["complete"] is False:
        entry["gaps"].append("transactions_not_read")
    stamp = _parse(entry["screened_at"])
    if stamp is None or stamp < cutoff:
        entry["gaps"].append("out_of_date")
    return entry


def _transfer_entry(row) -> dict:
    return {"id": row["id"], "kind": row["direction"], "network": row["network"], "address": row["address"],
            "tx_hash": row["tx_hash"], "status": row["status"], "review_required": bool(row["review_required"]),
            "reasons": json.loads(row["reasons_json"]), "screened_at": row["created_at"]}


def consolidated(customer: dict, addresses: list, user: dict, now: datetime | None = None,
                 policy: dict | None = None) -> dict:
    """Consolidated risk view of one customer for ``user``. Reads saved records only.

    ``policy`` is the customer's risk policy (S7.21.10); without one the default applies. It can only shorten the
    re-screening window and add a hold or review recommendation; it never changes a result."""
    now = now or datetime.now(timezone.utc)
    policy = policy or dict(customer_policy.DEFAULT)
    stale_days = min(int(policy["rescreen_days"]), STALE_DAYS)
    cutoff = now - timedelta(days=stale_days)
    tenant_id, user_id = str(user.get("tenant_id") or "default"), str(user["id"])
    keys = {(a["network"], a["address_key"]) for a in addresses}
    saved: dict = {}
    transfers: dict = {}
    with connect() as db:
        screening_queue.ensure_schema(db)
        transfer_screenings.ensure_schema(db)
        kyt_decisions.ensure_schema(db)
        for net in sorted({k[0] for k in keys}):
            wanted = [k[1] for k in keys if k[0] == net]
            marks = ",".join("?" * len(wanted))
            for row in db.execute(f"""SELECT * FROM screening_results WHERE tenant_id=? AND user_id=? AND network=?
                                       AND address_key IN ({marks}) ORDER BY created_at,rowid""",
                                  (tenant_id, user_id, net, *wanted)).fetchall():
                saved.setdefault((net, row["address_key"]), []).append(row)
            for row in db.execute(f"""SELECT * FROM transfer_screenings WHERE tenant_id=? AND user_id=? AND network=?
                                       AND address_key IN ({marks}) ORDER BY created_at DESC,rowid DESC""",
                                  (tenant_id, user_id, net, *wanted)).fetchall():
                transfers.setdefault((net, row["address_key"], row["direction"]), row)  # newest per direction
        entries = [_address_entry(a, saved.get((a["network"], a["address_key"]), []), cutoff) for a in addresses]
        latest_transfers = [_transfer_entry(r) for r in transfers.values()]
        refs = [("address", e["result_id"]) for e in entries if e["result_id"]]
        refs += [(t["kind"], t["id"]) for t in latest_transfers]
        decisions = _decisions(db, tenant_id, user_id, refs)

    for t in latest_transfers:
        t["decision"] = decisions.get((t["kind"], t["id"]))
    for e in entries:
        e["decision"] = decisions.get(("address", e["result_id"])) if e["result_id"] else None

    coverage = {"addresses": len(entries), "screened": sum(e["status"] is not None for e in entries),
                "not_screened": sum("not_screened" in e["gaps"] for e in entries),
                "transactions_not_read": sum("transactions_not_read" in e["gaps"] for e in entries),
                "out_of_date": sum("out_of_date" in e["gaps"] for e in entries), "stale_after_days": stale_days}
    coverage["complete"] = bool(entries) and not any(e["gaps"] for e in entries)

    results = [(e["status"], "address", e) for e in entries if e["status"]]
    results += [(t["status"], t["kind"], t) for t in latest_transfers]
    if results:
        top = min(_rank(s) for s, _, _ in results)
        status = next(s for s, _, _ in results if _rank(s) == top)
    else:
        top, status = None, None
    if status is None or (top == NO_FINDING and not coverage["complete"]):
        status = INSUFFICIENT if entries else None
        top = PRIORITY[INSUFFICIENT]
    drivers, included = [], set()
    for s, kind, item in results:
        if top != NO_FINDING and _rank(s) == top:
            included.add((kind, item["id"]))
            drivers.append({"kind": kind, "network": item["network"], "address": item["address"], "status": s,
                            "reasons": item["reasons"][:5], "gaps": item.get("gaps", []),
                            "screened_at": item["screened_at"]})
    if status == INSUFFICIENT:  # the addresses whose missing or out-of-date checks keep the result from being clean
        drivers += [{"kind": "address", "network": e["network"], "address": e["address"], "status": e["status"],
                     "reasons": e["reasons"][:5], "gaps": e["gaps"], "screened_at": e["screened_at"]}
                    for e in entries if e["gaps"] and ("address", e["id"]) not in included
                    and (e["status"] is None or _rank(e["status"]) >= PRIORITY[INSUFFICIENT])]

    attention = []
    if coverage["not_screened"]:
        attention.append(f"{coverage['not_screened']} address(es) not screened.")
    if coverage["transactions_not_read"]:
        attention.append(f"{coverage['transactions_not_read']} address(es) last screened without reading transactions.")
    if coverage["out_of_date"]:
        attention.append(f"{coverage['out_of_date']} address(es) not screened in the last {stale_days} days.")
    undecided = [t for t in latest_transfers if t["review_required"] and t["decision"] is None]
    if undecided:
        attention.append(f"{len(undecided)} deposit or withdrawal screening(s) asked for a review and have no decision.")
    findings = [e for e in entries if e["status"] and _rank(e["status"]) < NO_FINDING
                and _rank(e["status"]) != PRIORITY[INSUFFICIENT] and e["decision"] is None]
    if findings:
        attention.append(f"{len(findings)} address finding(s) have no recorded decision.")
    every = list(decisions.values())
    awaiting = sum(d["state"] == "awaiting_approval" for d in every)
    if awaiting:
        attention.append(f"{awaiting} decision(s) awaiting a second person's approval.")
    expired = sum(d["state"] == "expired" for d in every)
    if expired:
        attention.append(f"{expired} accepted risk(s) ended and have to be decided again.")
    open_ = sum(d["decision"] in OPEN_DECISIONS for d in every)
    if open_:
        attention.append(f"{open_} item(s) on hold or escalated.")

    return {"customer": {k: customer[k] for k in ("id", "name", "reference")},
            "consolidated_result": status, "drivers": drivers, "coverage": coverage,
            "addresses": entries, "transfers": sorted(latest_transfers, key=lambda t: t["screened_at"], reverse=True),
            "decisions": {"total": len(every), "awaiting_approval": awaiting, "open": open_, "expired": expired,
                          "rejected": sum(d["decision"] == "reject" for d in every),
                          "accepted": sum(d["decision"] == "accept_risk" and d["state"] in ("approved", "recorded")
                                          for d in every)},
            "needs_attention": attention, "rule": rule(stale_days), "note": NOTE,
            "policy": policy, "policy_outcome": customer_policy.outcome(policy, status, bool(entries)),
            "policy_note": customer_policy.NOTE, "computed_at": now.isoformat()}


def _decisions(db, tenant_id: str, user_id: str, refs: list) -> dict:
    """Latest decision per (kind, screening id) recorded by this user on the given screenings."""
    if not refs:
        return {}
    ids = sorted({r[1] for r in refs})
    marks = ",".join("?" * len(ids))
    rows = db.execute(f"""SELECT * FROM kyt_decisions WHERE tenant_id=? AND user_id=? AND screening_id IN ({marks})
                          ORDER BY created_at,rowid""", (tenant_id, user_id, *ids)).fetchall()
    approvals = kyt_decisions._approvals(db, [r["id"] for r in rows])
    wanted, latest = set(refs), {}
    for r in rows:
        if (r["kind"], r["screening_id"]) in wanted:
            a = approvals.get(r["id"])
            latest[(r["kind"], r["screening_id"])] = {
                "id": r["id"], "decision": r["decision"], "decision_label": kyt_decisions.DECISION_LABELS[r["decision"]],
                "state": kyt_decisions.state(r, a), "valid_until": r["valid_until"], "recorded_at": r["created_at"], "analyst": r["analyst_email"]}
    return latest
