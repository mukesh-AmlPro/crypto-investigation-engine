"""Saved address screening results and the risk-ranked review queue (roadmap S7.21.13).

Every address screening an investigator runs is saved as an append-only record that only that investigator can list.
The queue shows one entry per address, in a fixed, explained order; it adds no score of its own:

1. the screening result (official sanctions match first, "No Direct Match Found" last). "Insufficient Data" ranks above
   "No Direct Match Found", because an unfinished check is not a clean result;
2. within one result, escalated entries first, then the finding that has waited longest.

Two safeguards keep a finding from disappearing without a person seeing it:
- a screening that did not read the address's transactions (outage, or the exposure check was switched off) cannot
  replace a more serious result from an earlier complete screening;
- an analyst review covers only what was known when it was recorded. New evidence puts the address back in the queue.
"""
import json
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.chains.registry import ALL_NETWORKS
from app.db import connect
from app.intel.labels import norm

router = APIRouter(tags=["Address screening"])

# Review order. Not a risk score: it only decides which entry is listed first.
PRIORITY = {"Official Sanctions Match": 1, "Verified Illicit Attribution": 2, "High-Risk Exposure": 3,
            "Suspicious / Under Review": 4, "Insufficient Data": 5, "No Direct Match Found": 6}
NO_FINDING = PRIORITY["No Direct Match Found"]
ORDER_NOTE = ("Ordered by screening result, then escalated entries, then the longest wait. Insufficient Data is listed "
              "above No Direct Match Found because an unfinished check is not a clean result.")
NOTE = ("The queue is a work list, not a risk score. Entries are leads to review, not proof, and no direct match does "
        "not mean low risk.")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS screening_results (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_id TEXT NOT NULL, network TEXT NOT NULL,
        address TEXT NOT NULL, address_key TEXT NOT NULL, status TEXT NOT NULL, complete INTEGER NOT NULL,
        findings_json TEXT NOT NULL, reasons_json TEXT NOT NULL, gaps_json TEXT NOT NULL,
        methodology_version TEXT NOT NULL, sanctions_snapshot_id TEXT, created_at TEXT NOT NULL, entered_address TEXT, check_json TEXT
    )""")
    present = {r[1] for r in db.execute("PRAGMA table_info(screening_results)")}
    for column in ("entered_address", "check_json"):     # NULL: saved before the typed spelling, or the score, was kept with the screening
        if column not in present:
            db.execute(f"ALTER TABLE screening_results ADD COLUMN {column} TEXT")
    db.execute("""CREATE INDEX IF NOT EXISTS idx_screening_results_owner
                  ON screening_results(tenant_id,user_id,network,address_key,created_at)""")
    for action in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS screening_results_no_{action.lower()}
                       BEFORE {action} ON screening_results
                       BEGIN SELECT RAISE(ABORT, 'screening results are append-only'); END""")
    # S8.9.02: which version of a risk rule matched, with the match itself, for the policy breach report.
    db.execute("""CREATE TABLE IF NOT EXISTS screening_rule_hits (
        screening_id TEXT NOT NULL, tenant_id TEXT NOT NULL, rule_id TEXT NOT NULL, rule_version INTEGER, hit_json TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_screening_rule_hits ON screening_rule_hits(screening_id)")


def findings(result: dict) -> list[str]:
    """Stable identifiers of the evidence behind a result, used to see whether later evidence is new."""
    from app.intel.screening import ILLICIT
    found = {f"result:{result['status']}"}
    sanctions = result.get("sanctions") or {}
    for kind in ("confirmed", "potential", "historical"):
        for match in sanctions.get(kind) or []:
            found.add(f"sanctions:{kind}:{match.get('source') or ''}:{match.get('address') or ''}:{match.get('entity_name') or ''}")
    for label in result.get("labels") or []:
        if label.get("category") in ILLICIT or label.get("review_status") == "pending":
            found.add(f"label:{label.get('category')}:{label.get('label')}:{label.get('classification')}:{label.get('source')}")
    for kind in ("direct_exposure", "indirect_exposure", "blacklist_interactions"):
        for item in result.get(kind) or []:
            found.add(f"{kind}:{item.get('address')}")
    for hit in result.get("rule_hits") or []:
        found.add(f"rule:{hit.get('rule')}:{hit.get('counterparty')}")
    if (result.get("organisation_list") or {}).get("list") == "blacklist":
        found.add("organisation_blacklist")
    return sorted(found)


def _rule_versions(db, tenant_id: str) -> dict[str, int]:
    from app.intel.risk_rules import ensure_history_schema
    ensure_history_schema(db)
    return dict(db.execute("SELECT rule_id, MAX(version) FROM risk_rule_versions WHERE tenant_id=? GROUP BY rule_id", (tenant_id,)).fetchall())


def compare_with_last(results: list[dict], user: dict) -> None:
    """Puts beside each answer what this investigator's last screening of the address said, and what is different now (S7.21.14)."""
    with connect() as db:
        ensure_schema(db)
        for r in results:
            check = r.get("check")
            if not check:
                continue
            row = db.execute("SELECT * FROM screening_results WHERE tenant_id=? AND user_id=? AND network=? AND address_key=? AND check_json IS NOT NULL ORDER BY created_at DESC,rowid DESC LIMIT 1",
                             (str(user.get("tenant_id") or "default"), str(user["id"]), r["network"], norm(r["network"], r["address"]))).fetchone()
            if row is None:
                check["previous"] = None
                continue
            old = json.loads(row["check_json"])
            changes = []
            if old["score"] != check["score"]:
                changes.append(f"Score {'none' if old['score'] is None else format(old['score'], 'g')} then, {'none' if check['score'] is None else format(check['score'], 'g')} now.")
            if row["status"] != r["status"]:
                changes.append(f"Result then: {row['status']}.")
            new = [f["title"] for f in check["findings"] if f["title"] not in {x["title"] for x in old["findings"]}]
            gone = [f["title"] for f in old["findings"] if f["title"] not in {x["title"] for x in check["findings"]}]
            changes += [f"New: {', '.join(new)}."] if new else []
            changes += [f"No longer found: {', '.join(gone)}."] if gone else []
            if changes and old["score_method"] != check["score_method"]:
                changes.append("The method of the score changed in between, so the numbers cannot be compared.")
            check["previous"] = {"screening_id": row["id"], "screened_at": row["created_at"], "score": old["score"], "band": old["band"], "changes": changes or ["Nothing changed in the result."]}


def record(results: list[dict], user: dict, methodology_version: str) -> int:
    """Save the results of one screening request for the investigator who ran it. The sample behind a score is kept apart and leaves the answer."""
    from app.intel import advanced
    tenant_id, user_id = str(user.get("tenant_id") or "default"), str(user["id"])
    with connect() as db:
        ensure_schema(db)
        versions = _rule_versions(db, tenant_id) if any(r.get("rule_hits") for r in results) else {}
        for r, sample in zip(results, advanced.detach(results)):
            screening_id = str(uuid.uuid4())
            db.executemany("INSERT INTO screening_rule_hits VALUES (?,?,?,?,?)", [
                (screening_id, tenant_id, str(h.get("rule_id") or ""), versions.get(h.get("rule_id")), json.dumps(h, default=str)) for h in r.get("rule_hits") or []])
            db.execute("INSERT INTO screening_results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                screening_id, tenant_id, user_id, r["network"], r["address"], norm(r["network"], r["address"]),
                r["status"], int(r["freshness"]["transactions_retrieved_at"] is not None),
                json.dumps(findings(r)), json.dumps(r["reasons"]), json.dumps(r["data_gaps"]), methodology_version,
                (r["sanctions"].get("dataset_version") or {}).get("id"), _now(), r.get("entered_address"), json.dumps(r["check"]) if r.get("check") else None))
            advanced.keep(db, screening_id, user, sample)
            r["screening_id"] = screening_id
    return len(results)


