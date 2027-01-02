"""AMLPro Advanced Investigation Report (S7.21.16): the main part on at most ten pages, the full lists in the appendix.

It is drawn from saved records alone: the screening with its sample, and the numbered collection that was made for this report (advanced.py). Score,
shares and findings are those of the Quick report of the same screening. What the collection adds stands apart with its own time, and where it would change
the score both numbers are shown. A chart or section appears only when there is data for it; what could not be read is listed under the gaps.
"""
from app.intel import advanced, advanced_words as words, report_charts as charts, report_design as d
from app.intel.check_words import PROOF, amount, count, day, flagged_share, moment, percent, period, share_text, title, tx_page, usd
from app.intel.quick_report import IDENTITY, LIMITS, PARTS, W, _closing, _coverage, _head, _now_and_past, _ring, _sanctions, _score
from app.intel.wallet_check import title_of

PRODUCT, PRIVATE = "Advanced Investigation Report", "Confidential"
MAX_PEOPLE, MAX_ROWS = 60, 160


class _Book:
    """Numbers the sections, sets the targets of the contents and remembers on which page each one begins."""

    def __init__(self, pages: dict | None):
        self.pages, self.found, self.n = {} if pages is None else pages, [], 0

    def __call__(self, name: str, note: str | None = None, letter: str | None = None):
        self.n += letter is None
        number = letter or str(self.n)
        key = f"s{number}"
        self.found.append((key, number, name))
        return d.section_heading(f"{number}  {name}" if letter is None else f"Appendix {number}  {name}", key, note, self.pages)

    def contents(self, entries: list[tuple]):
        rows = [[d.inner_link(f"{'Appendix ' if number.isalpha() else ''}{number}  {name}", key), d.p(str(self.pages.get(key, "")), "headright")] for key, number, name in entries]
        half = -(-len(rows) // 2)
        column = lambda part: d.grid(part, [W / 2 - 22 * d.mm, 12 * d.mm], ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4)) if part else ""  # noqa: E731
        return d.grid([[column(rows[:half]), "", column(rows[half:])]], [W / 2 - 5 * d.mm, 10 * d.mm, W / 2 - 5 * d.mm])


# ------------------------------------------------------------------ page 1
def _dashboard(report: dict, name: str, subject: str, figures: list[tuple], summary: str) -> list:
    """The first page of the Quick report with more figures: the same score, findings and steps, and what the collection adds."""
    return [*_head(report, name, subject), d.tiles([{"name": n, "value": v, "note": t} for n, v, t in figures]), d.Spacer(1, 9), d.p(f"Executive summary  ·  automated assessment, evidence collected {moment(report['advanced']['collected_at'])}", "h3"), d.p(summary, "note"), d.Spacer(1, 8)]


def _wallet_figures(c: dict, people: list, hop: dict) -> list[tuple]:
    x = c["exposure"]
    share = lambda key: flagged_share(x, key)  # noqa: E731
    unit = "of the value" if x["basis"] == "value" else "of the transfers"
    beyond = [f for f in hop["flagged"] if f["hop"] > 1]
    seen = sum(h["addresses"] for h in hop["hops"])
    return [*[(f["name"], f["value"], f["note"]) for f in c["figures"][:2]], ("Incoming, flagged", share("incoming"), f"{unit} received"), ("Outgoing, flagged", share("outgoing"), f"{unit} sent"),
            ("Second hop, flagged", str(len(beyond)) if hop["hops"] else "Not known", f"of {seen} addresses seen" if hop["hops"] else "no trace was read"), ("Identified", "N/A" if x["identified_pct"] is None else percent(x["identified_pct"]), f"{unit}, both directions"),
            ("Counterparties", str(len(people)), f"{sum(1 for p in people if p['name'])} with a name"), (c["figures"][2]["name"], c["figures"][2]["value"], c["figures"][2]["note"])]


# ------------------------------------------------------------------ the parts of a wallet report
def _findings(c: dict, rows: list[dict], book) -> list:
    table = [[d.dot(f["level"]), f"F{i}", [d.p(f["title"], "cellstrong"), d.p(f["text"], "cell")], [d.p(f["firm"], "cell"), d.p(f["against"], "small")], f["evidence"]] for i, f in enumerate(rows, 1)]
    return [book("Findings and their evidence"), d.table(["", "No.", "Finding", "How firm it is, and what else can explain it", "Evidence"], table, [5 * d.mm, 9 * d.mm, W - 100 * d.mm, 66 * d.mm, 20 * d.mm]) if rows else d.p("No finding of weight. The conclusion names what was not covered.", "note"), d.Spacer(1, 11)]


