"""The sentences of a screening result (S7.21.14): the main statement, the findings, the reason for the number, the dates and the figures of the first page.

They are built once, when the screening is made, and saved with it. The web page, the PDF and the data files print the same words, so no reader gets
another story than the next one. Every sentence comes from a fixed rule over the parts of the check (wallet_check.py); no text is written by a model.
"""
import re

from app.intel.risk import FREEZE

DONE, PARTIAL, SKIPPED, FAILED, NOT_ASKED, NOT_HERE = "Completed", "Partial", "Skipped", "Failed", "Not requested", "Not available"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
PROOF = {"OFFICIALLY CONFIRMED": "Officially confirmed", "INDEPENDENTLY VERIFIED": "Independently verified", "PUBLICLY REPORTED": "Publicly reported"}
LEVELS = ("high", "medium", "service", "named", "contract", "unknown")


def day(value: str | None) -> str:
    """04 Nov 2025: no reader takes it for another day."""
    text = str(value or "")
    return f"{text[8:10]} {MONTHS[int(text[5:7]) - 1]} {text[:4]}" if re.match(r"\d{4}-(0[1-9]|1[0-2])-\d\d", text) else text or "not known"


def moment(value: str | None) -> str:
    text = str(value or "")
    return f"{day(text)} {text[11:16]} UTC" if len(text) >= 16 and text[10] in "T " else day(text)


def percent(value: float | None, positive: bool = False) -> str:
    """``positive``: something moved, so a share that rounds to nothing is "under 0.01%" and not zero."""
    return "no price" if value is None else "under 0.01%" if value < 0.01 and (positive or value > 0) else "0%" if value == 0 else f"{value:.2f}".rstrip("0").rstrip(".") + "%"


def count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def usd(value: float | None) -> str:
    return "no price" if value is None else f"{'-' if value < 0 else ''}${abs(value):,.2f}" if abs(value) < 1000 else f"{'-' if value < 0 else ''}${abs(value):,.0f}"


def short_source(text: str | None) -> str:
    """The name of a source without its remarks, for the middle of a sentence."""
    return re.sub(r"\s*\(.*\)\s*$", "", str(text or "a source that is not recorded")).strip()[:90]


def _listed_as(m: dict) -> str:
    return f"{'The address was' if m['result'] == 'Listed in the past' else 'The address is'} listed as {m['name'] or 'an entry without a name'}{' under ' + ', '.join(m['programs']) if m['programs'] else ''}."


def since_text(since: dict | None) -> str:
    if not since:
        return "The day on which the address was added is not known to AMLPro."
    return f"In a public archive of the list since {day(since['first'])}" + (f"; not in its edition of {day(since['before'])}." if since["before"] else " or earlier.")


def freeze_sentence(freeze: dict) -> str | None:
    """Event and present state of each coin that is or was frozen, in one short text."""
    out = []
    for t in freeze["tokens"]:
        if t["now"] != "frozen" and not t["frozen_on"]:
            continue
        out.append(f"{t['issuer']} froze {t['token']} at this address on {day(t['frozen_on'])}." if t["frozen_on"] else f"{t['token']} at this address is frozen by {t['issuer']}.")
        if t["released_on"]:
            out.append(f"It was released on {day(t['released_on'])}.")
        out.append({"frozen": f"The {t['token']} contract confirmed the freeze at screening time.", "not_frozen": f"The {t['token']} contract reported no freeze at screening time.", "unknown": "The present state was not read."}[t["now"]])
    return " ".join(out) or None


def findings(check: dict) -> list[dict]:
    """The material findings, the most serious first and each of them once. Built from the parts of this check by fixed rules; no text is written by a model."""
    out, x, named, freeze = [], check["exposure"], check["entity"], check["safety"]["freeze"]
    for m in check["sanctions"]["matches"]:
        out.append({"kind": "sanctions", "level": "high" if m["result"] != "Listed in the past" else "medium", "title": {"Exact match": "Sanctions match", "Possible match": "Possible sanctions match", "Listed in the past": "Formerly on a sanctions list"}[m["result"]], "text": _listed_as(m), "source": m["list"]})
    told = any(m["result"] == "Exact match" for m in check["sanctions"]["matches"])            # the label made from the same list would say it twice
    if text := freeze_sentence(freeze):
        now = freeze["state"] == "frozen"
        out.append({"kind": "freeze", "level": "high" if now or any(t["frozen_on"] and not t["released_on"] and t["now"] == "unknown" for t in freeze["tokens"]) else "medium", "title": "Issuer freeze", "text": text, "source": f"{freeze['coins']} contract"})
    out += [{"kind": "label", "level": w["level"], "title": f"Label: {w['title'].lower()}", "text": f"{w['label'].rstrip('.')}. {PROOF.get(w['classification'], 'Not verified')}.", "source": w["source"]}
            for w in named["warnings"] if not (told and w["category"] == "sanctioned") and not (w["category"] == FREEZE and freeze_sentence(freeze))]
    unit = "value" if x["basis"] == "value" else "transfers"
    for r in x["all"]:
        if r["level"] in ("high", "medium"):
            sides = [f"{side}: {y['share_text']}" for side, key in (("incoming", "incoming"), ("outgoing", "outgoing")) for y in x[key] if y["category"] == r["category"]]
            out.append({"kind": "exposure", "level": r["level"], "title": f"Direct exposure: {r['title'][0].lower() + r['title'][1:]}", "text": f"{count(r['transfers'], 'direct transfer')}, {r['share_text']} of the analysed {unit}" + (f" (USD {r['usd']:,.0f})" if r["usd"] else "") + f"; {', '.join(sides)}.", "source": "Transfers read"})
    if n := check["safety"]["fake_token_count"]:
        out.append({"kind": "tokens", "level": "medium", "title": "Counterfeit token contracts", "text": f"{count(n, 'token')} {'uses' if n == 1 else 'use'} the name of a known asset without coming from its issuer.", "source": "Token contracts"})
    if n := check["safety"]["lookalike_count"]:
        out.append({"kind": "poisoning", "level": "medium", "title": "Address poisoning", "text": f"{n} {'address imitates' if n == 1 else 'addresses imitate'} a genuine counterparty of this wallet.", "source": "Transfers read"})
    if n := len(check["indirect"]):
        out.append({"kind": "indirect", "level": "high", "title": "Indirect exposure", "text": f"{n} flagged {'address' if n == 1 else 'addresses'} within two hops.", "source": "Two-hop check"})
    out += [{"kind": "pattern", "level": "medium", "title": b["title"], "text": b["observed"], "source": "Activity pattern"} for b in check["behaviour"]]
    return sorted(out, key=lambda f: LEVELS.index(f["level"]))


