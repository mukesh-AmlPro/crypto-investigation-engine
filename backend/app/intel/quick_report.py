"""AMLPro Quick Screening Report (S7.21.15): two to three pages for a wallet, a transaction, a deposit or a withdrawal.

Page 1 answers what was flagged, what was checked and what the next step is. Page 2 shows how the figures came about and where they come from. Page 3
holds the patterns, the model, the coverage, the limits and the means to check the report. It is drawn from the saved screening alone: nothing is read
again, scored again or left out because of a plan. A sanctions match, a freeze and every serious finding stand on the first page.
"""
from app.intel import issued_reports, report_design as d
from app.intel.check_words import PROOF, amount, day, list_used, moment, party_of, percent, period, since_line, title
from app.intel.wallet_check import LEVEL_TITLES

PRODUCT, PRIVATE = "Quick Screening Report", "Confidential"
PARTS = {"sanctions": "Sanctions", "exposure": "Counterparty exposure", "behaviour": "Activity patterns", "attribution": "Label on the address", "source_reliability": "Missing data", "relationships": "Flagged relations", "recency": "Recent activity"}
IDENTITY = {"issuer": "issuer's contract", "native": "native coin", "unverified": "contract not verified"}
TRADES = ("sending", "receiving", "p2p_buy", "p2p_sell", "received")           # purposes for which the table of a person-to-person trade is printed
W = d.WIDTH


# ------------------------------------------------------------------ page 1
def _head(report: dict, name: str, subject: str) -> list:
    s, c = report["screening"], report["screening"]["check"]
    state = "INSUFFICIENT DATA" if c["score"] is None else c["band"].upper() + ("  /  PARTIAL DATA" if c["rating"]["state"] == "partial" else "")
    minimum = f"Base {c['rating']['base']:g}, minimum {c['rating']['minimum']['points']:g}" if c["rating"]["minimum"] else None
    step = c["next_step"]
    return [d.p(f"{report['report_id']}  /  Screened {moment(s['screened_at'])}", "kicker"), d.Spacer(1, 3), d.p(name, "subject"), d.Spacer(1, 2), d.p(subject, "mono"), d.Spacer(1, 11),
            d.verdict(c["score"], c["band"], state, minimum, c["lead"]["title"], c["lead"]["text"]), d.Spacer(1, 10), d.advice(step["situation"], c["band"], step["when"], step["title"], step["text"]), d.Spacer(1, 13)]


def _figures(c: dict):
    return d.figures([(f["name"], f["value"], f["note"]) for f in c["figures"]])


def _exposure(c: dict) -> list:
    x = c["exposure"]
    words = x["words"]
    if not x["transfers"]:
        return [d.block(d.heading(words["title"]), d.p(words["both"], "note"))]
    out = []
    for key, name in (("incoming", "Incoming"), ("outgoing", "Outgoing")):
        out += [d.side(f"{name}  ·  {d.count(sum(r['transfers'] for r in x[key]), 'transfer')}", x[key], words[key]), d.Spacer(1, 9)]
    return [d.block(d.heading(words["title"], period(c["sample"])), *out, d.legend(x["all"], LEVEL_TITLES), d.Spacer(1, 3), d.p(words["both"], "strong"))]


def _links(c: dict) -> list:
    """Official records behind the first page. A link stands here only when there is an address to open."""
    return [d.Spacer(1, 5), d.grid([[d.link(x["text"], x["url"]) for x in c["links"]]], [W / 3] * len(c["links"]))] if c["links"] else []


# ------------------------------------------------------------------ pages 2 and 3, shared
def _sanctions(c: dict, head=d.heading) -> list:
    """A transaction: the edition that was used and every listed party, with the day since when an archive holds the address."""
    rows = [r for m in c["sanctions"]["matches"][:3] for r in ((m["result"], [d.p(m["address"], "monosmall"), d.p(party_of(m), "cell")]), ("Address on the list", since_line(m)))]
    return [d.block(head("Sanctions list"), d.facts([("List used", f"OFAC SDN List. {list_used(c['sanctions']['list'])}"), *(rows or [("Result", "No party of this payment is on the list.")])], W, 36 * d.mm)), d.Spacer(1, 11)]