def _profile(c: dict, kept: dict, p: dict, book, ev) -> list:
    e, b = c["entity"], c["balance"]
    big = lambda m: f"{amount(m['amount'])} {m['asset'][:12]} [{ev.tx(m['tx'])}]" if m else "N/A"  # noqa: E731
    facts = [("Network", c["network_name"]), ("Kind of address", e["contract_type"] or "Wallet"), ("Entity", e["name"] or "Not identified"), ("Attribution", PROOF.get(e["classification"]) or ("Not verified" if e["known"] else "No source")), ("Balance", "Not read" if not b or not b["read"] else f"{amount(b['amount'])} {b['asset']}" + (f" ({usd(b['usd'])})" if b["usd"] is not None else "")), ("Received", usd(p["in_usd"])), ("Sent", usd(p["out_usd"])), ("Net flow", usd(p["net_usd"]) if p["net_usd"] is not None else "N/A"),
             ("Average transfer", usd(p["average_usd"])), ("Largest received", big(p["largest_in"])), ("Largest sent", big(p["largest_out"])), ("Active days", f"{p['active_days']}" + (f", {p['per_day']:g} transfers each" if p["per_day"] else "")), ("Longest pause", f"{count(p['pause'][0], 'day')} from {day(p['pause'][1])}" if p["pause"] else "None seen"), ("Senders / recipients", f"{p['senders']} / {p['recipients']}"), ("Contracts dealt with", str(p["contracts"])),
             ("First in the sample" if not c["sample"]["complete"] else "First activity", day(c["sample"]["from"]) if c["sample"]["from"] else "None"), ("Last activity", day(c["sample"]["to"]) if c["sample"]["to"] else "None")]
    out = [d.block(book("Profile of the address", period(c["sample"])), d.facts2(facts)), d.Spacer(1, 9)]
    x = c["exposure"]
    rows = [[a["asset"], [*([d.p(a["contract"], "monosmall")] if a["contract"] else []), d.p(IDENTITY[a["identity"]], "small")], amount(a["received"]), amount(a["sent"]), d.usd(a["usd"]) if a["usd"] is not None else "no price"] for a in x["assets"][:4]]
    if rows:
        out += [d.block(d.p("Assets that moved", "h3"), d.p(c["reconciliation"]["text"], "cell"), d.Spacer(1, 4), d.table(["Asset", "Contract", "Received", "Sent", "Value"], rows, [24 * d.mm, W - 118 * d.mm, 34 * d.mm, 34 * d.mm, 26 * d.mm], right=(2, 3, 4))), d.Spacer(1, 9)]
    if b and b["read"] and b["largest"]:
        out += [d.block(d.p("Tokens held at screening", "h3"), d.table(["Token", "Amount", "Value"], [[t["asset"], amount(t["amount"]), d.usd(t["usd"])] for t in b["largest"][:4]], [60 * d.mm, 60 * d.mm, W - 120 * d.mm], right=(1, 2)), d.Spacer(1, 3), d.p("Balances of past days were not read.", "small")), d.Spacer(1, 9)]
    return out


def _risk(report: dict, c: dict, col: dict, history: list, book) -> list:
    rows = [[PARTS.get(f["factor"], f["factor"]), f"{f['points']:g}", f["explanation"]] for f in c["factors"]]
    chart = _score(c)[0]
    out = [d.block(book("How the score was made", f"model {c['score_method']}"), *chart._content[1:]), d.Spacer(1, 8)]
    if rows:
        out += [d.table(["Driver", "Points", "What it rests on"], rows, [42 * d.mm, 16 * d.mm, W - 58 * d.mm], right=(1,)), d.Spacer(1, 6)]
    text = [c["firmness"] or "", *(c["minimum_rules"] or [])]
    again = col.get("reassessment")
    if again and again["score"] is not None:
        same = (again["score"], again["band"]) == (c["score"], c["band"])
        text.append(f"With the two-hop evidence collected on {moment(col['collected_at'])} the same model gives {again['score']:g} of 100 ({again['band']})" + (", so the evidence does not change the score." if same else f" instead of {c['score']:g} ({c['band']}). The saved score of the screening stays as it is; this is a later assessment with more evidence."))
    out += [d.p(" ".join(t for t in text if t), "small"), d.Spacer(1, 8)]
    if len(history) > 1:
        out += [d.block(d.p("Score at each of your screenings", "h3"), charts.line(history, W)), d.Spacer(1, 9)]
    else:
        out += [d.p(words.trend(c), "small"), d.Spacer(1, 9)]
    return out


def _exposure(c: dict, kept: dict, people: list, rows: list, book, ev) -> list:
    x = c["exposure"]
    if not x["transfers"]:
        return [d.block(book("Exposure"), d.p(x["basis_note"], "note")), d.Spacer(1, 11)]
    half = W / 2 - 5 * d.mm
    side = lambda key: [{"text": r["entities"][0]["name"] if len(r["entities"]) == 1 and r["level"] == "service" else r["title"], "share": r["share_pct"], "words": r["share_text"], "level": r["level"]} for r in x[key]]  # noqa: E731
    out = [d.block(book("Exposure by direction", period(c["sample"])), charts.distribution(side("incoming"), side("outgoing"), "This wallet"), d.Spacer(1, 2), d.p(x["words"]["both"] + f". {x['basis_note']} A band is as wide as its share.", "small")), d.Spacer(1, 8)]
    table, words_of = [], {(w, r["category"]): r["share_text"] for w, key in (("in", "incoming"), ("out", "outgoing")) for r in x[key]}
    for way, name in (("in", "Incoming"), ("out", "Outgoing")):
        for r in [r for r in rows if r["way"] == way]:
            table.append([d.dot(r["level"]), [d.p(r["title"], "cellstrong"), d.p(name, "small")], words_of.get((r["way"], r["kind"]), percent(r["share_pct"], True)) if r["share_pct"] is not None else "–", [d.p(d.usd(r["usd"]) if r["usd"] is not None else "no price", "cellright"), *[d.p(f"{amount(a['amount'])} {a['asset'][:10]}", "smallright") for a in r["amounts"][:1]]], f"{r['transactions']} / {r['counterparties']}", [d.p(day(r["first"]), "cell"), d.p(f"to {day(r['last'])}", "small")], ev.tx(*r["tx"][:2]) if r["level"] in ("high", "medium") else "–"])
    out += [d.table(["", "Counterparty", "Share", "Value", "Tx / adr.", "First – last", "Evidence"], table, [5 * d.mm, 50 * d.mm, 23 * d.mm, 36 * d.mm, 20 * d.mm, 24 * d.mm, W - 158 * d.mm], right=(2, 3, 4)), d.Spacer(1, 9)]
    sides = []
    for key, way, name, word in (("incoming", "in", "Source of funds", "received"), ("outgoing", "out", "Destination of funds", "sent")):
        names = [[d.dot(r), d.p(r["title"], "cell"), d.p(r["share_text"], "cellright", bold=True)] for r in x[key][:5]] or [["", d.p("No transfer reviewed", "note"), ""]]
        support = advanced.strength(kept, way)
        strong = "; ".join(f"{share_text(share, True, len(support) == 1)} {label.lower()}" for label, share in support)
        sides.append([d.p(name, "h3"), d.grid([[_ring(x, key, 84, word), d.grid(names, [5 * d.mm, half - 58 * d.mm, 21 * d.mm], ("BOTTOMPADDING", (0, 0), (-1, -1), 3))]], [32 * d.mm, half - 32 * d.mm], ("VALIGN", (0, 0), (-1, -1), "MIDDLE")), d.Spacer(1, 4), d.p(f"Support of the names: {strong}." if strong else "", "small")])
    out += [d.block(d.grid([[sides[0], "", sides[1]]], [half, 10 * d.mm, half]), d.p("These are the direct senders and recipients on the blockchain. They do not show where the wealth or the income of a person comes from.", "small")), d.Spacer(1, 9)]
    top = people[:6]
    rest = round(100 - sum(p["share_pct"] for p in top), 2)
    bars = [(p["name"] or f"{p['address'][:10]}…{p['address'][-6:]}", p["share_pct"], percent(p["share_pct"], True), p["level"]) for p in top] + ([(f"{len(people) - 6} others together", rest, percent(rest), "unknown")] if len(people) > 6 and rest > 0 else [])
    parts = [[d.p(str(i), "label"), d.dot(r), d.p(f"{r['title']}  {r['share_text']}", "label")] for i, r in enumerate(x["all"][:7], 1)]
    out += [d.block(d.grid([[d.p("Overall exposure, both directions", "h3"), "", d.p("Concentration: largest counterparties", "h3")], [d.grid([[_ring(x, "all", 104, "in and out"), d.grid(parts, [4 * d.mm, 4.5 * d.mm, half - 48.5 * d.mm], ("BOTTOMPADDING", (0, 0), (-1, -1), 2))]], [40 * d.mm, half - 40 * d.mm]), "", charts.ranking(bars, half)]], [half, 10 * d.mm, half])), d.Spacer(1, 11)]
    return out


