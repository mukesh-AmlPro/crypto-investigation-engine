"""AMLPro Quick Screening Report (S7.21.15): two to three pages for a wallet, a transaction, a deposit or a withdrawal.

Page 1 answers what was flagged, what was checked and what the next step is. Page 2 shows how the figures came about and where they come from. Page 3
holds the patterns, the model, the coverage, the limits and the means to check the report. It is drawn from the saved screening alone: nothing is read
again, scored again or left out because of a plan. A sanctions match, a freeze and every serious finding stand on the first page.
"""
from app.intel import issued_reports, report_design as d
from app.intel.check_words import PROOF, amount, day, list_used, moment, party_of, period, since_line, title, tx_page
from app.intel.wallet_check import LEVEL_TITLES

PRODUCT, PRIVATE = "Quick Screening Report", "Confidential"
PARTS = {"sanctions": "Sanctions", "exposure": "Counterparty exposure", "behaviour": "Activity patterns", "attribution": "Label on the address", "source_reliability": "Missing data", "relationships": "Flagged relations", "recency": "Recent activity"}
IDENTITY = {"issuer": "issuer's contract", "native": "native coin", "unverified": "contract not verified"}
TRADES = ("p2p_buy", "p2p_sell")                                               # purposes for which the table of a person-to-person trade is printed
W = d.WIDTH


# ------------------------------------------------------------------ page 1
def _head(report: dict, name: str, subject: str) -> list:
    s, c = report["screening"], report["screening"]["check"]
    word = "NOT RATED" if c["score"] is None else c["band"].upper()
    cover = {"complete": "Full history reviewed" if c.get("kind") != "transaction" else "Full payment read", "partial": "Partial coverage", "insufficient": "Insufficient data"}[c["rating"]["state"]]
    url, step = tx_page(s["network"], s["tx_hash"]) if s["kind"] in ("transaction", "deposit") else c["address_url"], c["next_step"]
    who = [[[d.p(x["name"], "tilename"), d.p(x["value"], "cellstrong") if i else d.named(c["symbol"], x["value"])] for i, x in enumerate(c["identity"])]]
    return [d.grid([[d.p(f"Screened {moment(s['screened_at'])}", "kicker"), d.p(f"Report {report['report_id']}", "right")]], [W / 2, W / 2]), d.Spacer(1, 2), d.p(name, "subject"), d.Spacer(1, 1),
            d.grid([[d.p(subject, "mono"), d.link("Open in explorer", url) if url else ""]], [W - 29 * d.mm, 29 * d.mm]), d.Spacer(1, 7), d.grid(who, [30 * d.mm, 35 * d.mm, 21 * d.mm, 34 * d.mm, W - 120 * d.mm], ("RIGHTPADDING", (0, 0), (-1, -1), 6)), d.Spacer(1, 8),
            d.hero(c["score"], c["band"], word, cover, c["lead"]["title"], c["primary"]), d.Spacer(1, 7), d.steps(step["situation"], c["band"], step["when"], step["title"], step["actions"]), d.Spacer(1, 9)]


def _round(value: float | None) -> str:
    """Short enough for the middle of a ring; the exact sum stands in the table."""
    return "–" if value is None else next((f"${value / n:,.2f}{u}" for n, u in ((1e9, "B"), (1e6, "M"), (1e3, "K")) if value >= max(n, 1e4)), d.usd(value))


def _ring(x: dict, key: str, size: float, word: str):
    rows = x[key]
    if x["basis"] == "value":
        total = sum(r["usd"] or 0 for r in rows)
        return d.ring(rows, size, [(_round(total), size * 0.115, "Inter-Bold"), (word, size * 0.068, "Inter")])
    return d.ring(rows, size, [(str(sum(r["transfers"] for r in rows)), size * 0.13, "Inter-Bold"), (f"{word}, transfers", size * 0.062, "Inter")])


