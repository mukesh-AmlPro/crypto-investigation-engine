"""Risk policy breach report (roadmap S8.9.02).

For a chosen period this lists where the organisation's own stored rules were broken, from saved records only:

- screening rules: an address screening matched a configured risk rule, or met the organisation's blacklist;
- review policy: a deposit, withdrawal or address screening, or a wallet risk score, met the saved policy version in force at that time;
- customer policy: a screening of a customer's address met the policy version in force, or re-screening became overdue;
- wallet rules: a watched wallet passed a large-transfer limit (its own or its customer's) or matched a rule written for it.

Each line names the rule and version, when, the saved evidence, what was decided and by whom, and whether it is still open. Nothing is
screened again and no provider is called. What could not be tested is named, and "no breach found" always says what was looked at.

Access follows the records: a person sees breaches from their own screenings and from alerts they can open (a Super Admin: every alert of the
organisation). Customers and stored policies are shared within one organisation. Files need a plan that allows downloads, carry a SHA-256
and are audited; without an audit record nothing is downloaded.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.entitlements import download_user
from app.intel.labels import norm
from app.intel.screening_queue import PRIORITY
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/breach-report", tags=["Address screening"])
REPORT_VERSION = "breach-report-2"
TITLE = "AMLPro risk policy breach report"
MAX_DAYS, MAX_RECORDS, MAX_SHOWN, MAX_PDF = 366, 5000, 200, 500
KINDS = {"screening_rule": "Screening rule", "blacklist": "Organisation blacklist", "review_policy": "Review policy",
         "customer_policy": "Customer policy", "customer_rescreen": "Customer re-screening", "wallet_limit": "Large-transfer limit",
         "wallet_rule": "Rule written for a wallet"}
LIMITS = [
    "A breach means a saved record met one of your organisation's own rules. It is a lead to review, not proof of wrongdoing.",
    "A Super Admin's report covers the screenings of everyone in the organisation. For others it covers only their own, with the alerts they can open.",
    "Decisions and open items are as recorded when the report was made, not at the end of the period.",
    "Address screenings are tested against the review policy with the address's own labels; counterparty categories are not saved with them.",
    "The date an address joined a customer is not recorded, so a customer policy is applied to all of the period's screenings of its current addresses.",
    "Not included: transaction screenings, flagged-funds alerts, records that were never saved, and policies of customers deleted since.",
]
FINDING = PRIORITY["Suspicious / Under Review"]
POLICY_REASON = "Categories your review policy always reviews"


def _in_force(versions: list[dict], at: str) -> dict | None:
    """The newest version saved at or before ``at``. versions are oldest first, each with 'at'."""
    return next((v for v in reversed(versions) if v["at"] <= at), None)


class _Records:
    """Reads each source once, newest first, and remembers when the read limit cut it short."""

    def __init__(self, db, user: dict, start: str, end: str):
        self.db, self.start, self.end, self.missing, self.looked_at = db, start, end, [], []
        self.tenant, self.user_id, self.user = str(user.get("tenant_id") or "default"), str(user["id"]), user
        self.everyone = int(user["role"] == SUPER_ADMIN)  # owner decision 2026-12-25

    def read(self, what: str, sql: str, params: tuple) -> list:
        rows = self.db.execute(sql + " ORDER BY created_at DESC LIMIT ?", (*params, MAX_RECORDS + 1)).fetchall()
        if len(rows) > MAX_RECORDS:
            self.missing.append(f"More than {MAX_RECORDS} {what} in this period: only the newest {MAX_RECORDS} were read. Choose a shorter period.")
        self.saw(what, len(rows[:MAX_RECORDS]))
        return rows[:MAX_RECORDS]

    def saw(self, what: str, count: int) -> None:
        self.looked_at.append({"what": what, "count": count})


class _Decisions:
    """What people decided on a record, and whether it is still open."""

    def __init__(self, db, user: dict):
        from app.case_management import can_edit_case
        from app.intel import alert_outcomes, kyt_decisions, screening
        self.db, self.tenant = db, str(user.get("tenant_id") or "default")
        kyt_decisions.ensure_schema(db)
        screening._ensure_disposition_schema(db)
        alert_outcomes.ensure_schema(db)
        rows = db.execute("SELECT * FROM kyt_decisions WHERE tenant_id=? AND (? OR user_id=?) ORDER BY created_at, rowid",
                          (self.tenant, int(user["role"] == SUPER_ADMIN), str(user["id"]))).fetchall()
        approvals = {r["decision_id"]: r for r in db.execute("SELECT * FROM kyt_decision_approvals WHERE tenant_id=?", (self.tenant,))}
        self.kyt = {(r["kind"], r["screening_id"]): self._kyt(r, kyt_decisions.state(r, approvals.get(r["id"])), approvals.get(r["id"])) for r in rows}
        access: dict[str, bool] = {}
        self.reviews: dict[tuple, dict] = {}
        for r in db.execute("SELECT * FROM screening_dispositions WHERE tenant_id=? AND subject_type IN ('address','alert') ORDER BY created_at, id", (self.tenant,)).fetchall():
            if r["case_id"] and r["case_id"] not in access:     # a review inside a case is shown only to people who can edit that case
                case = db.execute("SELECT * FROM cases WHERE id=? AND tenant_id=?", (r["case_id"], self.tenant)).fetchone()
                access[r["case_id"]] = case is not None and can_edit_case(case, user)
            if not r["case_id"] or access[r["case_id"]]:
                subject = norm(r["network"], r["subject_id"]) if r["subject_type"] == "address" else r["subject_id"]
                self.reviews[(r["subject_type"], r["network"], subject)] = {
                    "decision": {"confirm": "Finding confirmed", "reject": "Finding rejected", "escalate": "Escalated"}[r["decision"]], "by": r["analyst_email"],
                    "at": r["created_at"], "reason": r["rationale"], "open": "escalated" if r["decision"] == "escalate" else None}

    @staticmethod
    def _kyt(r, state: str, approval) -> dict:
        from app.intel.kyt_decisions import DECISION_LABELS
        waiting = {"awaiting_approval": f"waiting for approval by {r['approver_email']}", "approval_declined": f"approval declined by {r['approver_email']}",
                   "expired": f"the risk was accepted until {r['valid_until']}, which has passed"}.get(state)
        return {"decision": DECISION_LABELS[r["decision"]] + (f" (approved by {approval['approver_email']})" if state == "approved" else ""), "by": r["analyst_email"],
                "at": r["created_at"], "reason": r["rationale"], "open": waiting or {"hold": "on hold", "escalate": "escalated"}.get(r["decision"])}

    def on_screening(self, kind: str, row) -> dict | None:
        # A deposit is about its senders, so a review of the receiving address does not decide it.
        review = self.reviews.get(("address", row["network"], row["address_key"])) if kind != "deposit" else None
        found = [d for d in (self.kyt.get((kind, row["id"])), review if review and review["at"] >= row["created_at"] else None) if d]
        return max(found, key=lambda d: d["at"], default=None)

    def on_wallet(self, network: str, key: str, since: str) -> dict | None:
        review = self.reviews.get(("address", network, key))
        return review if review and review["at"] >= since else None

    def on_alert(self, a, changes: dict) -> dict | None:
        details = json.loads(a["details_json"] or "{}")
        outcome = self.db.execute("SELECT * FROM alert_outcomes WHERE alert_id=? AND tenant_id=?", (a["id"], self.tenant)).fetchone()
        done = None if a["status"] == "resolved" else f"alert {a['status']}"
        if outcome:
            return {"decision": {"confirmed": "Confirmed", "false_positive": "False positive", "undetermined": "Undetermined"}[outcome["outcome"]],
                    "by": outcome["set_by"], "at": outcome["set_at"], "reason": outcome["reason"], "open": done}
        review = self.reviews.get(("alert", a["network"], a["id"]))
        if review:
            return {**review, "open": review["open"] or done}
        if (mute := details.get("muted")) and a["status"] == "resolved":
            return {"decision": "Closed by a mute", "by": mute.get("created_by"), "at": a["created_at"], "reason": mute.get("reason") or "", "open": None}
        if a["status"] == "open":
            return None
        by, at = changes.get((a["id"], a["status"]), (None, None))
        return {"decision": f"Alert {a['status']}", "by": by or "a person who was not recorded", "at": at or a["updated_at"], "reason": "", "open": done}


def _breach(kind: str, rule: str, version, at: str, evidence: list[str], decision: dict | None, *, note: str = "", **subject) -> dict:
    return {"kind": kind, "kind_label": KINDS[kind], "rule": rule, "rule_version": version, "version_note": note, "happened_at": at,
            **{k: subject.get(k) for k in ("network", "address", "tx_hash", "customer", "record")}, "evidence": [str(e)[:600] for e in evidence if e][:12],
            "decision": {k: decision[k] for k in ("decision", "by", "at", "reason")} if decision else None,
            "open": decision is None or bool(decision["open"]), "open_reason": "no decision recorded" if decision is None else decision["open"]}


def _screening_rules(rec: _Records, screenings: list, decide: _Decisions) -> list[dict]:
    from app.intel import risk_rules
    db, out = rec.db, []
    risk_rules.ensure_history_schema(db)
    risk_rules.ensure_schema(db)
    history: dict[str, list[dict]] = {}
    for r in db.execute("SELECT * FROM risk_rule_versions WHERE tenant_id=? ORDER BY rule_id, version", (rec.tenant,)):
        history.setdefault(r["rule_id"], []).append({"at": r["created_at"], "version": r["version"], "change": r["change"], "name": json.loads(r["snapshot_json"])["name"]})
    names = {v["name"] for vs in history.values() for v in vs} | {r[0] for r in db.execute("SELECT name FROM risk_rules WHERE tenant_id=?", (rec.tenant,))}
    unknown = 0
    for s in screenings:
        subject = {"network": s["network"], "address": s["address"], "record": f"address screening {s['id']}"}
        reasons, found = json.loads(s["reasons_json"]), json.loads(s["findings_json"])
        hits = db.execute("SELECT * FROM screening_rule_hits WHERE screening_id=? AND tenant_id=?", (s["id"], rec.tenant)).fetchall()
        groups: dict[tuple, list[str]] = {}
        for h in hits:
            d = json.loads(h["hit_json"])
            groups.setdefault((d["rule"], h["rule_version"], "" if h["rule_version"] else "no version was stored for this rule"), []).append(
                f"{d['direction']} {d['counterparty']}: {d['amount']} {d['asset']} ({', '.join(d['categories'])}); transactions {', '.join(d['transactions']) or 'not recorded'}")
        for f in [] if hits else [f for f in found if f.startswith("rule:")]:     # screenings saved before the version was stored with them
            name = max((n for n in names if f.startswith(f"rule:{n}:")), key=len, default=None)
            live = [v for vs in history.values() if (v := _in_force(vs, s["created_at"])) and v["name"] == name and v["change"] != "deleted"]
            version = live[0]["version"] if len(live) == 1 else None
            unknown += version is None
            groups.setdefault((name or f[5:].rsplit(":", 1)[0], version, "worked out from the rule's history" if version else "not recorded"), []).append(
                "Counterparty " + (f[len(name) + 6:] if name else f.rsplit(":", 1)[-1]))
        for (name, version, note), evidence in groups.items():
            out.append(_breach("screening_rule", name, version, s["created_at"], evidence, decide.on_screening("address", s), note=note, **subject))
        listed = [f.split(":", 1)[1] for f in found if f.startswith("blacklist_interactions:")]
        if listed or "organisation_blacklist" in found:
            out.append(_breach("blacklist", "Organisation blacklist", None, s["created_at"], (["The address itself is on the blacklist."] if "organisation_blacklist" in found else [])
                               + [f"Transacted with blacklisted {a}" for a in listed] + reasons, decide.on_screening("address", s), note="the list has no versions", **subject))
    if unknown:
        rec.missing.append(f"{unknown} older rule match(es) do not say which version of the rule applied.")
    return out


def _review_policy(rec: _Records, screenings: list, transfers: list, decide: _Decisions) -> list[dict]:
    from app import policy_templates
    from app.intel import risk_history
    db, out = rec.db, []
    policy_templates.ensure_schema(db)
    risk_history.ensure_schema(db)
    versions = [{**json.loads(r["policy"]), "version": r["id"], "at": r["saved_at"]}
                for r in db.execute("SELECT * FROM workspace_policies WHERE tenant_id=? ORDER BY id", (rec.tenant,))]
    rec.saw("saved versions of the review policy", len(versions))
    name = "Workspace review policy"
    before = unfinished = 0
    for t in transfers:
        reasons = json.loads(t["reasons_json"])
        if not t["review_required"]:
            continue
        if PRIORITY.get(t["status"], FINDING) > FINDING and not any(r.startswith(POLICY_REASON) for r in reasons):
            unfinished += 1
        elif not t["policy_version"]:
            before += 1
        else:
            out.append(_breach("review_policy", name, t["policy_version"], t["created_at"], [f"Result: {t['status']}", *reasons], decide.on_screening(t["direction"], t),
                               network=t["network"], address=t["address"], tx_hash=t["tx_hash"], record=f"{t['direction']} screening {t['id']}"))
    if unfinished:
        rec.missing.append(f"{unfinished} deposit or withdrawal screening(s) were unfinished, so the policy could not be tested on them.")
    for s in screenings:
        policy = _in_force(versions, s["created_at"])
        found = json.loads(s["findings_json"])
        categories = {f.split(":", 2)[1] for f in found if f.startswith("label:")} | ({"sanctioned"} if any(f.startswith("sanctions:confirmed:") for f in found) else set())
        if policy is None:
            before += 1
        elif hit := sorted(categories & set(policy["always_review"])):
            out.append(_breach("review_policy", name, policy["version"], s["created_at"], ["Always reviewed: " + ", ".join(hit), *json.loads(s["reasons_json"])],
                               decide.on_screening("address", s), network=s["network"], address=s["address"], record=f"address screening {s['id']}"))
    # Risk scores do not say who asked for them, so only wallets this person already works with are listed (Super Admin: all).
    known = {(r[0], r[1]) for r in db.execute("SELECT network, address_key FROM screening_results WHERE tenant_id=? AND user_id=?", (rec.tenant, rec.user_id))}
    known |= {(r[0], norm(r[0], r[1])) for r in db.execute("SELECT network, address FROM watchlist WHERE tenant_id=? AND owner_user_id=?", (rec.tenant, rec.user_id))}
    known |= {(r[0], r[1]) for r in db.execute("SELECT a.network, a.address_key FROM customer_addresses a JOIN customers c ON c.id=a.customer_id WHERE c.tenant_id=?", (rec.tenant,))}
    everyone = rec.everyone
    rows = db.execute("""SELECT id, network, address, address_key, score, band, methodology_version, created_at FROM wallet_risk_assessments
                         WHERE tenant_id=? AND assessment_scope='wallet' AND created_at>=? AND created_at<? ORDER BY created_at DESC LIMIT ?""",
                      (rec.tenant, rec.start, rec.end, MAX_RECORDS + 1)).fetchall()
    if len(rows) > MAX_RECORDS:
        rec.missing.append(f"More than {MAX_RECORDS} wallet risk scores in this period: only the newest {MAX_RECORDS} were read. Choose a shorter period.")
    scores = [r for r in rows[:MAX_RECORDS] if everyone or (r["network"], r["address_key"]) in known]
    rec.saw("wallet risk scores" + ("" if everyone else " of wallets you screened or watch, or that belong to a customer"), len(scores))
    unscored = 0
    for r in scores:
        policy = _in_force(versions, r["created_at"])
        if r["score"] is None:
            unscored += 1
        elif policy is None:
            before += 1
        elif r["score"] >= policy["review_score"]:
            out.append(_breach("review_policy", name, policy["version"], r["created_at"],
                               [f"Risk score {r['score']:g} ({r['band']}) is at or above the policy's {policy['review_score']}", f"Method {r['methodology_version']}"],
                               decide.on_wallet(r["network"], r["address_key"], r["created_at"]), network=r["network"], address=r["address"], record=f"risk assessment {r['id']}"))
    if unscored:
        rec.missing.append(f"{unscored} wallet risk assessment(s) had too little data for a score, so the policy could not be tested on them.")
    if before:
        rec.missing.append(f"{before} record(s) were made while no review policy was saved. Built-in starting values are not your policy, so these are not counted.")
    return out


def _customer_policies(rec: _Records, screenings: list, decide: _Decisions, now: datetime) -> list[dict]:
    from app.features import is_enabled
    from app.intel import customer_policy
    db, out = rec.db, []
    if not is_enabled(db, rec.tenant, "customers"):
        rec.missing.append("The Customers module is switched off, so customer policies were not tested.")
        return out
    customer_policy.ensure_schema(db)
    versions: dict[str, list[dict]] = {}
    for r in db.execute("SELECT * FROM customer_risk_policies WHERE tenant_id=? ORDER BY customer_id, version", (rec.tenant,)):
        versions.setdefault(r["customer_id"], []).append({**dict(r), "at": r["updated_at"]})
    customers = [c for c in db.execute("SELECT * FROM customers WHERE tenant_id=? ORDER BY name, id", (rec.tenant,)).fetchall() if c["id"] in versions]
    rec.saw("customers with a saved policy", len(customers))
    end = min(rec.end, now.isoformat())
    by_address: dict[tuple, list] = {}
    for s in screenings:
        by_address.setdefault((s["network"], s["address_key"]), []).append(s)
    never, before = 0, 0
    for c in customers:
        name, label = f"Policy of customer {c['name']}", f"{c['name']} ({c['id']})"
        standing = _in_force(versions[c["id"]], end)
        for a in db.execute("SELECT * FROM customer_addresses WHERE customer_id=? ORDER BY network, address", (c["id"],)).fetchall():
            where = {"network": a["network"], "address": a["address"], "customer": label}
            for s in by_address.get((a["network"], a["address_key"]), []):
                policy = _in_force(versions[c["id"]], s["created_at"])
                if policy is None:
                    before += 1
                    continue
                asked = customer_policy.outcome(policy, s["status"], True)
                if PRIORITY.get(s["status"], FINDING) <= FINDING or asked["action"] == "hold":
                    out.append(_breach("customer_policy", name, policy["version"], s["created_at"], [f"Result: {s['status']}", f"The policy asks for: {asked['action']}. {asked['why']}",
                                       *json.loads(s["reasons_json"])], decide.on_screening("address", s), record=f"address screening {s['id']}", **where))
            if standing is None:
                continue
            times = [r[0] for r in db.execute("SELECT created_at FROM screening_results WHERE tenant_id=? AND (? OR user_id=?) AND network=? AND address_key=? ORDER BY created_at",
                                              (rec.tenant, rec.everyone, rec.user_id, a["network"], a["address_key"]))] + ([a["last_screened_at"]] if a["last_screened_at"] else [])
            earlier = [t for t in times if t < end]
            if not earlier:
                never += 1
                continue
            due = datetime.fromisoformat(max(earlier)) + timedelta(days=standing["rescreen_days"])
            since = max(due.isoformat(), standing["at"])
            if since < end:
                again = min((t for t in times if t >= end), default=None)
                out.append(_breach("customer_rescreen", name, standing["version"], since, [f"Last screening known to this report: {max(earlier)}",
                                   f"The policy asks for a new screening every {standing['rescreen_days']} day(s)"],
                                   {"decision": "Screened again", "by": "see the screening record", "at": again, "reason": "", "open": None} if again else None, record=f"customer address {a['id']}", **where))
    if never:
        rec.missing.append(f"{never} customer address(es) have no screening that this report can see, so their re-screening could not be tested.")
    if before:
        rec.missing.append(f"{before} screening(s) of customer addresses were made before the customer had a policy.")
    return out


def _wallet_rules(rec: _Records, decide: _Decisions) -> list[dict]:
    from app.intel import monitoring
    where, params = monitoring._alert_scope(rec.user)
    alerts = rec.read("large-transfer and own-rule alerts", f"""SELECT * FROM monitor_alerts WHERE {where} AND alert_type IN ('large_transaction','custom_rule')
                      AND created_at>=? AND created_at<?""", (*params, rec.start, rec.end))
    audit.ensure_audit_schema(rec.db)
    changes = {}
    if alerts:
        for r in rec.db.execute("""SELECT target_id, actor_email, created_at, details_json FROM audit_log WHERE tenant_id=? AND created_at>=? AND action='monitoring.alert_updated'
                                   ORDER BY seq""", (rec.tenant, rec.start)):
            changes[(r["target_id"], json.loads(r["details_json"]).get("status"))] = (r["actor_email"], r["created_at"])
    out = []
    for a in alerts:
        d = json.loads(a["details_json"] or "{}")
        moved = f"{'Received' if d.get('direction') == 'in' else 'Sent'} {d.get('amount', 'an unknown amount')} {d.get('asset') or ''}; other address {d.get('counterparty') or 'unknown'}"
        subject = {"network": a["network"], "address": a["address"], "tx_hash": a["tx_hash"], "record": f"alert {a['id']}"}
        if a["alert_type"] == "large_transaction":
            limit = d.get("limit") or {}
            theirs = limit.get("source") == "customer"
            out.append(_breach("wallet_limit", f"Monitoring limit of customer {limit['customer']}" if theirs else "The wallet's own large-transfer limit", limit.get("version") if theirs else None,
                               a["created_at"], [moved, f"Limit: {d.get('threshold', 'not recorded')}"], decide.on_alert(a, changes), note="" if theirs else "wallet limits have no versions",
                               customer=f"{limit['customer']} ({limit['customer_id']})" if theirs else None, **subject))
        else:
            for rule in d.get("rules") or [{"name": "not recorded"}]:
                out.append(_breach("wallet_rule", rule["name"], None, a["created_at"], [moved, "Matched: " + (" and ".join(rule.get("matched") or []) or "not recorded")],
                                   decide.on_alert(a, changes), note="wallet rules have no versions; the match is as saved with the alert", **subject))
    return out


def build(db, user: dict, first: date, last: date, now: datetime | None = None) -> dict:
    from app.intel import customers, kyt_report, monitoring, screening_queue, transfer_screenings
    now = now or datetime.now(timezone.utc)
    for module in (monitoring, screening_queue, transfer_screenings, customers):
        module.ensure_schema(db)
    rec = _Records(db, user, first.isoformat(), (last + timedelta(days=1)).isoformat())
    decide = _Decisions(db, user)
    own, ran = (rec.tenant, rec.everyone, rec.user_id, rec.start, rec.end), "by everyone in the organisation" if rec.everyone else "you ran"
    screenings = rec.read(f"address screenings {ran}", "SELECT * FROM screening_results WHERE tenant_id=? AND (? OR user_id=?) AND created_at>=? AND created_at<?", own)
    transfers = rec.read(f"deposit and withdrawal screenings {ran}", "SELECT * FROM transfer_screenings WHERE tenant_id=? AND (? OR user_id=?) AND created_at>=? AND created_at<?", own)
    if partial := sum(not s["complete"] for s in screenings):
        rec.missing.append(f"{partial} address screening(s) did not read the address's transactions, so rules about counterparties could not be tested on them.")
    items = [*_screening_rules(rec, screenings, decide), *_review_policy(rec, screenings, transfers, decide), *_customer_policies(rec, screenings, decide, now), *_wallet_rules(rec, decide)]
    if rec.everyone:  # say whose screening each one is
        email = {r[0]: r[1] for r in db.execute("SELECT id, email FROM users WHERE tenant_id=?", (rec.tenant,))}
        ran_by = {s["id"]: s["user_id"] for s in (*screenings, *transfers)}
        for b in items:
            if (who := ran_by.get(b["record"].rsplit(" ", 1)[-1])) is not None:
                b["evidence"] = [f"Screened by {email.get(who, 'a person whose account is gone')}", *b["evidence"]]
    items.sort(key=lambda b: b["happened_at"], reverse=True)
    items.sort(key=lambda b: not b["open"])
    looked = "; ".join(f"{x['count']} {x['what']}" for x in rec.looked_at)
    open_ = sum(b["open"] for b in items)
    if items:
        statement = f"{len(items)} breach(es) found, {open_} still open. Looked at: {looked}."
    elif any(x["count"] for x in rec.looked_at if x["what"] not in ("saved versions of the review policy", "customers with a saved policy")):
        statement = f"No breach found in what was looked at: {looked}. This is not clearance."
    else:
        statement = f"There was nothing to test in this period, so this report cannot say whether a rule was broken. Looked at: {looked}."
    if rec.missing:
        statement += f" {len(rec.missing)} gap(s) are listed below."
    report = {"title": TITLE, "report_version": REPORT_VERSION, "generated_at": now.isoformat(timespec="seconds"), "generated_by": str(user.get("email") or ""),
              "scope": "organisation" if rec.everyone else "own", "period": {"from": first.isoformat(), "to": last.isoformat(), "timezone": "UTC"}, "statement": statement, "total": len(items), "open": open_,
              "by_kind": dict(Counter(b["kind_label"] for b in items)), "looked_at": rec.looked_at, "missing": rec.missing, "breaches": items, "limitations": LIMITS,
              "verification": "content_sha256 is the SHA-256 of this report as canonical JSON (keys sorted, no spaces) with content_sha256 set to an empty string.", "content_sha256": ""}
    report["content_sha256"] = kyt_report.digest(report)
    return report


def _version(b: dict) -> str:
    return " ".join(x for x in (f"version {b['rule_version']}" if b["rule_version"] else "", f"({b['version_note']})" if b["version_note"] else "") if x)


def _decided(b: dict) -> str:
    d = b["decision"]
    return f"{d['decision']}, by {d['by']}, {d['at']}" + (f". {d['reason']}" if d["reason"] else "") if d else "No decision recorded"


def to_csv(report: dict) -> str:
    from app.intel.kyt_report import _cell
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["section", "field", "value"])
    for key in ("title", "report_version", "generated_at", "generated_by", "statement", "total", "open", "content_sha256", "verification"):
        w.writerow(["report", key, _cell(report[key])])
    for key, value in report["period"].items():
        w.writerow(["period", key, _cell(value)])
    for x in report["looked_at"]:
        w.writerow(["looked_at", _cell(x["what"]), x["count"]])
    for section in ("missing", "limitations"):
        for i, text in enumerate(report[section], 1):
            w.writerow([section, i, _cell(text)])
    for i, b in enumerate(report["breaches"], 1):
        for key, value in b.items():
            for sub, item in (value.items() if isinstance(value, dict) else ((None, value),)):
                w.writerow(["breach", f"{i}.{key}" + (f".{sub}" if sub else ""), _cell("" if item is None else item)])
    return out.getvalue()


def to_pdf(report: dict) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Spacer

    from app.intel.reports import _p, _table
    styles, buf = getSampleStyleSheet(), io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm, title=TITLE, author="AMLPro Crypto Investigator")
    widths = [38 * mm, doc.width - 38 * mm]
    period = report["period"]
    s = [_p(TITLE, styles["Title"]), _table([["Field", "Value"], ["Period (UTC)", f"{period['from']} to {period['to']}"], ["Generated", report["generated_at"]],
         ["Generated by", report["generated_by"]], ["Content SHA-256", report["content_sha256"]]], widths, styles), Spacer(1, 6), _p(report["statement"], styles["BodyText"]),
         _p("Looked at", styles["Heading2"]), _table([["Records", "Count"]] + [[x["what"], x["count"]] for x in report["looked_at"]], [doc.width - 30 * mm, 30 * mm], styles),
         _p("Missing or not tested", styles["Heading2"]), *[_p("- " + m, styles["BodyText"]) for m in report["missing"] or ["Nothing recorded as missing."]], _p("Breaches", styles["Heading2"])]
    for i, b in enumerate(report["breaches"][:MAX_PDF], 1):
        rows = [[f"{i}. {b['kind_label']}", b["rule"]], ["Version", _version(b) or "-"], ["When", b["happened_at"]], ["Subject", " ".join(x for x in (b["network"], b["address"]) if x)],
                ["Customer", b["customer"]], ["Transaction", b["tx_hash"]], ["Evidence", "; ".join(b["evidence"])], ["Record", b["record"]], ["Decided", _decided(b)],
                ["Still open", f"Yes: {b['open_reason']}" if b["open"] else "No"]]
        s += [_table([r for r in rows if r[1]], widths, styles), Spacer(1, 6)]
    if not report["breaches"]:
        s.append(_p("None listed. See the statement above for what was looked at.", styles["BodyText"]))
    elif report["total"] > MAX_PDF:
        s.append(_p(f"This PDF lists the first {MAX_PDF} of {report['total']} breaches, open ones first. The JSON and CSV files hold all of them.", styles["BodyText"]))
    s += [_p("Limits", styles["Heading2"]), *[_p("- " + x, styles["BodyText"]) for x in report["limitations"]]]

    def footer(canvas, d):
        canvas.setFont("Helvetica", 7)
        canvas.drawString(15 * mm, 8 * mm, f"{REPORT_VERSION} | content sha256 {report['content_sha256'][:16]}... | page {d.page}")
    doc.build(s, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def _period(first: date = Query(alias="from"), last: date = Query(alias="to")) -> tuple[date, date]:
    if last < first or (last - first).days >= MAX_DAYS or last.year > 9000:
        raise HTTPException(status_code=422, detail=f"Choose a start day on or before the end day, at most {MAX_DAYS} days")
    return first, last


@router.get("")
def breach_report(period=Depends(_period), user=Depends(get_current_user)):
    """The report for the screen: every number, and the first breaches (open ones first)."""
    with connect() as db:
        report = build(db, user, *period)
        if report["scope"] == "organisation":  # this shows colleagues' screenings, so looking is recorded too
            audit.record(db, "screening.breach_report_viewed", actor=user, target_type="breach_report", target_id=report["content_sha256"][:16],
                         details={**report["period"], "total": report["total"]})
    return {**report, "breaches": report["breaches"][:MAX_SHOWN], "shown": min(MAX_SHOWN, report["total"])}


@router.get("/export")
def export_breach_report(period=Depends(_period), format: Literal["pdf", "json", "csv"] = "pdf", user=Depends(download_user)):
    with connect() as db:
        report = build(db, user, *period)
    body = to_pdf(report) if format == "pdf" else (json.dumps(report, indent=2, ensure_ascii=False) if format == "json" else to_csv(report)).encode()
    digest = hashlib.sha256(body).hexdigest()
    with connect() as db:   # fail closed: no audit record, no download
        audit.record(db, "screening.breach_report_exported", actor=user, target_type="breach_report", target_id=report["content_sha256"][:16],
                     details={"format": format, **report["period"], "total": report["total"], "open": report["open"], "content_sha256": report["content_sha256"], "file_sha256": digest})
    media = {"pdf": "application/pdf", "json": "application/json", "csv": "text/csv; charset=utf-8"}[format]
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="amlpro-breach-report-{period[0]}-{period[1]}.{format}"',
                                                     "X-Content-SHA256": digest, "Cache-Control": "no-store"})