def situation_of(check: dict) -> tuple[str, dict]:
    """The one circumstance that decides the next step, and the names that its sentence needs."""
    freeze, e = check["safety"]["freeze"], check["entity"]
    if any(m["result"] in ("Exact match", "Possible match") for m in check["sanctions"]["matches"]):
        return "match", {}
    held = [t for t in freeze["tokens"] if t["now"] == "frozen" or (t["now"] == "unknown" and t["frozen_on"] and not t["released_on"])]
    if held:
        return "frozen", {"token": " and ".join(t["token"] for t in held), "issuer": " and ".join(dict.fromkeys(t["issuer"] for t in held))}
    if any(f["kind"] in ("sanctions", "label", "exposure", "indirect") for f in check["findings"]) or check["band"] in ("High", "Critical"):
        return "flagged", {}
    if check["score"] is None:
        return "missing", {}
    return ("service", {"name": e["name"], "source": short_source(e["source"])}) if e["known"] and check["own_service"] else ("clear", {})


def lead(check: dict) -> dict:
    """The first thing that a reader must know, in one line and a few sentences. A low number says what it does not cover."""
    x, freeze, e, hops = check["exposure"], check["safety"]["freeze"], check["entity"], check["hops"]
    unit = "value" if x["basis"] == "value" else "transfers"
    if check["sanctions"]["matches"]:
        m = check["sanctions"]["matches"][0]
        rest = freeze_sentence(freeze)
        return {"title": {"Exact match": "Exact match in the", "Possible match": "Possible match in the", "Listed in the past": "Formerly on the"}[m["result"]] + f" {m['list']}", "text": " ".join(t for t in (_listed_as(m), rest) if t)}
    if text := freeze_sentence(freeze):
        held = [t["token"] for t in freeze["tokens"] if t["now"] == "frozen" or t["frozen_on"]]
        return {"title": f"{' and '.join(held)} at this address {'is' if freeze['state'] == 'frozen' else 'was'} frozen", "text": f"{text} This concerns {' and '.join(held)} only. A freeze is a decision of the issuer and no court finding."}
    if e["warnings"]:
        w = e["warnings"][0]
        return {"title": f"This address is labelled: {w['title'].lower()}", "text": f"{w['label'].rstrip('.')}. {PROOF.get(w['classification'], 'Not verified')}. Source: {short_source(w['source'])}."}
    worst = next((r for r in x["all"] if r["level"] in ("high", "medium")), None)
    if worst:
        side = lambda key: next((r["share_text"] for r in x[key] if r["category"] == worst["category"]), "none") if x[key] else "none reviewed"  # noqa: E731
        return {"title": f"{worst['share_text']} of the {unit} is {worst['link']}" if worst["share_pct"] is not None else f"Direct transfers are {worst['link']}", "text": f"Incoming: {side('incoming')}. Outgoing: {side('outgoing')}. {count(worst['transfers'], 'direct transfer')}. Past exposure does not show what a new payment will contain."}
    if check["indirect"]:
        return {"title": "A flagged address lies within two hops", "text": f"A possible chain of payments leads from this address to {len(check['indirect'])} flagged {'address' if len(check['indirect']) == 1 else 'addresses'}. This is no direct exposure."}
    if check["score"] is None:
        why = " ".join(c["detail"] for c in check["checked"] if c["state"] in (FAILED, NOT_HERE, NOT_ASKED) and c["name"] in ("Sanctions list", "Transaction history"))
        return {"title": "Not enough data for a rating", "text": f"{why or 'Too few parts of the model could be assessed.'} This is not a low-risk result."}
    if check["band"] != "Low":
        return {"title": "The activity pattern sets the rating", "text": "No flagged direct exposure appeared in the activity reviewed. The points come from patterns that ordinary wallets show as well."}
    if not x["transfers"]:
        return {"title": "No transfer with another address was found", "text": "There is no activity to judge. The score rests on the lists and labels alone and says nothing about a future payment."}
    share = lambda key: sum(r["share_pct"] or 0 for r in x[key] if r["level"] in ("unknown", "contract"))  # noqa: E731
    title = ("No flagged exposure found; all incoming value is unidentified" if unit == "value" else "No flagged exposure found; all incoming transfers are unidentified") if x["incoming"] and share("incoming") >= 99.995 else f"{percent(round(share('all'), 2), True)} of the {unit} is unidentified" if share("all") >= 10 else "No flagged direct exposure in the activity reviewed"
    beyond = {DONE: "The two-hop check found no flagged address.", PARTIAL: "The two-hop check reached its address limit.", SKIPPED: "The two-hop check was skipped.", FAILED: "The two-hop check failed.", NOT_ASKED: "Only direct transfers were checked."}[hops["state"]]
    return {"title": title, "text": f"No flagged direct exposure appeared in the {'full history' if check['sample']['complete'] else 'sample'}. {beyond} The score applies only to the activity reviewed."}


