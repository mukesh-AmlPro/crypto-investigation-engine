"""AMLPro Quick Screening Report (S7.21.15): two to three pages that answer "can I deal with this address?" within a minute.

It is drawn from the saved screening alone, so its figures are those of the screen: nothing is read again, scored again or left out because of a plan.
A sanctions match, a serious finding and a gap in the data always stand on the first page. Page 1 has the result, page 2 the exposure, page 3 what was
checked, the limits and how to verify the report.
"""
from app.intel import report_design as d

TITLE = "Quick Screening Report"
PRIVATE = "Confidential. For the person who ordered it"
KINDS = {"address": "Wallet screening", "transaction": "Transaction screening", "deposit": "Deposit screening", "withdrawal": "Withdrawal screening"}
VERIFIED = {"OFFICIALLY CONFIRMED": "officially confirmed", "INDEPENDENTLY VERIFIED": "independently verified", "PUBLICLY REPORTED": "publicly reported, not verified"}
SANCTIONS = {"Confirmed sanctions address match": "On an official list", "Potential match": "Possible match, to be reviewed", "Historical exposure": "Was listed in the past", "No match found": "Not on the lists that were checked", "Insufficient data": "Not checked: no list was loaded"}


FROZEN = {"frozen": "Frozen by the issuer", "not_frozen": "{coins} not frozen now", "unknown": "Could not be read"}


def reference(report: dict) -> str:
    return f"QSR-{report['screening']['id'][:8].upper()}"


def network_name(network: str) -> str:
    from app.chains.registry import UnknownNetwork, get_adapter
    try:
        return get_adapter(network, include_disabled=True).name
    except UnknownNetwork:
        return network


def _balance(b: dict | None) -> list[tuple]:
    if not b or not b["read"]:
        return [("Balance", (b or {}).get("reason") or "Not read in this screening")]
    worth = f", about {d.usd(b['usd'])}" if b["usd"] is not None else ""
    out = [("Balance now", f"{b['amount']} {b['asset']}{worth}")]
    if b["tokens"]:
        out.append(("Tokens held", f"{b['tokens']}, {b['tokens_valued']} with a price" + (f", about {d.usd(b['total_usd'] - (b['usd'] or 0))}" if b["tokens_valued"] else "")))
    return out


def _activity(c: dict) -> list[tuple]:
    s = c["sample"]
    if not s["read"]:
        return [("Transactions", "Not read in this screening")]
    return [("Transactions", f"{s['transactions']}, " + ("the whole history" if s["complete"] else "the newest ones only")), ("First activity", d.moment(s["from"]) + ("" if s["complete"] else " or earlier") if s["from"] else "None seen"), ("Last activity", d.moment(s["to"]) if s["to"] else "None seen")]


def _known(c: dict) -> list[tuple]:
    e = c["entity"]
    out = [("Known as", e["name"]), ("Kind", e["category"] or "Not stated"), ("Named by", f"{e['source'] or 'source not recorded'} ({VERIFIED.get(e['classification'], 'not verified')})")] if e["known"] else [("Known as", e["text"])]
    return out + ([("Contract type", f"{e['contract_type']}, read from its code")] if e["contract_type"] else [])


def _finding(f: dict):
    return d.grid([[d.dot(f["level"]), d.rich([(f"{d.LEVEL_WORDS[f['level']]}: ", "muted"), (f["title"] + ". ", "b"), (f["text"], "")])]], [5 * d.mm, d.WIDTH - 5 * d.mm], ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (0, 0), 2.5))


