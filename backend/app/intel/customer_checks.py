"""Which checks are done for a customer or business counterparty, and which are missing or out of date (roadmap S9.14.07, S10.15.08).

Read from saved records only; no provider is called. The screenings and decisions are the reader's own, as on the customer page. A check that
was not done is "missing" and never "nothing found". No ranking, no score and no total: the list says what to do next, and the comparison
puts the same facts side by side. AMLPro checks wallets, not people or companies, and the note says so.
"""
from app.intel import customer_risk

MAX_LISTED = 100
NAMES = {"addresses": "Wallet addresses recorded", "screening": "Every address screened", "transactions": "Transactions read in the screening", "transfers": "Deposit or withdrawal screened",
         "decisions": "Findings decided by a person", "policy": "Customer risk policy set", "monitoring": "Every address watched", "designations": "Sanctions-change notices handled"}
NOT_DONE = ("missing", "out_of_date", "open")
NOTE = ("Missing means that no record of the check was found among your own screenings, decisions and watches; a colleague may have done it. It never means that nothing was wrong. AMLPro checks wallets. "
        "Identity, ownership, licences and contracts of a customer or company are not checked here.")


def build(db, customer: dict, addresses: list, user: dict, policy: dict, watched: list[dict]) -> dict:
    from app.intel.designation_notices import ensure_schema as ensure_notices
    from app.intel.labels import norm
    risk = customer_risk.consolidated(customer, addresses, user, policy=policy)
    c, total, days = risk["coverage"], len(addresses), risk["coverage"]["stale_after_days"]
    of = lambda n: f"{n} of {total} address{'' if total == 1 else 'es'}"  # noqa: E731
    checks = {}

    def put(key, state, detail, at=None):
        checks[key] = {"state": state, "detail": detail, "at": at}
    stamps = [e["screened_at"] for e in risk["addresses"] if e["screened_at"]]
    oldest = min(stamps, default=None)
    if not total:
        put("addresses", "missing", "No wallet address is recorded, so nothing could be checked.")
        for key in ("screening", "transactions", "monitoring", "decisions"):
            put(key, "missing", "Not possible without an address.")
    else:
        put("addresses", "done", of(total) + " recorded.")
        put("screening", *(("missing", of(c["not_screened"]) + " never screened." + (f" {c['out_of_date']} more out of date." if c["out_of_date"] else "")) if c["not_screened"] else ("out_of_date", f"{of(c['out_of_date'])} not screened in the last {days} days.") if c["out_of_date"]
                           else ("done", f"All screened in the last {days} days.")), oldest)
        # None: "Screen all" keeps the result but not whether every transaction could be read
        unread = sum(e["complete"] is not True for e in risk["addresses"])
        put("transactions", *(("missing", f"{of(unread)} without a saved screening that read the transactions.") if unread else ("done", "Read for every address.")))
        keys = {(w["network"], norm(w["network"], w["address"])) for w in watched}
        unwatched = sum((a["network"], a["address_key"]) not in keys for a in addresses)
        put("monitoring", *(("missing", f"{of(unwatched)} not on your watchlist.") if unwatched else ("done", "You watch every address.")))
        flagged = [e for e in risk["addresses"] if e["status"] and e["status"] not in (customer_risk.CLEAN, customer_risk.INSUFFICIENT) and e["decision"] is None]
        undecided = len(flagged) + sum(t["review_required"] and t["decision"] is None for t in risk["transfers"])
        waiting = risk["decisions"]["awaiting_approval"] + risk["decisions"]["open"]
        put("decisions", *(("open", f"{undecided} without a decision, {waiting} on hold, escalated or waiting for approval.") if undecided or waiting else
                           ("done", "Every finding has a decision.") if risk["decisions"]["total"] else ("done", "No finding to decide.") if c["complete"] else
                           ("missing", "Not possible until every address is screened.")))
    latest = risk["transfers"][0]["screened_at"] if risk["transfers"] else None
    put("transfers", *(("done", f"{len(risk['transfers'])} latest result(s) saved.") if latest else ("missing", "No deposit or withdrawal screening is saved.")), latest)
    put("policy", *(("missing", "The default policy is used; nobody set one for this customer.") if policy.get("is_default") else ("done", f"Version {policy['version']}.")), policy.get("updated_at"))
    ensure_notices(db)
    notices = {(r["network"], norm(r["network"], r["address"])) for r in db.execute("SELECT network, address FROM sanctions_designation_notices WHERE tenant_id=? AND acknowledged_at IS NULL", (customer["tenant_id"],))}
    hit = sum((a["network"], a["address_key"]) in notices for a in addresses)
    put("designations", *(("open", f"{of(hit)} later added to an official sanctions list; the notice is not handled.") if hit else
                          ("done", "No open notice.") if total else ("missing", "Not possible without an address.")))
    return {"customer": risk["customer"], "checks": {k: checks[k] for k in NAMES}, "not_done": [k for k in NAMES if checks[k]["state"] in NOT_DONE],
            "result": risk["consolidated_result"], "result_complete": c["complete"],
            "facts": {"addresses": total, "networks": sorted({a["network"] for a in addresses}), "oldest_screening_at": oldest,
                      "reasons": sorted({r for d in risk["drivers"] for r in d["reasons"]})[:5], "policy": {k: policy[k] for k in ("rescreen_days", "hold_from", "insufficient_action")},
                      "transfers_with_review": sum(t["review_required"] for t in risk["transfers"]), "decisions": risk["decisions"]}}