def why(check: dict) -> dict:
    """Why the number is what it is, beside the exposure that a reader would compare it with."""
    x, r, parts = check["exposure"], check["rating"], {"sanctions": "the sanctions result", "exposure": "flagged counterparties", "behaviour": "activity patterns", "attribution": "the label of the address", "source_reliability": "missing data", "relationships": "flagged relations", "recency": "recent activity"}
    if check["score"] is None:
        return {"title": "Why there is no score", "text": "Too few parts of the model could be assessed. A missing score is no low score."}
    added = [f for f in check["factors"] if f["points"]]
    unit, text = "value" if x["basis"] == "value" else "transfers", []
    if r["minimum"]:
        text.append(f"The parts of the model add up to {r['base']:g} points. The rule for a {r['minimum']['rule']} then sets a minimum of {r['minimum']['points']:g}.")
        if check["sanctions"]["matches"] or check["entity"]["warnings"] or check["safety"]["freeze"]["state"] == "frozen":
            text.append("That finding is about the wallet itself; exposure measures its counterparties" + (f" across {usd(x['total_usd'])} of priced transfers at screening-time prices." if x["total_usd"] else "."))
    elif added and all(f["factor"] == "source_reliability" for f in added):
        text.append(f"The {check['score']:g} {'point comes' if check['score'] == 1 else 'points come'} from missing data, not from a finding.")
    elif added:
        text.append(f"The score adds up the parts of the model. Most points come from {' and '.join(parts.get(f['factor'], f['factor']) for f in added[:2])}.")
    else:
        text.append("No part of the model added points.")
    if x["transfers"] and check["band"] == "Low":
        text.append(f"Label coverage is weighted by {unit} across both directions, so large labelled transfers can hide gaps elsewhere.")
    if x["without_price"]:
        text.append(f"{count(x['without_price'], 'transfer')} without a price {'was' if x['without_price'] == 1 else 'were'} left out of the shares.")
    if check["sample"]["read"] and not check["sample"]["complete"]:
        text.append("Earlier activity was outside this check.")
    if check["hops"]["state"] == SKIPPED:
        text.append("The two-hop check was skipped because a direct finding already decides the rating.")
    share = x["risky_pct"]["all"]
    title = "Why a low score still needs context" if check["band"] == "Low" else f"Why the score is {check['score']:g}" + (f" while flagged exposure is {percent(share)}" if share is not None and r["minimum"] and share < 50 else "")
    return {"title": title, "text": " ".join(text)}


def dates(check: dict, screened_at: str) -> list[dict]:
    """Event dates in their order. Each says whose date it is, so that no later restriction reads as if it had stood earlier."""
    a, out = check["sample"], []
    if a["from"]:
        out.append({"at": a["from"], "level": "service", "text": "First activity" if a["complete"] else "First transfer in the sample; the wallet can be older"})
    for t in check["safety"]["freeze"]["tokens"]:
        out += [{"at": at, "level": level, "text": text, "url": t["frozen_url"] if at == t["frozen_on"] else None} for at, level, text in ((t["frozen_on"], "high", f"{t['issuer']} froze {t['token']} at this address"), (t["released_on"], "service", f"{t['issuer']} released {t['token']} at this address"), (t["destroyed_on"], "high", f"{t['issuer']} destroyed the frozen {t['token']}")) if at]
    for m in check["sanctions"]["matches"][:3]:
        if m["since"]:
            out.append({"at": m["since"]["first"], "level": "high", "text": "First archived OFAC edition with this address" + ("" if m["since"]["before"] else "; it can be older")})
    if a["to"] and a["to"] != a["from"]:
        out.append({"at": a["to"], "level": "service", "text": "Last transfer reviewed"})
    return [*sorted(out, key=lambda e: e["at"]), {"at": screened_at, "level": "named", "text": f"Screened by AMLPro: {check['band'].lower() + ' risk' if check['score'] is not None else 'no rating'}"}]


def p2p(check: dict, network: str, items: list[dict], services: set[str]) -> list[dict]:
    """The questions of a person who trades with the holder of this wallet. Facts that are already in this check; no score is made from them."""
    from app.intel import p2p_indicators
    x, freeze, unit = check["exposure"], check["safety"]["freeze"], "value" if check["exposure"]["basis"] == "value" else "transfers"
    classification, listed = check["sanctions"]["classification"], check["sanctions"]["list"]
    row = lambda question, answer, detail, level="unknown": {"question": question, "answer": answer, "detail": detail, "level": level}  # noqa: E731
    out = [row("On a sanctions list?", "Yes", "Exact match in the official list.", "high") if classification == "Confirmed sanctions address match" else row("On a sanctions list?", "Possible", "Compare the address with the entry.", "medium") if classification == "Potential match" else
           row("On a sanctions list?", "No match", f"Edition of {day(listed['published'])}.") if classification == "No match found" else row("On a sanctions list?", "Formerly", "Removed from the list since.", "medium") if classification == "Historical exposure" else row("On a sanctions list?", "Not known", listed["text"])]
    out.append(row("USDT or USDC frozen here now?", {"frozen": "Yes", "not_frozen": "No"}.get(freeze["state"], "Not known"), freeze["text"], "high" if freeze["state"] == "frozen" else "unknown"))
    unnamed = sum(r["share_pct"] or 0 for r in x["incoming"] if r["level"] in ("unknown", "contract"))
    flagged = [r for r in x["incoming"] if r["level"] in ("high", "medium")]
    incoming = sum(r["transfers"] for r in x["incoming"])
    out.append(row("Flagged money received?", "Not known", "No incoming transfer was reviewed.") if not x["incoming"] else row("Flagged money received?", "Yes", f"{flagged_share(x, 'incoming')} of the incoming {unit}: {', '.join(r['link'] for r in flagged[:3])}.", "high" if any(r["level"] == "high" for r in flagged) else "medium") if flagged else
               row("Flagged money received?", "Not seen", f"{count(incoming, 'incoming transfer')}; {percent(round(unnamed, 2))} of the {unit} is unidentified."))
    seen = next((b for b in check["behaviour"] if b["id"] == "rapid_movement"), None)
    if check["own_service"]:
        return [*out, row("Who would I deal with?", "Not shown", "The label names a service, not its customer. Use the name that the platform verified.")]
    out.append(row("Money passed on within an hour?", "Yes", seen["observed"], "medium") if seen else row("Money passed on within an hour?", "Not seen" if check["behaviour_read"] else "Not known", "In the transfers reviewed." if check["behaviour_read"] else "Not assessed."))
    facts = p2p_indicators.measure(p2p_indicators._rows(network, items), services)
    fits = sum(f["fits"] is True for f in facts["facts"])
    out.append(row("Looks like frequent P2P trading?", f"{fits} of 4 signs", "Shops and exchanges look the same; this is no finding.") if facts["enough"] else row("Looks like frequent P2P trading?", "Not known", f"Fewer than {p2p_indicators.MIN_TRANSFERS} USDT or USDC transfers with people."))
    return [*out, row("Who holds the wallet?", "Not shown", "Compare the verified name on the platform with the bank account.")]


def amount(text) -> str:
    """An exact amount with separators. Digits beyond the sixth decimal are cut here; the data file keeps them all."""
    whole, _, part = str(text).partition(".")
    part = part[:6].rstrip("0")
    return (f"{int(whole):,}" if whole.isdigit() else whole) + (f".{part}" if part else "")