def _first(report: dict) -> list:
    """The result: who, what score, why, and what to do next."""
    s, c = report["screening"], report["screening"]["check"]
    half, gauge_w = d.WIDTH - 62 * d.mm, 54 * d.mm
    subject = s["tx_hash"] if s["kind"] == "deposit" else s["address"]
    colour = d.BANDS.get(c["band"], d.NO_BAND)
    out = [d.p(KINDS[s["kind"]], "title"), d.Spacer(1, 5), d.p(subject, "mono"), d.Spacer(1, 3),
           d.p(f"{network_name(s['network'])}. Screened {d.moment(s['screened_at'])}. Screening {s['id']}." + (f" Reason: {c['purpose_title'].lower()}." if c["purpose"] != "general" else ""), "small"), d.Spacer(1, 9)]
    words = [d.rich([(c["band"] if c["score"] is None else f"{c['band']} risk", "b")], "lead"), d.Spacer(1, 2), d.p(c["headline"], "body"), d.Spacer(1, 5),
             d.facts([("Sanctions lists", SANCTIONS.get(c["sanctions"]["classification"], c["sanctions"]["classification"])), *([("Coin freeze", FROZEN[c["safety"]["freeze"]["state"]].format(coins=c["safety"]["freeze"]["coins"]))] if c["safety"]["freeze"]["coins"] else []),
                      ("Risky exposure", _risky(c)), ("Counterparties known", _share(c))], half - 22, 38 * d.mm)]
    out += [d.panel([d.grid([[d.gauge(c["score"], c["band"], gauge_w), words]], [62 * d.mm, half - 24])], accent=colour), d.Spacer(1, 10), *(_transfer_facts(s) if s["kind"] in ("deposit", "withdrawal") else [])]
    found = [_finding(f) for f in c["findings"][:c["main_findings"]]] or [d.p("The checks that ran found nothing against this address. That is not the same as clean; page 3 lists what was not checked." if c["score"] is not None else "No finding. The checks could not be completed, so this says nothing about the address.", "body")]
    if more := len(c["findings"]) - c["main_findings"]:
        found.append(d.p(f"{d.count(more, 'more finding')} on the screening page and in the CSV and JSON report.", "small"))
    out += [d.block(d.p("What was found", "h1"), found[0]), *found[1:], d.Spacer(1, 8)]
    out += [d.block(d.p("What to do next", "h1"), *d.bullets(c["actions"])), d.Spacer(1, 8)]
    out += [d.block(d.p({"deposit": "About the sender", "withdrawal": "About the destination"}.get(s["kind"], "About this address"), "h1"), d.facts2([*_known(c), *_balance(c["balance"]), *_activity(c), ("Data and prices of", d.moment(c["sample"].get("retrieved_at") or s["screened_at"])),
                                                                   *([("Last screening", f"{d.moment(c['previous']['screened_at'])}. {' '.join(c['previous']['changes'])}")] if c.get("previous") else [])]))]
    return out


def _risky(c: dict) -> str:
    x = c["exposure"]
    return "Not measured" if x["risky_pct"]["all"] is None else f"{d.percent(x['risky_pct']['all'])} of the {_unit(x)} that was read"


def _share(c: dict) -> str:
    x = c["exposure"]
    return "Not measured" if x["identified_pct"] is None else f"{d.percent(x['identified_pct'])} of the {_unit(x)} that was read"


def _unit(x: dict) -> str:
    return "value" if x["basis"] == "value" else "transfers"


INDIRECT = {"read": "No flagged address was reached", "failed": "The paths could not be read", "not_needed": "Not followed: a direct finding already decides", "not_asked": "Not asked for in this screening"}