def _score(c: dict) -> list:
    """Every part of the score, also those that add nothing, then the rule that raised it. Points are scaled to the parts that could be assessed."""
    weight = sum(f["weight"] for f in c["score_parts"] if f["available"]) or 1
    rows = sorted(((PARTS.get(f["factor"], f["factor"]), f["contribution"] * 100 / weight if f["available"] else None) for f in c["score_parts"]), key=lambda r: -(r[1] if r[1] is not None else -1))
    r = c["rating"]
    end = "Too few parts could be assessed, so there is no score." if c["score"] is None else f"Sum of the parts {r['base']:g}" + (f"; minimum for a {r['minimum']['rule']} {r['minimum']['points']:g}" if r["minimum"] else "") + f"; score {c['score']:g} ({c['band']})."
    return [d.block(d.heading("How the score was made", f"model {c['score_method']}"), d.contributions([(name, points, "not assessed" if points is None else f"{points:.1f}") for name, points in rows]), d.Spacer(1, 4), d.p(end, "strong")), d.Spacer(1, 11)]


def _coverage(report: dict, head=d.heading) -> list:
    c = report["screening"]["check"]
    rows = [[d.p(k["name"], "cellstrong"), d.state_word(k["state"]), k["detail"]] for k in c["checked"]]
    out = [d.block(head("What was checked"), d.table(["Check", "Status", "What it covers"], rows, [40 * d.mm, 26 * d.mm, W - 66 * d.mm])), d.Spacer(1, 11)]
    if report["analyst_reviews"] or report["risk_decisions"]:
        rows = [[day(r["recorded_at"]), str(r["decision"]).replace("_", " "), r["analyst"], r["rationale"]] for r in report["analyst_reviews"]]
        rows += [[day(r.get("created_at") or r.get("recorded_at")), str(r.get("decision") or "").replace("_", " "), r.get("decided_by") or r.get("analyst") or "", r.get("reason") or r.get("rationale") or ""] for r in report["risk_decisions"]]
        out += [d.block(head("Analyst review"), d.table(["Date", "Decision", "Analyst", "Reason"], rows, [26 * d.mm, 30 * d.mm, 46 * d.mm, W - 102 * d.mm])), d.Spacer(1, 11)]
    return out


def _closing(report: dict, method: str, head=d.heading) -> list:
    c, sig, check = report["screening"]["check"], report["signature"], f"{issued_reports.SITE}/verify-report"
    signed = f"{sig['algorithm']}, key {sig['key_id']}" if sig["status"] == "signed" else "Not signed on this server"
    facts = d.facts([("Report number", report["report_id"]), ("Digital signature", signed), ("Content SHA-256", d.p(report["content_sha256"], "monosmall"))], W - 32 * d.mm, 32 * d.mm)
    text = f"Scan the code or open {check.removeprefix('https://')} to check that AMLPro issued this report and that the file is unchanged. The code holds only the report number. The SHA-256 is a fingerprint of the content and no signature by itself."
    return [d.block(head("Method and limits"), d.p(f"{method} Model {c['score_method']}, report data {c['methodology']}.", "small")), d.Spacer(1, 10),
            d.block(head("Check this report"), d.grid([[[facts, d.Spacer(1, 4), d.p(text, "small")], d.qr(f"{check}#{report['report_id']}", 24 * d.mm)]], [W - 26 * d.mm, 26 * d.mm]))]