def _exposure(c: dict, most: int = 5) -> list:
    """Both directions as one whole: every kind with its share, value, transfers and addresses."""
    x = c["exposure"]
    title = f"360° wallet exposure by {'transfer value' if x['basis'] == 'value' else 'number of transfers'}"
    if not x["transfers"]:
        return [d.block(d.heading(title), d.p(x["basis_note"], "note")), d.Spacer(1, 8)]
    rows = [[d.dot(r), [d.p(r["title"], "cellstrong"), *([d.p(", ".join(e["name"] for e in r["entities"][:2]), "tilenote")] if r["entities"] else [])], d.p(r["share_text"], "cellright", bold=True), d.usd(r["usd"]) if r["usd"] is not None else "no price", str(r["transfers"]), str(r["counterparties"])] for r in x["all"][:most]]
    if len(x["all"]) > most:
        rows.append(["", f"{len(x['all']) - most} more on page 2", "", "", "", ""])
    wide = W - 40 * d.mm
    return [d.block(d.heading(title, period(c["sample"])), d.grid([[_ring(x, "all", 96, "in and out"), d.table(["", "Counterparty", "Share", "Value", "Transfers", "Addresses"], rows, [5 * d.mm, wide - 88 * d.mm, 24 * d.mm, 22 * d.mm, 17 * d.mm, 20 * d.mm], right=(2, 3, 4, 5))]], [40 * d.mm, wide], ("VALIGN", (0, 0), (-1, -1), "MIDDLE"))), d.Spacer(1, 8)]


def _status(c: dict) -> list:
    return [d.block(d.tiles(c["cards"])), d.Spacer(1, 9), d.block(d.status_grid(c["statuses"])), d.Spacer(1, 6)]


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
    return [*out, *_reviews(report, head)]


def _reviews(report: dict, head=d.heading) -> list:
    out = []
    if report["analyst_reviews"] or report["risk_decisions"]:
        rows = [[day(r["recorded_at"]), str(r["decision"]).replace("_", " "), r["analyst"], r["rationale"]] for r in report["analyst_reviews"]]
        rows += [[day(r.get("created_at") or r.get("recorded_at")), str(r.get("decision") or "").replace("_", " "), r.get("decided_by") or r.get("analyst") or "", r.get("reason") or r.get("rationale") or ""] for r in report["risk_decisions"]]
        out += [d.block(head("Analyst review"), d.table(["Date", "Decision", "Analyst", "Reason"], rows, [26 * d.mm, 30 * d.mm, 46 * d.mm, W - 102 * d.mm])), d.Spacer(1, 11)]
    return out


def _closing(report: dict, method: str, head=d.heading) -> list:
    c, sig, check = report["screening"]["check"], report["signature"], f"{issued_reports.SITE}/verify-report"
    signed = f"{sig['algorithm']}, key {sig['key_id']}" if sig["status"] == "signed" else "Not signed on this server"
    facts = d.facts([("Report number", report["report_id"]), ("Digital signature", signed), ("Content SHA-256", d.p(report["content_sha256"], "monosmall"))], W - 32 * d.mm, 32 * d.mm)
    text = f"Scan the code or open {check.removeprefix('https://')} to check that AMLPro issued this report and that the file is unchanged. The code holds only the report number."
    return [d.block(head("Method, limits and verification"), d.p(f"{method} Model {c['score_method']}, report data {c['methodology']}.", "small"), d.Spacer(1, 7),
                    d.grid([[[facts, d.Spacer(1, 3), d.p(text, "small")], d.qr(f"{check}#{report['report_id']}", 24 * d.mm)]], [W - 26 * d.mm, 26 * d.mm]))]