def _exposure(c: dict) -> list:
    x, s, unit = c["exposure"], c["sample"], _unit(c["exposure"])
    out = [d.p("Exposure", "title"), d.Spacer(1, 4), d.p("Who this address dealt with, in percent. Each transfer counts once, by what is known about its other side.", "body"), d.Spacer(1, 8)]
    if not x["transfers"]:
        return [*out, d.panel([d.p(x["basis_note"], "body")]), d.Spacer(1, 8)]
    unknown = next((r["share_pct"] for r in x["all"] if r["level"] == "unknown"), 0) or 0
    two = f"{len(c['indirect'])} flagged" if c["indirect"] else "None seen" if c["indirect_state"] == "read" else "Not checked"
    most = max((i["most_pct"] for i in c["indirect"] if i["most_pct"] is not None), default=None)
    out += [d.figures([("Risky exposure", d.percent(x["risky_pct"]["all"]), f"of the {unit}, direct dealings", d.measure(x["risky_pct"]["all"], d.LEVELS["high"])), ("Counterparties known", d.percent(x["identified_pct"]), f"of the {unit} has a name", d.measure(x["identified_pct"], d.BLUE)),
                       ("No label", d.percent(unknown), "nobody has named them", d.measure(unknown, d.NO_BAND)), ("Two steps away", two, f"at most {d.percent(most)} of one asset can have gone there" if most is not None else INDIRECT.get(c["indirect_state"], ""), None)]), d.Spacer(1, 12)]
    w = d.WIDTH - 54 * d.mm
    out += [d.block(d.p("By kind of counterparty", "h1"), d.grid([[d.donut(x["all"]), d.parts_table(x["all"], w, unit, numbered=True)]], [54 * d.mm, w])), d.Spacer(1, 12)]
    for key, title, empty in (("incoming", "Where the money came from", "No incoming transfer was read."), ("outgoing", "Where the money went", "No outgoing transfer was read.")):
        rows = x[key]
        out += [d.block(d.p(title, "h1"), d.bar(rows), d.Spacer(1, 4), d.parts_table(rows, d.WIDTH, unit)) if rows else d.block(d.p(title, "h1"), d.p(empty)), d.Spacer(1, 11)]
    period = f"Transfers from {d.moment(s['from'])} to {d.moment(s['to'])}. " if s["from"] else ""
    total = f"The whole is {d.usd(x['total_usd'])}, incoming and outgoing together. " if x["total_usd"] else ""
    out.append(d.block(d.p("How to read these figures", "h2"), d.p(f"{period}{total}{x['basis_note']} The shares describe the past of the wallet; they do not say that the same share of a new payment is risky. {x['note']} {x['risky_means']}" + (f" {d.count(c['safety']['left_out'], 'row')} without value or with a copied token name {'was' if c['safety']['left_out'] == 1 else 'were'} left out." if c["safety"]["left_out"] else "") + ("" if s["complete"] else " Older transfers of this address are not covered."), "small")))
    return out


PARTS = {"sanctions": "Sanctions", "exposure": "Dealings with flagged addresses", "behaviour": "Patterns", "attribution": "Labels on the address", "source_reliability": "Missing data", "relationships": "Share of flagged parties", "recency": "Recent activity"}


def score_rows(c: dict) -> list[tuple]:
    """Every part of the score, also those that add nothing. Points as the model adds them, scaled to the parts that could be judged."""
    weight = sum(f["weight"] for f in c["score_parts"] if f["available"]) or 1
    rows = [(PARTS.get(f["factor"], f["factor"]), f["contribution"] * 100 / weight if f["available"] else None) for f in c["score_parts"]]
    return [(name, points, "not judged" if points is None else "0" if not points else f"{points:.1f} points") for name, points in sorted(rows, key=lambda r: -(r[1] if r[1] is not None else -1))]


def _sum_text(c: dict) -> str:
    """How the parts become the score, in one line."""
    if c["score"] is None:
        return "Too many parts could not be judged, so there is no score."
    total = sum(points or 0 for _, points, _ in score_rows(c))
    return f"Together {total:.1f}." + (f" A rule then sets the score to {c['score']:g}: {' '.join(c['minimum_rules'][:2])}" if c["minimum_rules"] else "")


def _sanctions(c: dict) -> list:
    sanc, listed = c["sanctions"], c["sanctions"]["list"]
    source = f"{listed.get('source') or 'Official list'}, edition of {listed.get('published') or 'unknown date'}, read {d.moment(listed.get('retrieved_at'))}" + (". It is older than seven days." if listed.get("stale") else ".") if listed.get("available") else "No official list was loaded, so nothing was checked against one."
    out = []
    for m in sanc["matches"][:5]:
        out += [d.facts([*([("Address", m["address"])] if m.get("address") else []), ("Listed as", f"{m['name'] or 'no name given'} ({m['result'].lower()})"), ("List and programme", f"{m['list']}, {', '.join(m['programs']) or 'programme not stated'}"), ("Official source", f"{m['url']} (it has the date of listing)")]), d.Spacer(1, 5)]
    out = out or [d.p(SANCTIONS.get(sanc["classification"], sanc["classification"]) + ".", "body")]
    return [d.block(d.p("Sanctions", "h1"), out[0]), *out[1:], d.p(source, "small"), d.Spacer(1, 9)]