# ------------------------------------------------------------------ a wallet, also as sender of a deposit or destination of a withdrawal
def _figures_table(c: dict) -> list:
    """Each category in both directions: value, share of that direction and number of transfers."""
    x = c["exposure"]
    sides = {key: {r["category"]: r for r in x[key]} for key in ("incoming", "outgoing")}

    def cells(r: dict | None) -> list:
        return ["–", "–", "–"] if r is None else [d.usd(r["usd"]) if r["usd"] is not None else "no price", percent(r["share_pct"], True), str(r["transfers"])]
    rows = [[d.dot(r["level"]), [d.p(r["title"], "cellstrong"), *([d.p(", ".join(e["name"] for e in r["entities"][:3]), "small")] if r["entities"] else [])], *cells(sides["incoming"].get(r["category"])), *cells(sides["outgoing"].get(r["category"]))] for r in x["all"]]
    total = [["", d.p("Total", "cellstrong")] + [v for key in ("incoming", "outgoing") for v in (d.usd(sum(r["usd"] or 0 for r in x[key])) if x["basis"] == "value" else "–", "100%" if x[key] else "–", str(sum(r["transfers"] for r in x[key])))]]
    n = [5 * d.mm, W - 133 * d.mm, 24 * d.mm, 22 * d.mm, 18 * d.mm, 24 * d.mm, 22 * d.mm, 18 * d.mm]
    return [d.block(d.heading("Exposure figures", period(c["sample"])), d.table(["", "Counterparty", "Incoming", "Share", "Transfers", "Outgoing", "Share", "Transfers"], rows + total, n, right=(2, 3, 4, 5, 6, 7)), d.Spacer(1, 4), d.p(f"{x['basis_note']} {x['note']} {x['risky_means']}", "small")), d.Spacer(1, 11)]


def _reconcile(c: dict) -> list:
    x = c["exposure"]
    rows = [[a["asset"], [*([d.p(a["contract"], "monosmall")] if a["contract"] else []), d.p(IDENTITY[a["identity"]], "small")], amount(a["received"]), amount(a["sent"]), d.usd(a["usd"]) if a["usd"] is not None else "no price"] for a in x["assets"][:5]]
    more = len(x["assets"]) - 5
    return [d.block(d.heading("From transactions to these figures"), d.p(c["reconciliation"]["text"], "cell"), d.Spacer(1, 5), d.table(["Asset", "Contract", "Received", "Sent", "Value"], rows, [24 * d.mm, W - 118 * d.mm, 34 * d.mm, 34 * d.mm, 26 * d.mm], right=(2, 3, 4)),
                    *([d.Spacer(1, 3), d.p(f"{more} further {'asset is' if more == 1 else 'assets are'} in the data file of this report.", "small")] if more > 0 else [])), d.Spacer(1, 11)]


def _now_and_past(c: dict, head=d.heading) -> list:
    rows = [[d.p(r["title"], "cellstrong"), [*[d.p(t, "cell") for t in r["now"]], *([d.p(r["contract"], "monosmall")] if r["contract"] else [])], [d.p(t, "cell") for t in r["before"]]] for r in c["now_past"]]
    if before := c.get("previous"):
        rows.append([d.p("Last screening", "cellstrong"), d.p(" ".join(before["changes"]), "cell"), d.p(f"{moment(before['screened_at'])}: {'no score' if before['score'] is None else format(before['score'], 'g') + ' of 100'}.", "cell")])
    return [d.block(head("Now, and in the past"), d.table(["", "At screening", "Before"], rows, [30 * d.mm, 80 * d.mm, W - 110 * d.mm])), d.Spacer(1, 11)]


def _p2p(c: dict) -> list:
    ink = {"high": "b", "medium": "b"}
    rows = [[q["question"], d.rich([(q["answer"], ink.get(q["level"], "b"))], "cell"), q["detail"]] for q in c["p2p"]]
    return [d.block(d.heading("P2P trade check"), d.table(["Question", "Answer", "Detail"], rows, [56 * d.mm, 28 * d.mm, W - 84 * d.mm]), d.Spacer(1, 3),
                    d.p("No score is made from this table. It covers the wallet and not the bank transfer: whether a bank acts on a complaint about that money cannot be predicted here.", "small")), d.Spacer(1, 11)]