def _flow_parts(c: dict, kept: dict, people: list) -> tuple:
    """What the drawing of the direct flow shows: the largest counterparties of each side and every flagged one among the first three."""
    subject = (kept["address"], (c["entity"]["name"] or "No label")[:24], "service")
    way = lambda key, n: sorted([p for p in people if p[n]], key=lambda p: (-(p[key] or 0), -p[n]))  # noqa: E731

    def pick(rows: list, key: str, n: str) -> tuple[list, str | None]:
        flagged = [p for p in rows if p["level"] in ("high", "medium")][:3]
        shown = rows[:5]
        shown += [p for p in flagged if p not in shown]
        rest = [p for p in rows if p not in shown]
        value = sum(p[key] or 0 for p in rest)
        return [{"address": p["address"], "name": p["name"], "title": p["title"], "level": p["level"], "label": _compact(p[key]), "note": count(p[n], "transfer")} for p in shown], (f"{len(rest)} more, {usd(value) if value else 'no price'}" if rest else None)
    (left, more_in), (right, more_out) = pick(way("in_usd", "in"), "in_usd", "in"), pick(way("out_usd", "out"), "out_usd", "out")
    return subject, left, right, (more_in, more_out)


def _compact(value: float | None) -> str:
    return "no price" if value is None else f"${value / 1e6:,.2f}M" if value >= 1e6 else usd(value)


def flow_drawing(report: dict):
    kept = report["advanced"]["sample"]
    return charts.fund_flow(*_flow_parts(report["screening"]["check"], kept, advanced.counterparties(kept)))


def _flow(c: dict, kept: dict, people: list, col: dict, hop: dict, book, ev) -> list:
    subject, left, right, more = _flow_parts(c, kept, people)
    out = []
    if left or right:
        out += [d.block(book("Flow of funds", "direct counterparties by value"), charts.fund_flow(subject, left, right, more), d.p("Full addresses stand in Appendix A. Flagged counterparties are always drawn, whatever their amount.", "small")), d.Spacer(1, 9)]
    else:
        out += [d.block(book("Flow of funds"), d.p("No transfer with another address was available, so there is no flow to draw.", "note")), d.Spacer(1, 9)]
    if hop["hops"]:
        cut = (col["parts"]["trace"]["data"].get("summary") or {}).get("truncated")
        out += [d.block(d.p("Indirect exposure: addresses seen at each distance", "h3"), charts.layers(hop["hops"]), d.Spacer(1, 2), d.p(("The trace met its limits, so paths stay unresolved at the last distance. " if cut else "") + "The same money can pass several distances, so these are counts of addresses and no shares of a whole.", "small")), d.Spacer(1, 8)]
    known = {p["address"] for p in people}
    if hop["flagged"]:
        rows = [[[d.p(f["address"], "monosmall"), d.p("; ".join(x for x in f["labels"] if x) or f["sanctions"], "small")], str(f["hop"]), "In the screening" if f["address"] in known else "New: seen by the trace only"] for f in hop["flagged"][:8]]
        new = sum(f["address"] not in known for f in hop["flagged"])
        text = "The trace reads more of the history than the screening. What it found beyond the screening is new evidence and is not part of the saved score." if new else "All of them were already part of the screening."
        out += [d.p("Flagged addresses seen by the trace", "h3"), d.table(["Address and label", "Hop", "Where it was seen"], rows, [W - 70 * d.mm, 16 * d.mm, 54 * d.mm]), d.Spacer(1, 3), d.p(text, "small"), d.Spacer(1, 8)]
    forensic = (col["parts"].get("forensic") or {}).get("data")
    if forensic:
        out += _paths(c, kept, forensic, col, ev)
    return out