# ------------------------------------------------------------------ a wallet, also as sender of a deposit or destination of a withdrawal
def _sides(c: dict) -> list:
    """Incoming and outgoing apart. The shares of each side are shares of that side alone."""
    x, half = c["exposure"], W / 2 - 4 * d.mm

    def one(key: str, name: str):
        rows = x[key]
        n = d.count(sum(r["transfers"] for r in rows), "transfer")
        names = [[d.dot(r), d.p(r["title"], "cell"), d.p(r["share_text"], "cellright", bold=True)] for r in rows[:5]] or [["", d.p("No transfer reviewed", "note"), ""]]
        return [d.p(f"{name}  ·  {n}", "side"), d.Spacer(1, 5), d.grid([[_ring(x, key, 80, "received" if key == "incoming" else "sent"), d.grid(names, [5 * d.mm, half - 57 * d.mm, 20 * d.mm], ("BOTTOMPADDING", (0, 0), (-1, -1), 3))]], [32 * d.mm, half - 32 * d.mm], ("VALIGN", (0, 0), (-1, -1), "MIDDLE"))]
    return [d.block(d.heading("Where funds came from and went", "direct transfers only"), d.grid([[one("incoming", "Incoming"), "", one("outgoing", "Outgoing")]], [half, 8 * d.mm, half])), d.Spacer(1, 10)]


def _figures_table(c: dict) -> list:
    """Each kind in both directions: value, share of that direction, number of transfers, and what the kind means."""
    x = c["exposure"]
    sides = {key: {r["category"]: r for r in x[key]} for key in ("incoming", "outgoing")}

    def cells(r: dict | None) -> list:
        return ["–", "–"] if r is None else [d.usd(r["usd"]) if r["usd"] is not None else "no price", r["share_text"]]
    rows = [[d.dot(r), d.p(r["title"], "cellstrong"), *cells(sides["incoming"].get(r["category"])), *cells(sides["outgoing"].get(r["category"])), str(r["transfers"]), LEVEL_TITLES[r["level"]]] for r in x["all"]]
    total = ["", d.p("Total", "cellstrong")] + [v for key in ("incoming", "outgoing") for v in (d.usd(sum(r["usd"] or 0 for r in x[key])) if x["basis"] == "value" else "–", "100%" if x[key] else "–")] + [str(x["transfers"]), ""]
    n = [5 * d.mm, W - 139 * d.mm, 22 * d.mm, 24 * d.mm, 22 * d.mm, 24 * d.mm, 17 * d.mm, 25 * d.mm]
    return [d.block(d.heading("Exposure breakdown", period(c["sample"])), d.table(["", "Category", "Incoming", "Share", "Outgoing", "Share", "Transfers", "Indicator"], [*rows, total], n, right=(2, 3, 4, 5, 6)), d.Spacer(1, 3), d.p(x["note"], "small")), d.Spacer(1, 10)]


def _people(c: dict) -> list:
    rows = [[d.dot(q), [*([d.p(q["name"], "cellstrong")] if q["name"] else []), d.p(q["address"], "monosmall")], q["title"], {"in": "Incoming", "out": "Outgoing", "both": "Both"}[q["way"]], d.usd(q["usd"]) if q["usd"] is not None else "no price", q["share_text"]] for q in c["exposure"]["top"]]
    return [d.block(d.heading("Top counterparties", "flagged first, then by value" if c["exposure"]["basis"] == "value" else "flagged first, then by transfers"), d.table(["", "Entity or address", "Category", "Direction", "Value", "Share"], rows, [5 * d.mm, W - 110 * d.mm, 41 * d.mm, 19 * d.mm, 24 * d.mm, 21 * d.mm], right=(4, 5))), d.Spacer(1, 10)] if rows else []


def _meaning(c: dict) -> list:
    return [d.block(d.heading("What the result means"), *[x for t in c["explained"] for x in (d.p(t, "cell"), d.Spacer(1, 3))]), d.Spacer(1, 8)]


def _evidence(c: dict, head=d.heading) -> list:
    """Records that a reader can open. Each says how strong it is."""
    rows = [[d.p(x["what"], "cellstrong"), [d.reference(x["ref"], x["url"]), d.p(x["strength"], "tilenote")], x["date"]] for x in c["evidence"]]
    return [d.block(head("Evidence", "references open the public record"), d.table(["Record", "Reference", "Date"], rows, [42 * d.mm, W - 82 * d.mm, 40 * d.mm])), d.Spacer(1, 10)] if rows else []