def _patterns(c: dict) -> list:
    group, shown = c["cohort"], c["behaviour"][:4]
    rows = [[[d.p(b["title"], "cellstrong"), d.p(b["observed"], "cell")], b["other_reasons"], f"{b['ordinary_percent']} of 100" if b["ordinary_percent"] is not None else "not measured"] for b in shown]
    note = f"Ordinary wallets: {group['wallets']} active {group['network']} wallets taken from one block, measured on {day(group['measured'])} with rules {group['rules']}. " if group else "How common these patterns are on this network has not been measured. "
    return [d.block(d.heading("Activity patterns"), d.table(["Observed", "Other explanation", "Ordinary wallets"], rows, [W - 84 * d.mm, 56 * d.mm, 28 * d.mm], right=(2,)), d.Spacer(1, 3), d.p(note + "The patterns do not tell criminal from ordinary wallets and set no minimum score.", "small")), d.Spacer(1, 11)] if rows else []


def _findings(c: dict) -> list:
    rows = [[d.dot(f["level"]), [d.p(f["title"], "cellstrong"), d.p(f["text"], "cell")], f["source"]] for f in c["findings"][:c["main_findings"]] if f["kind"] not in ("sanctions", "freeze", "exposure", "pattern")]            # those four have a place of their own
    return [d.block(d.heading("Further findings"), d.table(["", "Finding", "Source"], rows, [5 * d.mm, W - 51 * d.mm, 46 * d.mm])), d.Spacer(1, 11)] if rows else []


def _transfer(s: dict) -> list:
    """What a deposit or withdrawal adds: the payment, whose rating this is, and the outcome of the workspace's own policy."""
    c = s["check"]
    got = ", ".join(f"{r['amount'] or 'unknown amount of'} {r['asset']}" for r in s.get("received") or []) or "Not available"
    rated = (c["address"], "sender" + (f" with the highest risk of {c['one_of']}" if c["one_of"] > 1 else "")) if s["kind"] == "deposit" else (c["address"], "destination")
    rows = [*([("Received", got), ("Deposit address", d.p(s["address"], "monosmall"))] if s["kind"] == "deposit" else []), ("Rated wallet", d.rich([(rated[0], "mono"), (f"  {rated[1]}", "")], "cell")), ("Your policy", "Manual review required" if s["review_required"] else "No manual review required; this is no clearance")]
    return [d.block(d.facts(rows, W, 36 * d.mm)), d.Spacer(1, 11)]


def _wallet(report: dict) -> tuple[list, str]:
    s, c = report["screening"], report["screening"]["check"]
    e, subject = c["entity"], s["tx_hash"] if s["kind"] == "deposit" else s["address"]
    first = [*_head(report, title(c, s["kind"] if s["kind"] != "address" else None), subject), *(_transfer(s) if s["kind"] in ("deposit", "withdrawal") else []), _figures(c), d.rule(10, 10), *_exposure(c), d.rule(10, 9), d.block(d.p(c["why"]["title"], "h3"), d.p(c["why"]["text"], "note"), *_links(c)), d.Spacer(1, 8), d.p(f"Sources: {c['sources']}", "small")]
    second = [d.PageBreak(), *_findings(c), *(_figures_table(c) if c["exposure"]["transfers"] else []), *(_reconcile(c) if c["sample"]["read"] and c["exposure"]["transfers"] else []), *_now_and_past(c)]
    if e["known"]:
        second += [d.p(f"The label {e['name']} ({(PROOF.get(e['classification']) or 'not verified').lower()}) comes from: {e['source'] or 'source not recorded'}. It names a service or a party and not the person who uses the address.", "small"), d.Spacer(1, 11)]
    third = [*(_p2p(c) if c["purpose"] in TRADES else []), *_patterns(c), *_score(c), *_coverage(report)]
    return [*first, *second, *third, *_closing(report, "The score is made by fixed rules (0 to 100). It supports a decision; it is no probability and no finding of misconduct. Transfers between addresses do not prove who owns them. Exposure describes the past of the wallet and not the content of a future payment. "
                                               "Results reflect the data at screening time. This is no legal advice.")], subject