SANCTIONS = {"Confirmed sanctions address match": "Exact match", "Potential match": "Possible match", "Historical exposure": "Formerly listed", "No match found": "No exact match", "Insufficient data": "Not screened"}


def unit_of(x: dict) -> str:
    return "value" if x["basis"] == "value" else "transfers"


def period(sample: dict) -> str:
    return f"{day(sample['from'])} – {day(sample['to'])}, {'full history' if sample['complete'] else 'sample'}" if sample["from"] else "no transfer reviewed"


def title(check: dict, kind: str | None = None) -> str:
    """What was screened and under what name it is known. A service's label does not make the address its customer's, so it is called a label."""
    e = check["entity"]
    return f"{check['network_name']} {kind or ('contract' if e['contract_type'] else 'wallet')}  /  {(e['name'] + (' label' if check['own_service'] else '')) if e['known'] else 'no label'}"


def figures(check: dict) -> list[dict]:
    """The four figures under the next step: was it listed, is it frozen, how much was read, how far did the check go."""
    freeze, a, hops, listed = check["safety"]["freeze"], check["sample"], check["hops"], check["sanctions"]["list"]
    held = [t["token"] for t in freeze["tokens"] if t["now"] == "frozen"]
    edition = f"edition {day(listed['published'])}" if listed["published"] else "edition not dated"
    note = {"recent": edition, "unconfirmed": f"{edition}; newest not confirmed", "stale": f"{edition}; out of date", "none": "no list available"}.get(listed["freshness"], edition)
    row = lambda name, value, text: {"name": name, "value": value, "note": text}  # noqa: E731
    return [row("Sanctions list", SANCTIONS.get(check["sanctions"]["classification"], "Not screened"), f"OFAC SDN, {note}"),
            row("Issuer freeze", {"frozen": f"{' and '.join(held)} frozen", "not_frozen": "Not frozen", "unknown": "Not known", "not_applicable": "N/A"}[freeze["state"]], {"not_applicable": "no issuer contract on this network", "unknown": "contract not read"}.get(freeze["state"], f"{freeze['coins']}, read at screening")),
            row("Reviewed", "Nothing" if not a["read"] else f"All {a['transactions']}" if a["complete"] else f"Latest {a['transactions']}", "the history could not be read" if not a["read"] else f"transactions with {count(a['transfers'], 'transfer')}"),
            row("Two-hop check", hops["state"], hops["note"])]


def sides(x: dict) -> dict:
    """The words above the two bars and the line below them. A service with one name is called by it."""
    name = lambda r: r["entities"][0]["name"] if r["level"] == "service" and len(r["entities"]) == 1 and r["entities"][0]["transfers"] == r["transfers"] else r["link"]  # noqa: E731
    line = lambda rows: ", ".join(f"{r['share_text']} {name(r)}" for r in rows[:4]) + (f", {len(rows) - 4} more" if len(rows) > 4 else "") if rows else "none reviewed"  # noqa: E731
    if not x["transfers"]:
        return {"title": "Direct exposure", "incoming": "none reviewed", "outgoing": "none reviewed", "both": x["basis_note"]}
    unnamed = sum(r["share_pct"] or 0 for r in x["all"] if r["level"] in ("unknown", "contract"))
    return {"title": f"Direct exposure by {'transfer value' if x['basis'] == 'value' else 'number of transfers'}", "incoming": line(x["incoming"]), "outgoing": line(x["outgoing"]),
            "both": f"Both directions: {percent(x['identified_pct'])} identified, {percent(round(unnamed, 2), True) if unnamed else '0%'} unidentified, {flagged_share(x, 'all')} flagged"}


def reconciled(check: dict) -> str:
    """Why the number of transactions, of transfers and of priced transfers differ. A transfer without a price is named, never counted as zero."""
    r, x = check["reconciliation"], check["exposure"]
    left = [f"{n} {text}" for n, text in ((r["no_value_or_copied_name"], "without value or with a copied token name"), (r["not_settled"], "not settled"), (r["not_readable"], "with an unreadable amount or asset"),
                                          (r["no_other_address"], f"that {'names' if r['no_other_address'] == 1 else 'name'} no other address")) if n]
    unpriced = "; ".join(f"{a['asset']}: {amount(a['received'])} in, {amount(a['sent'])} out" for a in r["unpriced_assets"])
    priced = (f": {r['priced']} with a price ({usd(x['total_usd'])} in total)" + (f" and {r['without_price']} without ({unpriced}), which {'is' if r['without_price'] == 1 else 'are'} in no share." if r["without_price"] else ".")) if x["basis"] == "value" else "; no market price was available."
    return f"{count(r['transactions'] or 0, 'transaction')} {'holds' if r['transactions'] == 1 else 'hold'} {count(r['rows'], 'transfer')}. " + (f"Left out: {', '.join(left)}. " if left else "None was left out. ") + f"{r['analysed']} {'was' if r['analysed'] == 1 else 'were'} analysed{priced}"


def party_of(m: dict) -> str:
    return f"{m['name'] or 'Entry without a name'}{' (' + ', '.join(m['programs']) + ')' if m['programs'] else ''}" + (f", OFAC entry {m['uid']}" if m["uid"] else "")


def since_line(m: dict) -> str:
    return since_text(m["since"]) + (f" Listed for {m['currency']}." if m["currency"] else "")


def list_used(listed: dict) -> str:
    return f"Edition {day(listed['published'])}, received {moment(listed['retrieved_at'])}. {listed['text']}" if listed["available"] else listed["text"]