def _reconcile(c: dict) -> list:
    x = c["exposure"]
    rows = [[a["asset"], [*([d.p(a["contract"], "monosmall")] if a["contract"] else []), d.p(IDENTITY[a["identity"]], "small")], amount(a["received"]), amount(a["sent"]), d.usd(a["usd"]) if a["usd"] is not None else "no price"] for a in x["assets"][:5]]
    more = len(x["assets"]) - 5
    return [d.block(d.heading("From transactions to these figures"), d.p(c["reconciliation"]["text"], "cell"), d.Spacer(1, 5), d.table(["Asset", "Contract", "Received", "Sent", "Value"], rows, [24 * d.mm, W - 118 * d.mm, 34 * d.mm, 34 * d.mm, 26 * d.mm], right=(2, 3, 4)),
                    *([d.Spacer(1, 3), d.p(f"{more} further {'asset is' if more == 1 else 'assets are'} in the data file of this report.", "small")] if more > 0 else [])), d.Spacer(1, 11)]


def _now_and_past(c: dict, head=d.heading, changes_only: bool = False) -> list:
    """``changes_only``: the rows in which something happened, for the short report."""
    rows = [[d.p(r["title"], "cellstrong"), [*[d.p(t, "cell") for t in (r["now"] if not changes_only else r["now"][:-1] or r["now"])], *([d.p(r["contract"], "monosmall")] if r["contract"] else [])], [d.p(t, "cell") for t in r["before"]]] for r in c["now_past"] if not changes_only or r["changed"]]
    if (before := c.get("previous")) and not (changes_only and before["changes"] == ["Nothing changed in the result."]):
        rows.append([d.p("Last screening", "cellstrong"), d.p(" ".join(before["changes"]), "cell"), d.p(f"{moment(before['screened_at'])}: {'no score' if before['score'] is None else format(before['score'], 'g') + ' of 100'}.", "cell")])
    return [] if not rows else [d.block(head("Now, and in the past"), d.table(["", "At screening", "Before"], rows, [30 * d.mm, 80 * d.mm, W - 110 * d.mm])), d.Spacer(1, 11)]


def _p2p(c: dict) -> list:
    """The questions that the first page has not answered already; its first two stand there as statuses."""
    rows = [[q["question"], d.p(q["answer"], "cellstrong"), q["detail"]] for q in c["p2p"][2:]]
    return [d.block(d.heading("P2P trade check"), d.table(["Question", "Answer", "Detail"], rows, [51 * d.mm, 23 * d.mm, W - 74 * d.mm]), d.Spacer(1, 3),
                    d.p("This table adds no points. It covers the wallet and not the bank transfer, whose risk cannot be judged here.", "small")), d.Spacer(1, 11)]


def _patterns(c: dict) -> list:
    group, shown = c["cohort"], c["behaviour"][:4]
    rows = [[[d.p(b["title"], "cellstrong"), d.p(b["observed"], "cell")], b["other_reasons"], f"{b['ordinary_percent']} of 100" if b["ordinary_percent"] is not None else "not measured"] for b in shown]
    note = f"Ordinary wallets: {group['wallets']} active {group['network']} wallets taken from one block, measured on {day(group['measured'])} with rules {group['rules']}. " if group else "How common these patterns are on this network has not been measured. "
    return [d.block(d.heading("Activity patterns"), d.table(["Observed", "Other explanation", "Ordinary wallets"], rows, [W - 84 * d.mm, 56 * d.mm, 28 * d.mm], right=(2,)), d.Spacer(1, 3), d.p(note + "The patterns do not tell criminal from ordinary wallets and set no minimum score.", "small")), d.Spacer(1, 11)] if rows else []