def effective(rows: list) -> dict | None:
    """The result that stands after ``rows`` (oldest first): the most serious one since the last complete screening."""
    best = None
    for row in reversed(rows):
        if best is None or PRIORITY.get(row["status"], 4) < PRIORITY.get(best["status"], 4):
            best = row
        if row["complete"]:
            break
    return best


def _covered(rows: list, current: dict, decided_at: str) -> bool:
    """True when the review at ``decided_at`` already had all of the evidence behind the current result."""
    known = effective([r for r in rows if r["created_at"] <= decided_at])
    if known is None or PRIORITY.get(current["status"], 4) < PRIORITY.get(known["status"], 4):
        return False
    def evidence(row):
        return {f for f in json.loads(row["findings_json"]) if not f.startswith("result:")}
    return evidence(current) <= evidence(known)


def _waiting_since(rows: list, current: dict) -> str:
    """When the current result first stood without interruption."""
    since = current["created_at"]
    for index in range(len(rows), 0, -1):
        standing = effective(rows[:index])
        if standing["status"] != current["status"]:
            break
        since = min(since, standing["created_at"])
    return since


def _decisions(db, user: dict) -> dict:
    """Latest address review per (network, address) that this user may see. Case-linked reviews need case access."""
    from app.case_management import can_edit_case
    from app.intel.screening import _ensure_disposition_schema
    _ensure_disposition_schema(db)
    tenant_id = str(user.get("tenant_id") or "default")
    access, latest = {}, {}
    for row in db.execute("""SELECT network,subject_id,decision,analyst_email,case_id,created_at FROM screening_dispositions
                             WHERE tenant_id=? AND subject_type='address' ORDER BY created_at DESC,id DESC""", (tenant_id,)).fetchall():
        key = (row["network"], norm(row["network"], row["subject_id"]))
        if key in latest:
            continue
        case_id = row["case_id"]
        if case_id:
            if case_id not in access:
                case = db.execute("SELECT * FROM cases WHERE id=? AND tenant_id=?", (case_id, tenant_id)).fetchone()
                access[case_id] = case is not None and can_edit_case(case, user)
            if not access[case_id]:
                continue
        latest[key] = {k: row[k] for k in ("decision", "analyst_email", "created_at")}
    return latest