def _paths(c: dict, kept: dict, forensic: dict, col: dict, ev) -> list:
    """Chains of payments to or from a flagged address beyond the direct counterparties, with the most that can have moved along them, and loops back to the wallet."""
    nodes = {n["address"]: n for n in ((col["parts"].get("trace") or {}).get("data") or {"nodes": []})["nodes"]}

    def step(address: str, moved: str = "") -> dict:
        n = nodes.get(address) or {}
        labels = n.get("labels") or []
        level = "high" if n.get("flagged") else "service" if labels else "unknown"
        name = "This wallet" if address == kept["address"] else (labels[0].get("entity") or labels[0].get("label") if labels else "No label")
        return {"address": address, "name": str(name).removeprefix("OFAC SDN: "), "level": "named" if address == kept["address"] else level, "moved": moved}
    out, drawn = [], 0
    for key, title_, in (("source_of_funds", "Possible origin"), ("use_of_funds", "Possible destination")):
        for f in forensic["inverse_exposure"][key]:
            for p in f["paths"][:1]:
                if p["hops"] < 2 or drawn >= 3:
                    continue
                legs = p["legs"]
                txs = [t.get("tx_hash") for leg in legs for t in (leg.get("transactions") or leg.get("transfers") or [])[:1]] if legs and isinstance(legs[0], dict) else []
                most = next((f"at most {amount(a['at_most'])} {a['asset']}" for a in p["amounts"] if a.get("at_most")), "")
                chain = [step(a, most if i == 0 else "") for i, a in enumerate(p["path"])]
                out.append([d.p(f"{title_}: {p['hops']} hops [{ev.tx(*txs[:3])}]", "label"), charts.path(chain), d.Spacer(1, 2)])
                drawn += 1
    loops = forensic["circular_flows"]
    head = d.p("Chains beyond the direct counterparties", "h3")
    text = ["No loop of payments back to this wallet was found in the trace." if not loops["found"] else f"{count(loops['found'], 'loop')} back to this wallet {'was' if loops['found'] == 1 else 'were'} found in the trace. Refunds, loans and trading return funds as well."]
    if not drawn:
        text.insert(0, "The trace found no chain of payments over two or more hops between this wallet and a flagged address.")
    else:
        text.insert(0, "Amounts are upper limits in the sample: funds mix on the way, so a chain shows that value can have moved, not that it did.")
    return [d.block(head, *(out[0] if out else []), *([] if len(out) > 1 else [d.p(" ".join(text), "small")])), *[d.block(*x) for x in out[1:]], *([d.p(" ".join(text), "small")] if len(out) > 1 else []), d.Spacer(1, 11)]


def _activity(c: dict, kept: dict, book, ev) -> list:
    rows = advanced.months(kept)
    if not rows:
        return []
    half = W / 2 - 5 * d.mm
    out = [d.block(book("Activity over time", "per month" + (", value at screening-time prices" if c["exposure"]["basis"] == "value" else ", number of transfers")), charts.months(rows, "usd" if c["exposure"]["basis"] == "value" else "n")), d.Spacer(1, 7),
           d.block(d.grid([[d.p("Transfers by hour of the day (UTC)", "h3"), "", d.p("What it can show", "h3")], [charts.hours(advanced.hours(kept), half), "", d.p("A human day often leaves quiet hours; a service or a program is active around the clock. Hours say nothing about where the holder lives.", "note")]], [half, 10 * d.mm, half])), d.Spacer(1, 8)]
    if c["behaviour"]:
        group = c["cohort"]
        table = [[[d.p(b["title"], "cellstrong"), d.p(b["observed"], "cell"), d.p(f"{day(b['first'])} – {day(b['last'])}" if b["first"] else "", "small")], [d.p(b["why"], "cell"), d.p(f"Or: {b['other_reasons']}", "small")], words.STEP.get(b["id"], ""), f"{b['ordinary_percent']} of 100" if b["ordinary_percent"] is not None else "not measured", ev.tx(*b["transactions"][:2])] for b in c["behaviour"][:6]]
        note = f"Ordinary: {group['wallets']} active {group['network']} wallets from one block, measured on {day(group['measured'])} with rules {group['rules']}. " if group else "How common these patterns are on this network has not been measured. "
        out += [d.p("Patterns in the activity", "h3"), d.table(["Observed", "Why it matters, and what else explains it", "Next step for an analyst", "Ordinary wallets", "Evidence"], table, [50 * d.mm, 52 * d.mm, 34 * d.mm, 20 * d.mm, W - 156 * d.mm]), d.Spacer(1, 3), d.p(note + "The patterns do not tell criminal from ordinary wallets and set no minimum score.", "small"), d.Spacer(1, 11)]
    return out


def _history(c: dict, kept: dict, people: list, book, ev) -> list:
    return [book("Timeline, sanctions and freezes", "each date with its kind"), d.timeline(words.timeline(c, kept, people, ev), day, kinds=True), d.Spacer(1, 7), *_now_and_past(c, d.subheading)]