def _closing(report: dict, limits: list[str]) -> list:
    """What was checked and what not, the gaps, the limits, and how to tell a changed report from the real one."""
    s, c = report["screening"], report["screening"]["check"]
    done = [[k["name"], "Done" if k["done"] else "Not done", k["detail"]] for k in c["checked"]]
    out = [d.block(d.p("What was checked", "h1"), d.table(["Check", "State", "Detail"], done, [42 * d.mm, 24 * d.mm, d.WIDTH - 66 * d.mm])), d.Spacer(1, 8)]
    if s.get("data_gaps"):
        out += [d.block(d.p("Gaps in the data", "h1"), *d.bullets([str(g) for g in s["data_gaps"]], "small")), d.Spacer(1, 5)]
    if report["analyst_reviews"] or report["risk_decisions"]:
        out += [d.p("Reviews and decisions", "h1"), *d.bullets([f"{r['decision']} by {r['analyst']}, {d.moment(r['recorded_at'])}: {r['rationale']}" for r in report["analyst_reviews"]] + [f"Decision {r.get('decision') or ''} by {r.get('decided_by') or r.get('analyst') or 'not recorded'}: {r.get('reason') or r.get('rationale') or ''}" for r in report["risk_decisions"]]), d.Spacer(1, 5)]
    return [*out, d.block(d.p("Limits", "h1"), *d.bullets(limits, "small")), d.Spacer(1, 7),
            d.block(d.p("Check this report", "h2"), d.rich([(f"{reference(report)}, {report['report_version']}, {c['score_method']}, {c['methodology']}. SHA-256 of the content: ", ""), (report["content_sha256"], "mono"),
                                                            (". AMLPro keeps this number in its audit log, so a changed report can be told from the real one. For your own checks and your advisers; not for publication.", "")], "small"))]


def _last(report: dict) -> list:
    c = report["screening"]["check"]
    out = [d.Spacer(1, 6), *_sanctions(c)]
    if c["behaviour"]:
        items = [d.rich([(b["title"] + ". ", "b"), (f"{b['observed']} {b['other_reasons']}", ""), (f" {b['ordinary_percent']:g}% of ordinary wallets show this too." if isinstance(b["ordinary_percent"], (int, float)) else "", "muted")]) for b in c["behaviour"][:3]]
        out += [d.block(d.p("Patterns in the transfers: reasons to look closer, no proof", "h1"), d.bullets([items[0]])[0]), *d.bullets(items[1:]), d.Spacer(1, 7)]
    out += [d.block(d.p("What the score is made of", "h1"), d.contributions(score_rows(c)), d.Spacer(1, 3), d.p(_sum_text(c), "small")), d.Spacer(1, 8)]
    return [*out, *_closing(report, ["The score is the result of a model. It is no probability of a crime and no judgment about a person.", "A name or label comes from the source that is given. Moving money between addresses does not show who owns them.",
                                      "The result is true for the moment of the screening. This report is no legal advice and does not clear a transfer."])]