def _findings(c: dict) -> list:
    """Every serious finding that the first page had no room for. None is left to the Advanced report. Patterns stand in one line; they set no minimum."""
    shown = {(x["title"], x["text"]) for x in c["primary"]}
    rows = [[d.dot(f["level"]), d.rich([(f["title"] + ". ", "b"), (f["text"], "")], "cell")] for f in c["findings"] if (f["title"], f["text"]) not in shown and f["kind"] != "pattern"]
    if c["behaviour"]:
        names = ", ".join(b["title"] if i == 0 else b["title"][0].lower() + b["title"][1:] for i, b in enumerate(c["behaviour"][:9]))
        rows.append([d.dot("medium"), d.rich([("Patterns in the activity. ", "b"), (f"{names}. Ordinary wallets show them as well; they set no minimum score.", "")], "cell")])
    table = d.grid(rows, [5 * d.mm, W - 5 * d.mm], ("BOTTOMPADDING", (0, 0), (-1, -1), 4)) if rows else None
    return [] if not rows else [*([d.block(d.heading("Further findings"), table)] if len(rows) < 9 else [d.heading("Further findings"), table]), d.Spacer(1, 7)]


def _transfer(s: dict) -> list:
    """What a deposit or withdrawal adds: the payment, whose rating this is, and the outcome of the workspace's own policy."""
    c = s["check"]
    got = ", ".join(f"{r['amount'] or 'unknown amount of'} {r['asset']}" for r in s.get("received") or []) or "Not available"
    rated = (c["address"], "sender" + (f" with the highest risk of {c['one_of']}" if c["one_of"] > 1 else "")) if s["kind"] == "deposit" else (c["address"], "destination")
    cell = lambda name, value, kind="cellstrong": [d.p(name, "tilename"), d.p(value, kind)]  # noqa: E731
    row = [*([cell("Received", got), cell("Deposit address", s["address"], "monosmall")] if s["kind"] == "deposit" else []), cell(f"Rated wallet: {rated[1]}", rated[0], "monosmall"), cell("Your policy", "Review required" if s["review_required"] else "No review required")]
    return [d.block(d.grid([row], [22 * d.mm, 56 * d.mm, 56 * d.mm, W - 134 * d.mm] if len(row) == 4 else [W - 60 * d.mm, 60 * d.mm], ("RIGHTPADDING", (0, 0), (-1, -1), 6))), d.Spacer(1, 9)]


LIMITS = "The score is made by fixed rules from 0 to 100. It supports a decision and is no finding of misconduct. Results reflect the data at screening time. Transfers between addresses do not prove who owns them. This is an automated report and no legal advice."


def _wallet(report: dict) -> tuple[list, str]:
    s, c = report["screening"], report["screening"]["check"]
    e, x, subject = c["entity"], c["exposure"], s["tx_hash"] if s["kind"] == "deposit" else s["address"]
    first = [*_head(report, title(c, s["kind"] if s["kind"] != "address" else None), subject), *(_transfer(s) if s["kind"] in ("deposit", "withdrawal") else []), *_exposure(c), *_status(c)]
    second = [d.CondPageBreak(95 * d.mm), *([*_sides(c), *_figures_table(c), *_people(c)] if x["transfers"] else []), *_findings(c), *_meaning(c), d.block(d.heading("Wallet profile and coverage"), d.facts2([(r["name"], r["text"]) for r in [*c["holdings"], *c["coverage"]]], label=30 * d.mm)), d.Spacer(1, 10)]
    label = [d.p(f"The label {e['name']} ({(PROOF.get(e['classification']) or 'not verified').lower()}) comes from: {e['source'] or 'source not recorded'}. It names a service or a party and not the person who uses the address.", "small"), d.Spacer(1, 10)] if e["known"] and not c["sanctions"]["matches"] else []
    third = [*(_p2p(c) if c["purpose"] in TRADES else []), *_evidence(c), *_now_and_past(c, changes_only=True), *label, *_reviews(report)]
    return [*first, *second, *third, *_closing(report, LIMITS + f" Sources: {c['sources']}")], subject


# ------------------------------------------------------------------ a transaction
def _flow(c: dict) -> list:
    """The payment itself. Its two sides are checked; what came before and after is not and looks it."""
    main, known = c["transfers"][0] if c["transfers"] else None, {p["address"]: p for p in c["parties"]}
    if not main:
        return []
    end = lambda a: (a or "not stated", (known[a]["name"] or known[a]["category"]) if a in known else "not stated", known[a]["level"] if a in known else "unknown")  # noqa: E731
    return [d.block(d.heading("This payment"), d.flow(end(main["from"]), end(main["to"]), f"{amount(main['amount']) if main['amount'] else 'unknown'} {main['asset']}")), d.Spacer(1, 7)]