def now_and_past(check: dict) -> list[dict]:
    """List, freeze, money and score: the state at screening beside what came before, so that neither is taken for the other."""
    freeze, x, balance, matches = check["safety"]["freeze"], check["exposure"], check["balance"], check["sanctions"]["matches"][:3]
    rows = [{"title": "OFAC SDN List", "now": [*([f"{m['result']}: {party_of(m)}." for m in matches] or [f"{SANCTIONS.get(check['sanctions']['classification'], 'Not screened')}."]), list_used(check["sanctions"]["list"])],
             "before": [since_line(m) for m in matches] or ["Past editions are searched for a listed address only."], "contract": None, "changed": bool(matches)}]
    for t in freeze["tokens"]:
        rows.append({"title": f"{t['token']} by {t['issuer']}", "now": [{"frozen": "Frozen", "not_frozen": "Not frozen", "unknown": "Not read"}[t["now"]] + (f"; read from the contract at {moment(freeze['read_at'])}." if freeze["read_at"] else ".")], "contract": t["contract"],
                     "before": [f"Freeze event {moment(t['frozen_on'])}." + (f" Released {day(t['released_on'])}." if t["released_on"] else "") + (f" Funds destroyed {day(t['destroyed_on'])}." if t["destroyed_on"] else "") if t["frozen_on"] else "No freeze event known to AMLPro."], "changed": bool(t["frozen_on"]) or t["now"] == "frozen"})
    if not freeze["tokens"]:
        rows.append({"title": "Issuer freeze", "now": [freeze["text"]], "before": ["–"], "contract": None, "changed": False})
    held = "Balance not read." if not balance or not balance["read"] else f"Holds {amount(balance['amount'])} {balance['asset']}" + (f"; about {usd(balance['total_usd'])} with {count(balance['tokens_valued'], 'priced token')}." if balance["tokens_valued"] else f" ({usd(balance['usd'])})." if balance["usd"] is not None else ".")
    return [*rows, {"title": "Money", "now": [held], "before": [f"{flagged_share(x, 'all')} of the transferred {unit_of(x)} was flagged ({period(check['sample'])})." if x["transfers"] else "No transfer reviewed."], "contract": None, "changed": False},
            {"title": "Score", "now": ["No score." if check["score"] is None else f"{check['score']:g} of 100, {check['band']}."], "before": ["No score is made for a past date."], "contract": None, "changed": False}]


def links(matches: list[dict], freezes: list[dict]) -> list[dict]:
    """Official records behind the result. ``freezes``: rows with text and url."""
    return [*[{"text": f"Open OFAC entry {m['uid']}", "url": m["entry_url"]} for m in matches[:2] if m.get("entry_url")], *[f for f in freezes if f["url"]]][:3]


def sources(check: dict, prices: str | None) -> str:
    listed, source = check["sanctions"]["list"], (check.get("sample") or check["transaction"]).get("source")
    return "; ".join(x for x in (f"OFAC SDN edition {day(listed['published'])}, received {day(listed['retrieved_at'])}" if listed["available"] else "no sanctions list available", f"transactions from {source}" if source else None, prices) if x) + "."


def transaction_figures(check: dict) -> list[dict]:
    t = check["transaction"]
    row = lambda name, value, text: {"name": name, "value": value, "note": text}  # noqa: E731
    return [row("Transfer date", day(t["time"]), f"{str(t['time'])[11:16]} UTC" if t["time"] else "no time was given"), row("Status", "Failed" if t["executed"] is False else "Not confirmed" if t["pending"] else "Completed" if t["executed"] else "Not stated", f"block {t['block']}" if t["block"] is not None else "not in a block"),
            row("Network fee", f"{t['fee']} {t['fee_asset'] or ''}".strip() if t["fee"] is not None else "Not given", "paid to the network, not part of the amount"), row("Value then", usd(check["total_usd"]) if check["total_usd"] else "N/A", "no price was available" if not check["total_usd"] else "priced assets only" if check["without_price"] else "market price of that time")]


# ------------------------------------------------------------------ public pages
EXPLORER_ADDRESS = {"bitcoin": "https://mempool.space/address/{}", "ethereum": "https://etherscan.io/address/{}", "tron": "https://tronscan.org/#/address/{}", "bnb-smart-chain": "https://bscscan.com/address/{}", "polygon": "https://polygonscan.com/address/{}",
                    "arbitrum-one": "https://arbiscan.io/address/{}", "optimism": "https://optimistic.etherscan.io/address/{}", "avalanche-c": "https://snowtrace.io/address/{}", "solana": "https://solscan.io/account/{}", "litecoin": "https://litecoinspace.org/address/{}",
                    "bitcoin-cash": "https://blockchair.com/bitcoin-cash/address/{}", "dogecoin": "https://blockchair.com/dogecoin/address/{}", "ton": "https://tonviewer.com/{}"}


def tx_page(network: str, tx: str | None) -> str | None:
    from app.intel.history_export import EXPLORER_TX
    return EXPLORER_TX[network].format(tx) if network in EXPLORER_TX and re.fullmatch(r"[0-9A-Za-z_=/+-]{20,120}", str(tx or "")) else None


def address_page(network: str, address: str | None) -> str | None:
    return EXPLORER_ADDRESS[network].format(address) if network in EXPLORER_ADDRESS and re.fullmatch(r"[0-9A-Za-z:_-]{20,120}", str(address or "")) else None


# ------------------------------------------------------------------ the first page
MATCH, NO_MATCH, PART, NOT_ASSESSED, UNAVAILABLE, NOT_APPLICABLE = "Match identified", "No match in checked sources", "Partial coverage", "Not assessed", "Data unavailable", "Not applicable"
TONE = {MATCH: "high", NO_MATCH: "named", PART: "medium", NOT_ASSESSED: "unknown", UNAVAILABLE: "unknown", NOT_APPLICABLE: "unknown", "Full history reviewed": "named", "Full payment read": "named", "Possible match": "medium", "Formerly listed": "medium"}
FRAUD = ("scam", "ransomware", "hack", "darknet")


def primary(check: dict) -> list[dict]:
    """At most three things that matter most, each with its evidence. Without a finding it says what was not found, what is not identified and what was not read."""
    x, a, e = check["exposure"], check["sample"], check["entity"]
    out = [{"level": f["level"], "title": f["title"], "text": f["text"]} for f in check["findings"] if f["kind"] != "pattern"]
    unnamed = round(sum(r["share_pct"] or 0 for r in x["all"] if r["level"] in ("unknown", "contract")), 2)
    rest = []
    if e["known"] and not e["warnings"] and not check["sanctions"]["matches"]:
        rest.append({"level": "named", "title": f"Label: {e['name']}", "text": f"{PROOF.get(e['classification'], 'Not verified')}. " + ("It names a service and not its customer." if check["own_service"] else "It names a party and not the person who uses the address.")})
    if x["transfers"] and not any(r["level"] in ("high", "medium") for r in x["all"]):
        rest.append({"level": "named", "title": "No flagged direct exposure identified", "text": f"In {'the full history' if a['complete'] else 'the reviewed sample'} of {count(a['transactions'] or 0, 'transaction')}."})
    if not a["read"] or not a["complete"] or check["hops"]["state"] != DONE:
        gaps = [*([] if a["read"] and a["complete"] else ["Earlier activity was not read." if a["read"] else "The transactions were not read."]), *({PARTIAL: ["The two-hop check reached its address limit."], FAILED: ["The two-hop check failed."], NOT_ASKED: ["Only direct transfers were checked."]}.get(check["hops"]["state"], []))]
        rest += [{"level": "medium", "title": "Limited data", "text": " ".join(gaps)}] if gaps else []
    if x["transfers"] and unnamed >= 10:
        rest.append({"level": "unknown", "title": f"{share_text(unnamed, True, unnamed >= 100)} of the {unit_of(x)} is unidentified", "text": "No source names these counterparties."})
    if not x["transfers"] and a["read"]:
        rest.append({"level": "unknown", "title": "No transfer with another address", "text": "There is no activity to judge."})
    rest += [{"level": f["level"], "title": f["title"], "text": f["text"]} for f in check["findings"] if f["kind"] == "pattern"]
    return [*out, *rest][:3]