def _entity(c: dict, kept: dict, col: dict, book, ev) -> list:
    """Who a source says is behind the address, kept apart by the strength of the source, and what links the address with others."""
    labels = kept["labels"]
    rows = [[l.get("label") or l.get("entity"), title_of(str(l.get("category") or "")), PROOF.get(l.get("classification"), "Not verified"), ev.source(l.get("source") or "Source not recorded", l.get("source_url"))] for l in labels[:6]]
    out = [d.block(book("Entity and related addresses"), d.table(["Label on this address", "Kind", "Strength", "Evidence"], rows, [W - 118 * d.mm, 42 * d.mm, 52 * d.mm, 24 * d.mm]) if rows else d.p("No source that AMLPro holds names this address. That is a gap and no finding.", "note")), d.Spacer(1, 8)]
    first = kept.get("first_funder")
    if first:
        who = next((l.get("label") for l in first["labels"] if l.get("label")), "no label")
        out += [d.facts([("First money seen", [d.p(first["address"], "monosmall"), d.p(f"{amount(first['amount'])} {first['asset']} on {day(first['timestamp'])}; {who}. {first['scope'].capitalize()}. Who funded a wallet first does not show who controls it. [{ev.tx(first['tx_hash'])}]", "cell")])], W, 36 * d.mm), d.Spacer(1, 6)]
    ends = kept.get("endpoints") or []
    if ends:
        table = [[d.p(e["address"], "monosmall"), ", ".join(e["exchange"]) or "Exchange", f"{e['withdrawals_to_wallet']} / {e['deposits_from_wallet']}", f"{e['confidence'].capitalize()}: {e['basis'].lower()}"] for e in ends[:5]]
        out += [d.block(d.p("Exchanges that this wallet dealt with", "h3"), d.table(["Address", "Exchange", "Received / sent", "Confidence of the label"], table, [W - 116 * d.mm, 30 * d.mm, 28 * d.mm, 58 * d.mm]), d.Spacer(1, 3), d.p("Only the exchange can say which customer stands behind a transfer.", "small")), d.Spacer(1, 8)]
    related = col["parts"].get("related") or {}
    if related.get("data"):
        members = _members(related["data"], kept["address"])
        note = "Shared inputs or a shared funder are a hint and no proof of one owner; mixing, shared services and custody create false links."
        out += [d.block(d.p("Addresses that may belong together (inference)", "h3"), d.table(["Address", "Why it is linked", "Evidence"], [[d.p(m["address"], "monosmall"), m["why"], ev.tx(*m["tx"][:2])] for m in members[:6]], [W - 92 * d.mm, 68 * d.mm, 24 * d.mm]) if members else d.p("No other address shared an input or a funder with this one in what was read.", "cell"), d.Spacer(1, 3), d.p(note, "small")), d.Spacer(1, 8)]
    records = words.company((col["parts"].get("company") or {}).get("data"))
    if records:
        out += [d.block(d.p(f"Public records on {c['entity']['name']}", "h3"), d.table(["Record", "What it states", "Kind of source"], [[r[0], d.link(r[1], r[3]) if r[3] else r[1], r[2]] for r in records], [34 * d.mm, W - 84 * d.mm, 50 * d.mm]), d.Spacer(1, 3), d.p("These records are about the company and not about the customer who uses the address. A search by name can meet a company of the same name.", "small")), d.Spacer(1, 8)]
    return out


def _members(data: dict, own: str) -> list[dict]:
    """Candidates of the cluster engines: shared inputs on Bitcoin-like networks, a shared funder on EVM networks."""
    out = []
    for r in data.get("candidates") or []:
        if r["address"] != own:
            shared = r.get("shared_input_transaction_count")
            out.append({"address": r["address"], "why": f"Spent together with this address in {count(shared, 'transaction')}" if shared else f"Funded by {count(r.get('shared_funder_count') or 1, 'same account')}", "tx": [e.get("tx_hash") if isinstance(e, dict) else e for e in r.get("evidence") or r.get("transactions") or []][:3]})
    return out


def _assessment(story: list[tuple[str, str]], ends: list[tuple[str, list[str]]], book) -> list:
    """The account of the case, then the conclusion in its fixed parts."""
    out = [book("Account of the case"), *[x for head, text in story for x in (d.p(head, "h3"), d.p(text, "body"), d.Spacer(1, 5))], d.Spacer(1, 4), book("Conclusion and next steps", "automated assessment")]
    rows = [[d.p(name, "cellstrong"), [x for i, t in enumerate(items) for x in (*([d.Spacer(1, 3)] if i else []), d.p(t, "cell"))]] for name, items in ends]
    return [*out, d.table(["Part", "What the evidence shows"], rows, [38 * d.mm, W - 38 * d.mm]), d.Spacer(1, 11)]


# ------------------------------------------------------------------ appendix
def _appendix(kept: dict, people: list, ev, book, edges: dict) -> list:
    worth = lambda v: "no price" if v is None else "under $0.01" if v == 0 else d.usd(v)  # noqa: E731
    out = [d.Spacer(1, 12), d.CondPageBreak(60 * d.mm), book("Counterparties", f"{min(len(people), MAX_PEOPLE)} of {len(people)}, by value", "A")]
    rows = [[d.dot(p["level"]), [d.p(p["address"], "monosmall"), d.p(p["name"] or p["code"] or p["title"], "small")], worth(p["in_usd"]) if p["in"] else "–", worth(p["out_usd"]) if p["out"] else "–", f"{p['in']} / {p['out']}", day(p["last"])] for p in people[:MAX_PEOPLE]]
    out += [d.table(["", "Address", "Received from", "Sent to", "In / out", "Last"], rows, [5 * d.mm, W - 99 * d.mm, 26 * d.mm, 26 * d.mm, 18 * d.mm, 24 * d.mm], right=(2, 3, 4)), d.Spacer(1, 11)]
    every = sorted(kept["moves"], key=lambda m: str(m["time"] or ""), reverse=True)
    moves = [m for m in every if m["usd"] is None or float(m["usd"]) >= 1]
    dust = len(every) - len(moves)
    rows = [[day(m["time"]), "in" if m["way"] == "in" else "out", [d.p(m["tx"] or "–", "tiny"), d.p(m["other"], "tiny")], [d.p(f"{amount(m['amount']) if m['amount'] else 'unknown'} {m['asset'][:14]}", "cellright"), d.p(d.usd(float(m["usd"])) if m["usd"] is not None else "no price", "smallright")]] for m in moves[:MAX_ROWS]]
    left = len(moves) + kept["moves_left_out"] - len(rows)
    out += [book("Transfers", f"{len(rows)} of {len(every) + kept['moves_left_out']}, newest first", "B"), d.table(["Date", "Way", "Transaction, and the other address", "Amount"], rows, [22 * d.mm, 11 * d.mm, W - 75 * d.mm, 42 * d.mm], right=(3,)),
            d.Spacer(1, 3), d.p((f"{count(dust, 'transfer')} under $1, often sent without being asked for, {'is' if dust == 1 else 'are'} left out here. " if dust else "") + (f"{left} further transfers follow. " if left > 0 else "") + "The transaction file (CSV) of this report holds every one.", "small"), d.Spacer(1, 11)]
    return [*out, *_evidence(ev, book, edges, kept["network"])]