def _entry(rows: list, decision: dict | None) -> dict:
    current, newest = effective(rows), rows[-1]
    rank = PRIORITY.get(current["status"], 4)
    covered = bool(decision) and _covered(rows, current, decision["created_at"])
    if rank == NO_FINDING:
        state = "no_finding"
    elif covered:
        state = "escalated" if decision["decision"] == "escalate" else "reviewed"
    else:
        state = "needs_review"
    worst = min(rows, key=lambda r: PRIORITY.get(r["status"], 4))
    earlier = ({"status": worst["status"], "screened_at": worst["created_at"]}
               if PRIORITY.get(worst["status"], 4) < rank else None)
    return {"network": current["network"], "address": current["address"], "status": current["status"], "order": rank,
            "result_id": current["id"], "state": state, "reasons": json.loads(current["reasons_json"]), "data_gaps": json.loads(newest["gaps_json"]),
            "waiting_since": _waiting_since(rows, current), "result_from": current["created_at"],
            "last_screened_at": newest["created_at"], "last_screening_complete": bool(newest["complete"]),
            "kept_from_earlier_screening": current["id"] != newest["id"], "earlier_more_serious_result": earlier,
            "screenings": len(rows), "last_review": decision,
            "new_evidence_since_review": bool(decision) and not covered and rank != NO_FINDING}


@router.get("/queue")
def screening_queue(state: Literal["open", "reviewed", "all"] = "open",
                    limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0, le=100_000),
                    user=Depends(get_current_user)):
    """Addresses this investigator has screened, most urgent first. Reads saved records only; no provider is called."""
    groups: dict = {}
    with connect() as db:
        ensure_schema(db)
        for row in db.execute("SELECT * FROM screening_results WHERE tenant_id=? AND user_id=? ORDER BY created_at,rowid",
                              (str(user.get("tenant_id") or "default"), str(user["id"]))).fetchall():
            groups.setdefault((row["network"], row["address_key"]), []).append(row)
        decisions = _decisions(db, user) if groups else {}
    entries = [_entry(rows, decisions.get(key)) for key, rows in groups.items()]
    counts = {name: sum(e["state"] == name for e in entries)
              for name in ("needs_review", "escalated", "reviewed", "no_finding")}
    wanted = {"open": ("needs_review", "escalated"), "reviewed": ("reviewed",)}.get(state)
    chosen = sorted((e for e in entries if wanted is None or e["state"] in wanted),
                    key=lambda e: (e["order"], e["state"] != "escalated", e["waiting_since"], e["network"], e["address"]))
    return {"items": chosen[offset:offset + limit], "total": len(chosen), "offset": offset, "limit": limit, "state": state,
            "counts": counts, "ordering": ORDER_NOTE, "note": NOTE}


@router.get("/results")
def screening_results(network: str = Query(min_length=2, max_length=40), address: str = Query(min_length=1, max_length=256),
                      limit: int = Query(default=20, ge=1, le=100), user=Depends(get_current_user)):
    """This investigator's saved screenings of one address, newest first."""
    if network not in ALL_NETWORKS:
        raise HTTPException(status_code=404, detail="Unsupported network")
    with connect() as db:
        ensure_schema(db)
        rows = db.execute("""SELECT * FROM screening_results WHERE tenant_id=? AND user_id=? AND network=? AND address_key=?
                             ORDER BY created_at DESC,rowid DESC LIMIT ?""",
                          (str(user.get("tenant_id") or "default"), str(user["id"]), network, norm(network, address),
                           limit + 1)).fetchall()
    return {"items": [{"id": r["id"], "network": r["network"], "address": r["address"], "status": r["status"],
                       "complete": bool(r["complete"]), "reasons": json.loads(r["reasons_json"]),
                       "data_gaps": json.loads(r["gaps_json"]), "methodology_version": r["methodology_version"],
                       "sanctions_snapshot_id": r["sanctions_snapshot_id"], "screened_at": r["created_at"],
                       "score": (saved := json.loads(r["check_json"] or "{}")).get("score"), "band": saved.get("band")}
                      for r in rows[:limit]], "truncated": len(rows) > limit, "note": NOTE}