def identity(check: dict) -> list[dict]:
    """Who the address is said to be and how well that is supported. A label never proves who owns a wallet."""
    e = check["entity"]
    return [{"name": n, "value": v} for n, v in (("Network", check["network_name"]), ("Entity", e["name"] if e["known"] else "Not identified"), ("Category", e["category"] or "None"), ("Attribution", PROOF.get(e["classification"]) or ("Not verified" if e["known"] else "No source")), ("Purpose", check["purpose_title"]))]


def holdings(check: dict) -> list[dict]:
    """What the address holds and how far the reading went, beside the figures of the first page."""
    b, x = check["balance"], check["exposure"]
    row = lambda name, text: {"name": name, "text": text}  # noqa: E731
    out = [row("Native balance", "Not read." if not b or not b["read"] else f"{amount(b['amount'])} {b['asset']}" + (f" ({usd(b['usd'])})" if b["usd"] is not None else ", no price"))]
    if b and b["read"]:
        out.append(row("Token balances", ", ".join(f"{amount(t['amount'])} {t['asset']} ({usd(t['usd'])})" for t in b["largest"][:3]) + (f", {b['tokens'] - len(b['largest'][:3])} more without a price or smaller" if b["tokens"] > len(b["largest"][:3]) else "") if b["largest"] else f"{count(b['tokens'], 'token')}, none with a price" if b["tokens"] else "None found."))
    return [*out, row("Counterparties", f"{x['counterparties']} different {'address' if x['counterparties'] == 1 else 'addresses'}"), row("Values", x["basis_note"].split(" A transfer without")[0] if not x["without_price"] else x["basis_note"].split(" " + count(x["without_price"], "transfer"))[0])]


def _list_status(part: dict) -> tuple[str, str]:
    """An absent match in a list that is out of date is no result."""
    listed = part["list"]
    status = {"Confirmed sanctions address match": MATCH, "Potential match": "Possible match", "Historical exposure": "Formerly listed", "No match found": PART if listed["freshness"] in ("stale", "undated") else NO_MATCH}.get(part["classification"], UNAVAILABLE)
    return status, (f"OFAC edition {day(listed['published'])}" + {"unconfirmed": "; newest not confirmed", "stale": "; out of date", "undated": "; not dated"}.get(listed["freshness"], "")) if listed["available"] else listed["text"]


def statuses(check: dict) -> list[dict]:
    """Six checks in the same few words. A check that was cut short, skipped or failed never looks like a clean one."""
    x, a, freeze, hops = check["exposure"], check["sample"], check["safety"]["freeze"], check["hops"]
    row = lambda name, status, detail: {"name": name, "status": status, "tone": TONE[status], "detail": detail}  # noqa: E731
    seen = NOT_ASSESSED if not a.get("asked", True) else UNAVAILABLE if not a["read"] else None
    fraud = [w for w in check["entity"]["warnings"] if w["category"] in FRAUD] or [r for r in x["all"] if r["category"] in FRAUD]
    flagged = [r for r in x["all"] if r["level"] in ("high", "medium")]
    reviewed = "the full history" if a["complete"] else f"the latest {count(a['transactions'] or 0, 'transaction')}"
    return [row("Sanctions screening", *_list_status(check["sanctions"])),
            row("Issuer freeze", {"frozen": MATCH, "not_frozen": NO_MATCH, "not_applicable": NOT_APPLICABLE}.get(freeze["state"], UNAVAILABLE if freeze.get("asked") else NOT_ASSESSED), {"frozen": f"{' and '.join(t['token'] for t in freeze['tokens'] if t['now'] == 'frozen')} frozen at screening", "not_frozen": f"{freeze['coins']} contract read", "not_applicable": "no issuer contract here"}.get(freeze["state"], "contract not read")),
            row("Scam and fraud intelligence", MATCH if fraud else seen or (NO_MATCH if a["complete"] else PART), "label on this address" if fraud and check["entity"]["warnings"] and fraud[0] in check["entity"]["warnings"] else "flagged counterparty" if fraud else f"none in {reviewed}" if not seen else "transactions not read"),
            row("Direct exposure", MATCH if flagged else seen or (NO_MATCH if a["complete"] else PART), f"{flagged_share(x, 'all')} of the {unit_of(x)} flagged" if flagged else f"none in {reviewed}" if not seen else "transactions not read"),
            row("Indirect exposure", MATCH if check["indirect"] else {DONE: NO_MATCH, PARTIAL: PART, FAILED: UNAVAILABLE}.get(hops["state"], NOT_ASSESSED), hops["note"] if hops["state"] != DONE else f"two hops, {hops['note']}"),
            row("Data coverage", seen or ("Full history reviewed" if a["complete"] else PART), f"{count(a['transactions'] or 0, 'transaction')}, {count(x['transfers'], 'transfer')}" if a["read"] else "transactions not read")]


def share_text(value: float | None, positive: bool = False, alone: bool = True) -> str:
    """``alone``: nothing else has a part of the whole. Otherwise a share that rounds to 100% is "over 99.99%", because 100% plus something is no sum."""
    return "over 99.99%" if value is not None and value >= 100 and not alone else percent(value, positive)


def flagged_share(x: dict, side: str) -> str:
    """The flagged part of one side, in the words of its table: over 99.99% when something else has a part as well."""
    bad = sum(r["level"] in ("high", "medium") for r in x[side])
    return "N/A" if x["risky_pct"][side] is None else share_text(x["risky_pct"][side], bad > 0, bad == len(x[side]))