def _evidence(ev, book, edges: dict, network: str, letter: str = "C") -> list:
    """The register: each number with its record, the transfer behind it, and the findings that rest on it. ``edges``: transaction -> its transfers."""
    rows = []
    for e in ev.rows:
        moved = (edges.get(e["value"]) or [None])[0] if e["kind"] == "tx" else None
        what = [d.reference(e["value"], tx_page(network, e["value"])) if e["kind"] == "tx" else d.reference(e["value"], e["url"])]
        if moved:
            what.append(d.p(f"{moved['from']} > {moved['to']}", "tiny"))
        worth = [d.p(f"{amount(moved['amount']) if moved['amount'] else 'unknown'} {str(moved['asset'])[:12]}", "cellright"), d.p(d.usd(float(moved["usd"])) if moved["usd"] is not None else "no price", "smallright")] if moved else ""
        rows.append([e["id"], what, moment(moved["time"]) if moved else e["what"] if e["what"] not in ("Source", "Transaction") else "–", worth, [d.p(", ".join(dict.fromkeys(e["findings"])) or "Context", "cell"), d.p(e["firm"], "small")]])
    return [book("Evidence register", "numbers in the text refer to this list", letter), d.table(["No.", "Record, sender and recipient", "Time", "Amount", "Finding"], rows, [10 * d.mm, W - 76 * d.mm, 24 * d.mm, 27 * d.mm, 15 * d.mm], right=(3,)), d.Spacer(1, 3), d.p("Values at screening-time prices. Each reference opens the record in a public explorer or at its source. The same register is in the evidence file (CSV).", "small"), d.Spacer(1, 11)] if rows else []


def register(report: dict) -> list[dict]:
    """The evidence register of a report as plain rows, for its CSV file."""
    _, _, _, ev = (_payment_story if report["screening"]["check"].get("kind") == "transaction" else _wallet_story)(report, {})
    return ev.rows


def _by_tx(report: dict) -> dict[str, list[dict]]:
    from app.intel.advanced_export import _edges
    out: dict[str, list[dict]] = {}
    for e in _edges(report):
        out.setdefault(e["tx"], []).append(e)
    return out


def _wallet_story(report: dict, pages: dict | None) -> tuple[list, str, list, object]:
    s, c, kept, col = report["screening"], report["screening"]["check"], report["advanced"]["sample"], report["advanced"]["collection"]
    book, ev = _Book(pages), words.Evidence()
    people, rows, p = advanced.counterparties(kept), advanced.kinds(kept), advanced.profile(kept)
    hop = advanced.second_hop((col["parts"].get("trace") or {}).get("data"), kept["address"])
    found = words.material(c, kept, ev)
    story = words.account(c, kept, p, people, col, ev)
    subject = s["tx_hash"] if s["kind"] == "deposit" else kept["address"]
    first = _dashboard(report, title(c, s["kind"] if s["kind"] in ("deposit", "withdrawal") else None), subject, _wallet_figures(c, people, hop), f"{story[0][1]} {story[1][1].split(' The largest')[0] if len(story) > 2 else ''}".strip())
    body = [d.PageBreak(), *_findings(c, found, book), *_profile(c, kept, p, book, ev), *_risk(report, c, col, report["advanced"]["scores"], book), *_exposure(c, kept, people, rows, book, ev), *_flow(c, kept, people, col, hop, book, ev), *_activity(c, kept, book, ev), *_history(c, kept, people, book, ev), *_entity(c, kept, col, book, ev),
            *_assessment(story, words.conclusion(c, found, col), book), book("Coverage, method and check"), *_coverage(report, d.subheading), *_closing(report, LIMITS + " Exposure describes the past of the wallet and not the content of a future payment.", d.subheading), *_appendix(kept, people, ev, book, _by_tx(report))]
    return [*first, d.p("Contents", "h3"), book.contents(book.found), *body], subject, book.found, ev


def render(report: dict) -> bytes:
    """Built twice: the first time to learn on which page each section begins, the second time with the contents filled in."""
    c, build = report["screening"]["check"], _payment_story if report["screening"]["check"].get("kind") == "transaction" else _wallet_story
    look = {"product": PRODUCT, "reference": report["report_id"], "made_at": moment(report["generated_at"]), "confidentiality": PRIVATE, "accent": d.BANDS.get(c["band"], d.NO_BAND)}
    pages: dict = {}
    story, subject, *_ = build(report, pages)
    d.document(story, subject=subject, **look)
    story, subject, *_ = build(report, dict(pages))
    return d.document(story, subject=subject, **look)


# ------------------------------------------------------------------ a payment
def _wallet_now(part: dict) -> tuple[str, str]:
    c = ((part or {}).get("data") or {}).get("check")
    return ("Not known", (part or {}).get("reason") or "not read") if not c else ("No score" if c["score"] is None else f"{c['score']:g} {c['band']}", "wallet score at screening")


def _round(value: str, asset: str) -> str:
    """An amount for a drawing. The exact one stands in the tables."""
    n = float(value)
    return f"{n:,.0f} {asset[:5]}" if n >= 100 else f"{amount(value)[:8]} {asset[:5]}"


def _side(subject: tuple, left: dict, right: dict, heads: tuple, most: int = 5) -> object:
    def pick(side: dict) -> tuple[list, str | None]:
        rows = side["rows"]
        shown = rows[:most] + [r for r in rows[most:] if r["level"] == "high"][:2]
        rest = len(rows) - len(shown)
        return [{"address": r["address"], "name": r["name"] and str(r["name"]).removeprefix("OFAC SDN: "), "title": "Unidentified", "level": r["level"], "label": _round(r["amount"], r["asset"]), "note": count(r["transfers"], "transfer")} for r in shown], f"{rest} more" if rest > 0 else None
    (a, ma), (b, mb) = pick(left), pick(right)
    return charts.fund_flow(subject, a, b, (ma, mb), heads)