# ------------------------------------------------------------------ a transaction
def _transaction(report: dict) -> tuple[list, str]:
    s, c = report["screening"], report["screening"]["check"]
    t, moves = c["transaction"], c["transfers"]
    main = moves[0] if moves else None
    first = [*_head(report, c["title"], s["tx_hash"]), _figures(c), d.rule(10, 10), d.block(d.heading("What happened, and when"), d.timeline(c["dates"], day)), d.rule(6, 9), d.block(d.p("What remains unknown", "h3"), d.p(" ".join(c["unknowns"]), "note"), *_links(c)), d.Spacer(1, 8),
             d.p(f"Sources: {c['sources']}", "small")]
    known = {p["address"]: p for p in c["parties"]}
    name = lambda a: (known[a]["name"] or known[a]["category"]) if a in known else "not stated"  # noqa: E731
    second = [d.PageBreak()]
    if main:
        end = lambda a: (a or "not stated", name(a), known[a]["level"] if a in known else "unknown")  # noqa: E731
        second += [d.block(d.heading("Flow of this payment"), d.flow(end(main["from"]), end(main["to"]), f"{amount(main['amount']) if main['amount'] else 'unknown'} {main['asset']}"), d.Spacer(1, 3)), d.Spacer(1, 6)]
        rows = [[d.p(x["from"] or "not stated", "monosmall"), d.p(x["to"] or "not stated", "monosmall"), [d.p(f"{amount(x['amount']) if x['amount'] else 'unknown'} {x['asset']}", "cellstrong"), d.p(IDENTITY[x["identity"]], "small")], d.usd(x["usd"]) if x["usd"] is not None else "no price"] for x in moves[:8]]
        second += [d.table(["From", "To", "Amount", "Value then"], rows, [60 * d.mm, 60 * d.mm, 34 * d.mm, W - 154 * d.mm], right=(3,))]
        second += [d.Spacer(1, 3), d.p(f"{c['transfer_count'] - 8} further transfers are in the data file of this report.", "small")] if c["transfer_count"] > 8 else []
        second.append(d.Spacer(1, 11))
    rows = [[d.dot(p["level"]), [d.p(p["address"], "monosmall"), d.p(f"{(', '.join(p['roles']) or 'party').capitalize()}. {p['name'] or p['category']}", "cell")], [d.p(x, "cell") for x in p["then"]], [d.p(x, "cell") for x in p["now"]]] for p in c["parties"][:6]]
    second += [d.block(d.heading("The parties, then and now"), d.table(["", "Address", f"On the payment date ({day(t['time'])})", "At screening"], rows, [5 * d.mm, 68 * d.mm, 52 * d.mm, W - 125 * d.mm]), d.Spacer(1, 3),
                       d.p((f"{c['party_count'] - 6} further parties are in the data file. " if c["party_count"] > 6 else "") + "The left column rests on archived list editions and freeze events. An address that was not listed on a day was not cleared on that day.", "small")), d.Spacer(1, 11)]
    rows = [[str(x["points"]), [d.p(x["title"], "cellstrong"), d.p(x["text"], "cell")], x["source"], x["effect"]] for x in c["signals"][:8]]
    second += [d.block(d.heading("Signals behind the score", f"model {c['score_method']}"), d.table(["Points", "Signal", "Source", "Effect"], rows, [15 * d.mm, W - 87 * d.mm, 42 * d.mm, 30 * d.mm]) if rows else d.p("No signal was found.", "note"), d.Spacer(1, 3), d.p("The strongest signal alone decides the score of a transaction; signals are not added up.", "small")), d.Spacer(1, 11)]
    return [*first, *second, *_sanctions(c), *_coverage(report), *_closing(report, "The score covers this payment and its parties (0 to 100). It is no score of their wallets, no probability and no finding of misconduct. Results reflect the data at screening time and say nothing about what the parties knew on the payment date. This is no legal advice.")], s["tx_hash"]


def render(report: dict) -> bytes:
    """``report``: the KYT report with its number and signature (issued_reports.issue)."""
    c = report["screening"]["check"]
    story, subject = (_transaction if c.get("kind") == "transaction" else _wallet)(report)
    return d.document(story, product=PRODUCT, subject=subject, reference=report["report_id"], made_at=moment(report["generated_at"]), confidentiality=PRIVATE, accent=d.BANDS.get(c["band"], d.NO_BAND))