def _transaction(report: dict) -> tuple[list, str]:
    s, c = report["screening"], report["screening"]["check"]
    t, moves = c["transaction"], c["transfers"]
    first = [*_head(report, c["title"], s["tx_hash"]), *_flow(c), *_status(c)]
    second = [d.CondPageBreak(95 * d.mm), d.block(d.heading("What happened, and when"), d.timeline(c["dates"], day)), d.Spacer(1, 8)]
    rows = [[d.dot(p["level"]), [d.p(p["address"], "monosmall"), d.p(f"{(', '.join(p['roles']) or 'party').capitalize()}. {p['name'] or p['category']}", "cell")], [d.p(x, "cell") for x in p["then"]], [d.p(x, "cell") for x in p["now"]]] for p in c["parties"][:6]]
    second += [d.block(d.heading("The parties, then and now"), d.table(["", "Address", f"On the payment date ({day(t['time'])})", "At screening"], rows, [5 * d.mm, 68 * d.mm, 52 * d.mm, W - 125 * d.mm]), d.Spacer(1, 3),
                       d.p((f"{c['party_count'] - 6} further parties are in the data file. " if c["party_count"] > 6 else "") + "The left column rests on archived list editions and freeze events. An address that was not listed on a day was not cleared on that day.", "small")), d.Spacer(1, 10)]
    rows = [[d.dot(x["level"]), [d.p(x["title"], "cellstrong"), d.p(x["text"], "cell")], x["source"], x["effect"]] for x in c["signals"][:8]]
    second += [d.block(d.heading("Why this result"), d.table(["", "Finding", "Source", "Effect"], rows, [5 * d.mm, W - 77 * d.mm, 42 * d.mm, 30 * d.mm]) if rows else d.p("No finding raised the result.", "note"), d.Spacer(1, 3), d.p("The strongest finding decides the result of a payment. The other history of the two wallets is not carried over to it.", "small")), d.Spacer(1, 10)]
    if len(moves) > 1:
        rows = [[d.p(x["from"] or "not stated", "monosmall"), d.p(x["to"] or "not stated", "monosmall"), [d.p(f"{amount(x['amount']) if x['amount'] else 'unknown'} {x['asset']}", "cellstrong"), d.p(IDENTITY[x["identity"]], "small")], d.usd(x["usd"]) if x["usd"] is not None else "no price"] for x in moves[:8]]
        second += [d.block(d.heading("All transfers"), d.table(["From", "To", "Amount", "Value then"], rows, [60 * d.mm, 60 * d.mm, 34 * d.mm, W - 154 * d.mm], right=(3,)), *([d.Spacer(1, 3), d.p(f"{c['transfer_count'] - 8} further transfers are in the data file of this report.", "small")] if c["transfer_count"] > 8 else [])), d.Spacer(1, 10)]
    third = [*_evidence(c), d.block(d.heading("What remains unknown"), d.p(" ".join(c["unknowns"]), "cell")), d.Spacer(1, 10), *_sanctions(c), *_coverage(report)]
    return [*first, *second, *third, *_closing(report, LIMITS + f" The result covers this payment and its parties and says nothing about what the parties knew on the payment date. Sources: {c['sources']}")], s["tx_hash"]


def render(report: dict) -> bytes:
    """``report``: the KYT report with its number and signature (issued_reports.issue)."""
    c = report["screening"]["check"]
    story, subject = (_transaction if c.get("kind") == "transaction" else _wallet)(report)
    return d.document(story, product=PRODUCT, subject=subject, reference=report["report_id"], made_at=moment(report["generated_at"]), confidentiality=PRIVATE, accent=d.BANDS.get(c["band"], d.NO_BAND))