def _transaction(report: dict) -> list:
    """A transaction: the result and the parties on the first page, what moved, the checks and the limits on the second."""
    s, c = report["screening"], report["screening"]["check"]
    t, half = c["transaction"], d.WIDTH - 62 * d.mm
    done = {True: "Went through", False: "Failed: nothing moved", None: "State not given by the source"}[t["executed"]]
    amounts = [f"{x['amount'] or 'unknown'} {x['asset']}" for x in c["transfers"][:3]]
    out = [d.p("Transaction screening", "title"), d.Spacer(1, 5), d.p(s["tx_hash"], "mono"), d.Spacer(1, 3), d.p(f"{network_name(s['network'])}. Screened {d.moment(s['screened_at'])}. Screening {s['id']}.", "small"), d.Spacer(1, 9)]
    words = [d.rich([(c["band"] if c["score"] is None else f"{c['band']} risk", "b")], "lead"), d.Spacer(1, 2), d.p(c["headline"], "body"), d.Spacer(1, 5),
             d.facts([("Sanctions lists", {"No match found": "No party is on the lists that were checked"}.get(c["sanctions"]["classification"], SANCTIONS.get(c["sanctions"]["classification"], ""))), ("State", done), ("Value then", d.usd(c["total_usd"]) + (" for the assets with a price" if c["without_price"] else "") if c["total_usd"] else "No market price was available")], half - 22, 34 * d.mm)]
    out += [d.panel([d.grid([[d.gauge(c["score"], c["band"], 54 * d.mm), words]], [62 * d.mm, half - 24])], accent=d.BANDS.get(c["band"], d.NO_BAND)), d.Spacer(1, 10)]
    found = [_finding(f) for f in c["findings"][:c["main_findings"]]] or [d.p("None of the checks found anything. What was not checked stands on page 2." if c["score"] is not None else "No finding. The checks could not be completed, so this says nothing about the transaction.")]
    out += [d.block(d.p("What was found", "h1"), found[0]), *found[1:], d.Spacer(1, 8), d.block(d.p("What to do next", "h1"), *d.bullets(c["actions"])), d.Spacer(1, 8)]
    fee = f"{t['fee']} {t['fee_asset'] or ''}" if t["fee"] is not None else "Not given"
    out += [d.block(d.p("About this transaction", "h1"), d.facts2([("Time", d.moment(t["time"])), ("Block", str(t["block"]) if t["block"] is not None else "Not in a block yet"), ("Fee", fee), ("Moved", ", ".join(amounts) + (f" and {c['transfer_count'] - 3} more" if c["transfer_count"] > 3 else "") if amounts else "No transfer was read"), ("Parties", str(c["party_count"])), ("Source", t["source"] or "Not given")])), d.Spacer(1, 10)]
    who = [[d.dot(x["level"]), d.p(x["address"], "monosmall"), ", ".join(x["roles"]) or "not known", x["name"] or x["category"], SANCTIONS.get(x["sanctions"], x["sanctions"])] for x in c["parties"][:8]]
    out += [d.p("Who took part", "h1"), d.table(["", "Address", "Role", "Known as", "Sanctions lists"], who, [5 * d.mm, 62 * d.mm, 25 * d.mm, 40 * d.mm, d.WIDTH - 132 * d.mm])]
    if c["party_count"] > 8:
        out.append(d.p(f"{c['party_count'] - 8} more parties are in the CSV and JSON report.", "small"))
    moved = [[d.p(x["from"] or "not given", "monosmall"), d.p(x["to"] or "not given", "monosmall"), f"{x['amount'] or 'unknown'} {x['asset']}", d.usd(x["usd"])] for x in c["transfers"][:10]]
    if moved:
        out += [d.Spacer(1, 10), d.p("What moved", "h1"), d.table(["From", "To", "Amount", "Value then"], moved, [58 * d.mm, 58 * d.mm, 36 * d.mm, d.WIDTH - 152 * d.mm], right=(3,))]
        if c["transfer_count"] > 10:
            out.append(d.p(f"{c['transfer_count'] - 10} more transfers are in the CSV and JSON report.", "small"))
    return out


def _transaction_end(report: dict) -> list:
    return [d.Spacer(1, 10), *_sanctions(report["screening"]["check"]), *_closing(report, ["The score is about this transaction and its parties. It is no score of the wallets and no probability of a crime.", "Values are market prices at the time of the transaction and can differ from what was paid.",
                                                                                            "A name or label comes from the source that is given. The result is true for the moment of the screening. This report is no legal advice and does not clear a transfer."])]


def _transfer_facts(s: dict) -> list:
    """What a deposit or withdrawal adds: the money that came in, whose score this is, and whether the policy asks for a review."""
    c = s["check"]
    got = ", ".join(f"{r['amount'] or 'unknown amount of'} {r['asset']}" for r in s.get("received") or []) or "not known"
    rows = [("Deposit address", s["address"]), ("Received", got), ("Score of", f"{c['address']}, the sender" + (f" with the most serious result of {c['one_of']}" if c["one_of"] > 1 else ""))] if s["kind"] == "deposit" else [("Score of", f"{c['address']}, the destination")]
    return [d.facts([*rows, ("Your review policy", "A person must review this transfer" if s["review_required"] else "No review required. That is no clearance")]), d.Spacer(1, 9)]


def render(report: dict) -> bytes:
    c = report["screening"]["check"]
    if c.get("kind") == "transaction":
        return d.document([*_transaction(report), *_transaction_end(report)], title=TITLE, reference=reference(report), made_at=d.moment(report["generated_at"]), confidentiality=PRIVATE)
    return d.document([*_first(report), d.Spacer(1, 12), d.CondPageBreak(165 * d.mm), *_exposure(c), *_last(report)], title=TITLE, reference=reference(report), made_at=d.moment(report["generated_at"]), confidentiality=PRIVATE)