def cards(check: dict) -> list[dict]:
    """Eight figures about the wallet. Sums belong to what was reviewed and say so; an unknown figure is "N/A" and never zero."""
    x, a, b = check["exposure"], check["sample"], check["balance"]
    scope, value = "full history" if a["complete"] else "reviewed sample", lambda key: usd(sum(r["usd"] or 0 for r in x[key])) if x["basis"] == "value" and x[key] else "N/A" if not x[key] and not a["read"] else "$0" if not x[key] else "no price"  # noqa: E731
    row = lambda name, text, note: {"name": name, "value": text, "note": note}  # noqa: E731
    dust = lambda usd_, pct, hit: ("N/A", "no transfer reviewed") if pct is None else (share_text(pct, hit, True), usd(usd_) if x["basis"] == "value" else "by number of transfers")  # noqa: E731
    flagged, unknown = [r for r in x["all"] if r["level"] in ("high", "medium")], [r for r in x["all"] if r["level"] in ("unknown", "contract")]
    f, u = (flagged_share(x, "all"), dust(sum(r["usd"] or 0 for r in flagged), x["risky_pct"]["all"], bool(flagged))[1]), dust(sum(r["usd"] or 0 for r in unknown), round(sum(r["share_pct"] or 0 for r in unknown), 2) if x["transfers"] else None, bool(unknown))
    held = ("N/A", "not read") if not b or not b["read"] else (usd(b["total_usd"]), f"{amount(b['amount'])} {b['asset']}" + (f" and {count(b['tokens_valued'], 'token')}" if b["tokens_valued"] else "")) if b["total_usd"] is not None else (f"{amount(b['amount'])} {b['asset']}", "no price")
    return [row("Balance now", *held), row("Received", value("incoming"), scope), row("Sent", value("outgoing"), scope), row("Transactions", str(a["transactions"]) if a["read"] else "N/A", "all of them" if a["complete"] else "the newest ones" if a["read"] else "not read"),
            row("Flagged exposure", *f), row("Unidentified", *u), row("First activity" if a["complete"] else "First in the sample", day(a["from"]) if a["from"] else "N/A", "observed" if a["complete"] else "the wallet can be older"), row("Last activity", day(a["to"]) if a["to"] else "N/A", "observed")]


def explained(check: dict) -> list[str]:
    """The result in plain words, without the workings of the model: what raised it, what the exposure means beside it, and what was not seen."""
    x, r, out = check["exposure"], check["rating"], []
    share = flagged_share(x, "all") if x["risky_pct"]["all"] is not None else None
    if check["score"] is None:
        return ["Too little could be checked for a score. A missing score is no low score."]
    if r["minimum"]:
        out.append(f"The score is high because of one finding about this wallet itself: {r['minimum']['rule']}. Such a finding decides the result, whatever the share of flagged transfers is." + (f" Here {share} of the {unit_of(x)} involved flagged counterparties." if share else ""))
    elif check["band"] == "Low":
        out.append("A low score means that little was found in what was checked. It is no proof that the wallet is safe." + (" It rests on a part of the history only." if check["sample"]["read"] and not check["sample"]["complete"] else ""))
    else:
        added = {"sanctions": "the sanctions result", "exposure": "flagged counterparties", "behaviour": "patterns in the activity", "attribution": "the label of the address", "source_reliability": "missing data", "relationships": "relations with flagged addresses", "recency": "recent activity"}
        parts = [added.get(f["factor"], f["factor"]) for f in check["factors"] if f["points"]][:2]
        out.append(f"The score comes mainly from {' and '.join(parts)}." if parts else "No single finding stands out.")
    unnamed = round(sum(q["share_pct"] or 0 for q in x["all"] if q["level"] in ("unknown", "contract")), 2)
    if x["transfers"] and unnamed:
        out.append(f"{share_text(unnamed, True, unnamed >= 100)} of the {unit_of(x)} involved counterparties that no source identifies. Unidentified is a gap: it is no sign of low risk and no sign of crime.")
    if x["transfers"]:
        out.append("The score is no percentage of illicit funds and no probability of a crime. Exposure describes the past of the wallet and not what a new payment will contain.")
    return out


def coverage_lines(check: dict) -> list[dict]:
    """What was looked at, apart from how much of it is identified: the two are different questions."""
    x, a, r = check["exposure"], check["sample"], check["reconciliation"]
    row = lambda name, text: {"name": name, "text": text}  # noqa: E731
    return [row("History", "Not read." if not a["read"] else f"{'Full history' if a['complete'] else 'The newest part only'}: {count(a['transactions'] or 0, 'transaction')}, {day(a['from'])} to {day(a['to'])}." if a["from"] else "No transaction found."), row("Transfers", f"{count(r['rows'], 'transfer')} read, {r['analysed']} analysed" + (f"; {r['without_price']} without a reliable price {'is' if r['without_price'] == 1 else 'are'} in no share." if x["basis"] == "value" and r["without_price"] else ".") if a["read"] else "None."),
            row("Identified", "No transfer reviewed." if not x["transfers"] else f"{share_text(x['identified_pct'], bool(x['identified_pct']), False if x['identified_pct'] < 100 else True)} of the {unit_of(x)} involved a counterparty that a source names."), row("Indirect exposure", check["hops"]["text"]), *[row("Sanctions list", list_used(check["sanctions"]["list"]))]]


def evidence(check: dict, network: str) -> list[dict]:
    """The records behind the result: official entry, freeze, and the transactions of each flagged finding."""
    out = [{"what": f"{m['result']}: {party_of(m)}", "ref": f"{m['list']}, edition {day(check['sanctions']['list']['published'])}", "date": f"listed by {day(m['since']['first'])}" if m["since"] and m["since"]["before"] else "day of listing not known", "url": m["entry_url"] or m["url"], "strength": "Official record"} for m in check["sanctions"]["matches"][:3]]
    for t in (check.get("safety") or {"freeze": {"tokens": []}})["freeze"]["tokens"]:
        if t["frozen_tx"]:
            out.append({"what": f"{t['issuer']} froze {t['token']}", "ref": t["frozen_tx"], "date": moment(t["frozen_on"]), "url": t["frozen_url"], "strength": "Event of the issuer's contract"})
        elif t["now"] == "frozen":
            out.append({"what": f"{t['token']} frozen at screening", "ref": t["contract"] or "issuer contract", "date": moment(check["safety"]["freeze"]["read_at"]), "url": None, "strength": "State read from the contract"})
    for r in check["exposure"]["all"]:
        if r["level"] in ("high", "medium"):
            out += [{"what": r["title"], "ref": tx, "date": moment(r["transaction_times"].get(tx)), "url": tx_page(network, tx), "strength": "Transfer on the blockchain; the label is as its source states"} for tx in r["transactions"][:1 if len(out) > 3 or check["purpose"].startswith("p2p") else 2]]
    return out[:8]