def _payment_story(report: dict, pages: dict | None) -> tuple[list, str, list, object]:
    s, c, col = report["screening"], report["screening"]["check"], report["advanced"]["collection"]
    book, ev, parts = _Book(pages), words.Evidence(), col["parts"]
    t, moves, known = c["transaction"], c["transfers"], {p["address"]: p for p in c["parties"]}
    one = lambda role: next((p for p in c["parties"] if role in p["roles"]), None)  # noqa: E731
    sender, receiver, main = one("sender"), one("receiver"), next(iter(moves), None)
    before = advanced.around(parts["before"]["data"], sender["address"], main, t["time"], "in") if sender else {"rows": [], "other_assets": 0}
    after = advanced.around(parts["after"]["data"], receiver["address"], main, t["time"], "out") if receiver else {"rows": [], "other_assets": 0}
    own = ev.tx(s["tx_hash"], what="This payment")
    who = lambda p: (p["address"], (p["name"] or p["category"])[:22], "named")  # noqa: E731
    pay = lambda p: {"rows": [{"address": p["address"], "amount": main["amount"] or "0", "asset": main["asset"], "transfers": 1, "name": p["name"] or p["category"], "level": p["level"]}], "other_assets": 0}  # noqa: E731
    beyond = [f for f in advanced.second_hop(parts["after"]["data"], receiver["address"] if receiver else "")["flagged"] if f["hop"] > 1]
    flag = lambda side: sum(r["level"] == "high" for r in side["rows"])  # noqa: E731
    figures = [*[(f["name"], f["value"], f["note"]) for f in c["figures"]], ("Sender today", *_wallet_now(parts["sender"])), ("Receiver today", *_wallet_now(parts["receiver"])),
               ("Before it", f"{len(before['rows'])} senders" if parts["before"]["data"] else "Not known", f"{flag(before)} flagged, same asset"), ("After it", f"{len(after['rows'])} recipients" if parts["after"]["data"] else "Not known", f"{flag(after) + len(beyond)} flagged within two hops")]
    summary = f"{c['lead']['text']} {' '.join(c['unknowns'][1:2])} The score is the one of the payment; the scores of the two wallets today stand beside it and are not added."
    rows = []
    for x in c["signals"]:
        p = known.get(x["address"])
        m = next((m for m in c["sanctions"]["matches"] if m["address"] == x["address"]), None) if x["kind"] == "sanctions" else None
        f = next(iter(p["freezes"]), None) if p and x["kind"] == "party_labels" else None
        proof = ev.source(f"{m['list']}, edition {day(c['sanctions']['list']['published'])}" + (f", entry {m['uid']}" if m["uid"] else ""), m["entry_url"]) if m else ev.source(f"Freeze of {f['token']} on {day(f['frozen_on'])}", f["url"]) if f else ev.source(x["source"])
        rows.append({"level": x["level"], "title": f"{x['title']}: {x['points']} points", "text": x["text"], "firm": "High: official record" if m else "High: event of the issuer's contract" if f else "As its source states", "against": f"{x['effect']}. " + ("The listing of an address does not date the knowledge of the other party." if m else "A later event says nothing about the day of the payment."), "evidence": proof})
        ev.use(proof, len(rows), rows[-1]["firm"])
    first = _dashboard(report, c["title"], s["tx_hash"], figures, summary)
    body = [d.PageBreak(), *_findings(c, rows, book)]
    if main and sender and receiver:
        facts = [("Executed", moment(t["time"]) if t["time"] else "no time was given"), ("Block", str(t["block"]) if t["block"] is not None else "not in a block"), ("Status", c["figures"][1]["value"]), ("Network fee", f"{t['fee']} {t['fee_asset'] or ''}" if t["fee"] is not None else "Not given"), ("Confirmations", str(t["confirmations"]) if t["confirmations"] is not None else "Not given"),
                 ("Asset", f"{main['asset']}, {IDENTITY[main['identity']]}"), ("Amount", f"{amount(main['amount']) if main['amount'] else 'unknown'} {main['asset']}"), ("Value then", usd(main["usd"])), ("Transfers", str(c["transfer_count"])), ("Data source", t["source"] or "Not stated")]
        body += [d.block(book("The payment", own), d.facts2(facts), d.Spacer(1, 6), d.table(["From", "To", "Amount", "Value then"], [[d.p(x["from"] or "not stated", "monosmall"), d.p(x["to"] or "not stated", "monosmall"), f"{amount(x['amount']) if x['amount'] else 'unknown'} {x['asset']}", usd(x["usd"])] for x in moves[:6]], [60 * d.mm, 60 * d.mm, 34 * d.mm, W - 154 * d.mm], right=(3,))), d.Spacer(1, 10)]
    table = [[d.dot(p["level"]), [d.p(p["address"], "monosmall"), d.p(f"{(', '.join(p['roles']) or 'party').capitalize()}. {p['name'] or p['category']}", "cell")], [d.p(x, "cell") for x in p["then"]], [d.p(x, "cell") for x in p["now"]]] for p in c["parties"][:8]]
    body += [d.block(book("The parties, then and now"), d.table(["", "Address", f"On the payment date ({day(t['time'])})", "At screening"], table, [5 * d.mm, 68 * d.mm, 52 * d.mm, W - 125 * d.mm]), d.Spacer(1, 3), d.p("The left column rests on archived list editions and freeze events. An address that was not listed on a day was not cleared on that day.", "small")), d.Spacer(1, 10)]
    if main and sender and receiver:
        for name, part, drawing, side, subject in (("Before the payment", parts["before"], lambda: _side(who(sender), before, pay(receiver), ("Paid the sender before", "Sender", "This payment to")), before, "sender"),
                                                   ("After the payment", parts["after"], lambda: _side(who(receiver), pay(sender), after, ("This payment from", "Receiver", "Paid by the receiver after")), after, "receiver")):
            if not part["data"]:
                body += [d.block(book(name), d.p(f"Not read: {part.get('reason') or 'no data'}", "note")), d.Spacer(1, 10)]
                continue
            text = (f"{count(sum(r['transfers'] for r in side['rows']), 'transfer')} of the same asset with {len(side['rows'])} addresses " + (f"up to the payment time, the largest first; {count(side['other_assets'], 'transfer')} of other assets left out. They can have funded the payment, but funds mix in a wallet and no single receipt is its origin." if subject == "sender" else f"from the payment time on, the largest first; {count(side['other_assets'], 'transfer')} of other assets left out. They can contain the payment, but no single one can be called its destination."))
            body += [d.block(book(name, f"read {part['state'].lower()}ly" if part["state"] == "Partial" else None), drawing() if side["rows"] else d.p("No transfer of the same asset was seen on this side.", "note"), d.Spacer(1, 3), d.p(text, "small")), d.Spacer(1, 10)]
        if beyond:
            body += [d.p("Flagged addresses two hops after the payment", "h3"), d.table(["Address and label", "Hop"], [[[d.p(f["address"], "monosmall"), d.p("; ".join(x for x in f["labels"] if x) or f["sanctions"], "small")], str(f["hop"])] for f in beyond[:8]], [W - 20 * d.mm, 20 * d.mm]), d.Spacer(1, 10)]
    both = [(role, parts[role]["data"]["check"]) for role in ("sender", "receiver") if (parts[role]["data"] or {}).get("check")]
    if both:
        table = [[role.capitalize(), [d.p(w["title"], "cellstrong"), d.p(w["lead"]["title"], "cell")], "No score" if w["score"] is None else f"{w['score']:g} ({w['band']})", "N/A" if w["exposure"]["risky_pct"]["incoming"] is None else flagged_share(w["exposure"], "incoming"), "N/A" if w["exposure"]["risky_pct"]["outgoing"] is None else flagged_share(w["exposure"], "outgoing"), w["figures"][2]["value"]] for role, w in both]
        body += [d.block(book("The two wallets today", f"read {moment(parts['sender']['at'])}"), d.table(["Role", "Result", "Score", "In, flagged", "Out, flagged", "Transactions"], table, [20 * d.mm, W - 118 * d.mm, 28 * d.mm, 22 * d.mm, 24 * d.mm, 24 * d.mm]), d.Spacer(1, 3), d.p("These results describe the wallets today and all of their reviewed activity. They are no part of the score of the payment.", "small")), d.Spacer(1, 10)]
    body += [d.block(book("Dates and the sanctions list"), d.timeline(c["dates"], day)), d.Spacer(1, 7), *_sanctions(c, d.subheading)]
    story = [("Scope", f"This report covers one transaction and its {c['party_count']} parties, the sender's receipts up to it and the receiver's payments from then on, read on {moment(col['collected_at'])}."), ("What stands out", c["lead"]["text"]),
             ("What speaks against a quick conclusion", "The payment is older than what was learned later. Who knew what on its day is not in the data. " + ("The list edition archived for that day did not hold the address." if "did not hold" in c["lead"]["text"] else "")), ("What remains unknown", " ".join(c["unknowns"]))]
    asked = ["What was the payment for, and is there an order, an invoice or a chat that shows it?", "Who controls the address of the other party, and how was this checked at the time?", *(["Which relation existed to the listed party on the day of the payment?"] if c["sanctions"]["matches"] else []), *(["Did the issuer or the platform contact the customer about the freeze?"] if any(p["freezes"] for p in c["parties"]) else [])]
    path = c["next_step"]["escalation"].removeprefix("Analyst path: ")
    out = _assessment(story, words.conclusion(c, [{**r, "title": r["title"].split(":")[0], "against": r["against"].split(". ", 1)[-1]} for r in rows], col, asked, [*c["next_step"]["actions"], f"For an analyst: {path}"]), book)
    body += [*out, book("Coverage, method and check"), *_coverage(report, d.subheading), *_closing(report, LIMITS + " The score covers this payment and its parties. It is no score of their wallets.", d.subheading)]
    listed = [(name, r, e) for name, side in (("before", before), ("after", after)) for r in side["rows"] for e in r["edges"]]
    every, small = len(listed), {"USDT", "USDC"}
    listed = [x for x in listed if x[1]["asset"] not in small or float(x[2]["amount"]) >= 1]
    dust = every - len(listed)
    if listed:
        listed = sorted(listed, key=lambda x: (x[0] == "before", x[2]["time"] if x[0] == "after" else "".join(chr(255 - ord(ch)) for ch in x[2]["time"])))[:MAX_ROWS]      # what is nearest to the payment first
        rows = [[day(e["time"]), name, [d.p(e["tx"], "tiny"), d.p(r["address"], "tiny")], f"{amount(e['amount'])} {r['asset'][:10]}"] for name, r, e in listed]
        body += [d.Spacer(1, 12), d.CondPageBreak(60 * d.mm), book("Transfers around the payment", f"{len(rows)} of {every}, same asset, nearest first", "A"), d.table(["Date", "Side", "Transaction, and the other address", "Amount"], rows, [22 * d.mm, 16 * d.mm, W - 76 * d.mm, 38 * d.mm], right=(3,)), d.Spacer(1, 3), d.p((f"{count(dust, 'transfer')} under 1 dollar, often sent without being asked for, {'is' if dust == 1 else 'are'} left out here. " if dust else "") + "The transaction file (CSV) of this report holds every one.", "small"), d.Spacer(1, 11)]
    body += _evidence(ev, book, _by_tx(report), s["network"], "B" if listed else "A")
    return [*first, d.p("Contents", "h3"), book.contents(book.found), *body], s["tx_hash"], book.found, ev


__all__ = ["flow_drawing", "render"]