# ------------------------------------------------------------------ the first page of a payment
def transaction_primary(check: dict) -> list[dict]:
    out = [{"level": f["level"], "title": f["title"], "text": f["text"]} for f in check["findings"]]
    if not check["signals"]:
        out.append({"level": "named" if check["score"] is not None else "unknown", "title": "No flagged party identified" if check["score"] is not None else "The parties could not be judged", "text": f"{count(check['party_count'], 'address').replace('addresss', 'addresses')} compared with the list, the labels and reported incidents." if check["score"] is not None else check["lead"]["text"]})
    if len(out) < 3:
        out.append({"level": "unknown", "title": "Origin and destination not traced", "text": "Where the funds came from and where they went later is not part of this check."})
    if check["lead"].get("then") and out:
        out[0] = {**out[0], "text": f"{out[0]['text']} {check['lead']['then']}"}
    return out[:3]


def transaction_identity(check: dict) -> list[dict]:
    t = check["transaction"]
    return [{"name": n, "value": v} for n, v in (("Network", check["network_name"]), ("Status", "Failed" if t["executed"] is False else "Not confirmed" if t["pending"] else "Confirmed" if t["executed"] else "Not stated"), ("Block", str(t["block"]) if t["block"] is not None else "None"), ("Time", moment(t["time"]) if t["time"] else "Not given"), ("Purpose", check["purpose_title"]))]


def transaction_cards(check: dict) -> list[dict]:
    """The payment in eight figures. What is said of a party is a finding about its address and no score of its wallet, which was not read."""
    t, main = check["transaction"], next(iter(check["transfers"]), None)
    row = lambda name, text, note: {"name": name, "value": text, "note": note}  # noqa: E731

    def party(role: str) -> tuple[str, str]:
        rows = [p for p in check["parties"] if role in p["roles"]]
        flagged = [p for p in rows if p["level"] in ("high", "medium")]
        return ("Not stated", "no address given") if not rows else ("Flagged", (flagged[0]["name"] or flagged[0]["category"])[:40]) if flagged else ("No finding", (rows[0]["name"] or "no label")[:40])
    signal = check["signals"][0]["title"] if check["signals"] else "no signal found"
    return [row("Amount", f"{amount(main['amount'])} {main['asset']}"[:26] if main and main["amount"] else "None" if not main else "Unknown", f"{check['transfer_count'] - 1} more in this transaction" if check["transfer_count"] > 1 else "the only transfer" if main else "no value moved"),
            row("Value then", usd(check["total_usd"]) if check["total_usd"] else "N/A", "no price was available" if not check["total_usd"] else "priced assets only" if check["without_price"] else "price at payment time"), row("Network fee", f"{amount(t['fee'])} {t['fee_asset'] or ''}".strip() if t["fee"] is not None else "Not given", "not part of the amount"),
            row("Confirmations", str(t["confirmations"]) if t["confirmations"] is not None else "Not given" if t["block"] is None else "In a block", "at screening"), row("Sender", *party("sender")), row("Receiver", *party("receiver")), row("This payment", "No score" if check["score"] is None else check["band"], signal.lower() if check["signals"] else signal),
            row("Parties checked", str(check["party_count"]), f"{check['flagged_parties']} flagged")]


def transaction_statuses(check: dict) -> list[dict]:
    frozen = [f for p in check["parties"] for f in p["freezes"]]
    row = lambda name, status, detail: {"name": name, "status": status, "tone": TONE[status], "detail": detail}  # noqa: E731
    fraud, whole = [s for s in check["signals"] if s["kind"] in ("documented_incident", "incident_reports") or (s["kind"] == "party_labels" and "freeze" not in s["text"] and "froze" not in s["text"])], check["rating"]["state"] == "complete"
    return [row("Sanctions screening", *_list_status(check["sanctions"])),
            row("Issuer freeze", MATCH if frozen else NO_MATCH if check["freeze_known"] else NOT_APPLICABLE, f"{frozen[0]['token']} freeze of a party on {day(frozen[0]['frozen_on'])}" if frozen else "freeze events of the issuers" if check["freeze_known"] else "no issuer events for this network"),
            row("Scam and fraud intelligence", MATCH if fraud else NO_MATCH if whole else PART, "label or report on this payment" if fraud else "labels and reported incidents"),
            row("Direct parties", MATCH if check["flagged_parties"] else NO_MATCH if whole else PART, f"{check['flagged_parties']} of {check['party_count']} flagged"), row("Indirect exposure", NOT_ASSESSED, "not traced in this check"), row("Data coverage", "Full payment read" if whole else PART if check["score"] is not None else UNAVAILABLE, f"{count(check['transfer_count'], 'transfer')}, {check['party_count']} parties")]


def transaction_evidence(check: dict, network: str, tx_hash: str) -> list[dict]:
    t = check["transaction"]
    out = [{"what": "The payment", "ref": tx_hash, "date": moment(t["time"]) if t["time"] else "not in a block", "url": tx_page(network, tx_hash), "strength": "Blockchain record"}]
    out += [{"what": f"{m['result']}: {party_of(m)}", "ref": f"{m['list']}, edition {day(check['sanctions']['list']['published'])}", "date": f"listed by {day(m['since']['first'])}" if m["since"] and m["since"]["before"] else "day of listing not known", "url": m["entry_url"] or m["url"], "strength": "Official record"} for m in check["sanctions"]["matches"][:4]]
    out += [{"what": f"{f['issuer']} froze {f['token']}", "ref": f["url"].rsplit("/", 1)[-1], "date": moment(f["frozen_on"]), "url": f["url"], "strength": "Event of the issuer's contract"} for p in check["parties"] for f in p["freezes"]]
    return out[:10]
