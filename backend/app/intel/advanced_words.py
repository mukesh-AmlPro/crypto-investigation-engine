"""The sentences of the Advanced report: the account of the case, the evidence behind each finding, what speaks against it, and the questions to ask.

Fixed rules over the saved sample and the collection, no model. Each sentence of weight carries the number of its evidence. A pattern is described as a
pattern; who owns a wallet, why somebody paid and whether a crime took place are never stated.
"""
import re

from app.intel import listing_dates
from app.intel.check_words import PARTIAL, PROOF, amount, count, day, moment, share_text, short_source, usd

CERTAIN = {"sanctions": "High: official record", "freeze": "High: contract of the issuer", "label": None, "exposure": None, "indirect": "Low: a possible chain, no proof of flow", "pattern": "Low: a pattern only", "tokens": "Medium: contract address compared", "poisoning": "Medium: address compared"}
PROOF_LEVEL = {"OFFICIALLY CONFIRMED": "High: officially confirmed label", "INDEPENDENTLY VERIFIED": "Medium: independently verified label", "PUBLICLY REPORTED": "Low: publicly reported label"}
AGAINST = {"sanctions": "The list names an address, not the person who uses it today.", "freeze": "Issuers also freeze on request and by mistake; the reason is not public.", "label": "A label can be out of date or cover only one use of the address.",
           "exposure": "Receiving from or paying a flagged address can happen without knowledge of it.", "indirect": "Funds of many people mix on the way; the amount is an upper limit.", "tokens": "Anybody can send such a token without the consent of the wallet.", "poisoning": "The wallet is the target of this, not its author."}
STEP = {"rapid_movement": "Compare the amounts and the recipients of the quick payments.", "splitting": "List the recipients and look for a shared later destination.", "consolidation": "Ask who the senders are and what they paid for.", "peel_chain_like": "Follow the large remainder to its next stop.",
        "dormant_activation": "Ask what changed after the pause and who held the keys.", "unusual_frequency": "Check whether a service or a program runs the wallet.", "repeated_counterparty": "Identify the recurring counterparties first.", "high_volume": "Ask for the reason of the outsized payments.", "possible_layering": "Trace both branches to an identified service."}


class Evidence:
    """Numbers the references in the order in which the report uses them. The same transaction keeps its number."""

    def __init__(self):
        self.rows: list[dict] = []
        self._known: dict[tuple, int] = {}

    def tx(self, *hashes, what: str = "Transaction") -> str:
        return self._add([("tx", h, what, None) for h in hashes if h])

    def source(self, text: str, url: str | None = None) -> str:
        return self._add([("source", text, "Source", url)])

    def restart(self) -> "Evidence":
        """For another layout of the same report: every number stays what it was, and only what this layout names is listed in it."""
        for row in self.rows:
            row.update(seen=False, findings=[])
        return self

    def use(self, numbers: str, finding: int, firm: str | None) -> None:
        """Notes which finding rests on these numbers, and how firm it is."""
        for n in re.findall(r"E(\d+)", numbers):
            row = self.rows[int(n) - 1]
            row["findings"].append(f"F{finding}")
            row["firm"] = row["firm"] or (firm or "").split(":")[0]

    def _add(self, items: list[tuple]) -> str:
        numbers = []
        for kind, value, what, url in items:
            key = (kind, value)
            if key not in self._known:
                self.rows.append({"id": f"E{len(self.rows) + 1}", "kind": kind, "value": value, "what": what, "url": url, "findings": [], "firm": "", "seen": True})
                self._known[key] = len(self.rows)
            self.rows[self._known[key] - 1]["seen"] = True
            numbers.append(f"E{self._known[key]}")
        return ", ".join(numbers) or "–"


def material(c: dict, kept: dict, ev: Evidence) -> list[dict]:
    """Every finding once, with its evidence, how firm it is and what else can explain it."""
    rows = []
    for f in c["findings"]:
        firm, against, proof = CERTAIN.get(f["kind"]), AGAINST.get(f["kind"], ""), "–"
        if f["kind"] == "sanctions":
            m = next((m for m in c["sanctions"]["matches"]), None)
            proof = ev.source(f"{m['list']}, edition {day(c['sanctions']['list']['published'])}" + (f", entry {m['uid']}" if m["uid"] else ""), m["entry_url"]) if m else "–"
        elif f["kind"] == "freeze":
            t = next((t for t in c["safety"]["freeze"]["tokens"] if t["frozen_tx"] or t["now"] == "frozen"), None)
            proof = ev.tx(t["frozen_tx"], what=f"{t['issuer']} freezes {t['token']}") if t and t["frozen_tx"] else ev.source(f["source"])
        elif f["kind"] == "label":
            w = next((w for w in c["entity"]["warnings"] if f["text"].startswith(w["label"].rstrip("."))), {})
            firm, proof = PROOF_LEVEL.get(w.get("classification"), "Low: label not verified"), ev.source(f["source"] or "Source not recorded")
        elif f["kind"] == "exposure":
            r = next((r for r in c["exposure"]["all"] if f["title"].endswith(r["title"][0].lower() + r["title"][1:])), None)
            if r:
                labels = [l for m in kept["moves"] if m["kind"] == r["category"] for l in (kept["known"].get(m["other"]) or {}).get("labels", [])]
                best = next((p for p in PROOF_LEVEL if any(l.get("classification") == p for l in labels)), None)
                firm = "High: official record of the counterparty" if r["category"] == "sanctioned" else PROOF_LEVEL.get(best, "Low: label not verified")
                proof = ev.tx(*r["transactions"][:3])
        elif f["kind"] == "pattern":
            b = next((b for b in c["behaviour"] if b["title"] == f["title"]), None)
            against, proof = (b["other_reasons"], ev.tx(*b["transactions"][:2])) if b else ("", "–")
        rows.append({**f, "firm": firm or "Not rated", "against": against, "evidence": proof})
        ev.use(proof, len(rows), firm)
    return rows


def account(c: dict, kept: dict, p: dict, people: list[dict], col: dict, ev: Evidence) -> list[tuple[str, str]]:
    """The account of the case in a few paragraphs: what was examined, how the money moved, what stands out, what speaks against it, what is missing."""
    a, x, e = c["sample"], c["exposure"], c["entity"]
    out = [("Scope", f"This report covers one {c['network_name']} address. {count(a['transactions'] or 0, 'transaction')} with {count(x['transfers'], 'transfer')} between {day(a['from'])} and {day(a['to'])} were examined, " + ("which is its full history." if a["complete"] else "the newest part of its history.") +
            (f" The address carries the label {e['name']} ({(PROOF.get(e['classification']) or 'not verified').lower()})." if e["known"] else " No source names the address."))] if a["from"] else [("Scope", f"This report covers one {c['network_name']} address. No transfer with another address was available.")]
    if x["transfers"]:
        ins, outs = [q for q in people if q["in"]], [q for q in people if q["out"]]
        total = f"{usd(p['in_usd'])} came in from {count(p['senders'], 'address').replace('addresss', 'addresses')} and {usd(p['out_usd'])} went out to {count(p['recipients'], 'address').replace('addresss', 'addresses')}, valued at screening-time prices. " if x["basis"] == "value" else f"{sum(q['in'] for q in people)} transfers came in and {sum(q['out'] for q in people)} went out; no market price was available. "
        lines = [total]
        for rows, way, key in ((ins, "sender", "in_usd"), (outs, "recipient", "out_usd")):
            best = max(rows, key=lambda q: q[key] or 0, default=None)
            whole = p["in_usd"] if way == "sender" else p["out_usd"]
            if best and best[key] and whole:
                who = best["name"] or ("an unidentified address" if best["level"] in ("unknown", "contract") else f"an address marked \"{best['title'].lower()}\"")
                lines.append(f"The largest {way} is {who} ({best['address'][:8]}…{best['address'][-6:]}) with {share_text(round(100 * best[key] / whole, 2), True, len(rows) == 1)} of the value [{ev.tx(*best['tx'][:1])}]. ")
        if p["largest"]:
            m = p["largest"]
            lines.append(f"The largest single transfer was {amount(m['amount'])} {m['asset']} on {day(m['time'])} [{ev.tx(m['tx'])}].")
        out.append(("How the money moved", "".join(lines)))
    serious = [f for f in c["findings"] if f["level"] == "high"]
    out.append(("What stands out", " ".join(f["text"] for f in serious[:3]) if serious else "No flagged direct exposure, list match or freeze was found in what was examined." + (f" {count(len(c['behaviour']), 'activity pattern')} fired; ordinary wallets show them as well." if c["behaviour"] else "")))
    trace = col["parts"].get("trace") or {}
    if trace.get("data"):
        s = trace["data"]["summary"]
        beyond = [n for n in trace["data"]["nodes"] if n.get("flagged") and n["hop"] > 1]
        out.append(("Beyond the direct counterparties", f"A trace over two hops saw {s['addresses']} addresses and {s['transfers']} transfers. " + (f"{count(len(beyond), 'flagged address').replace('addresss', 'addresses')} lie at the second hop; the possible chains are drawn under \"Flow of funds\"." if beyond else "No flagged address was seen at the second hop.") + (" The trace stopped at its limits, so paths beyond it are unknown." if s["truncated"] else "")))
    unnamed = sum(r["share_pct"] or 0 for r in x["all"] if r["level"] in ("unknown", "contract"))
    speak = []
    if x["transfers"] and unnamed:
        speak.append(f"{share_text(round(unnamed, 2), True, all(r["level"] in ("unknown", "contract") for r in x["all"]))} of the {'value' if x['basis'] == 'value' else 'transfers'} concerns counterparties without a label. That is a gap and no finding in either direction.")
    if serious:
        speak.append("A flagged counterparty does not show that the holder of this wallet knew of it, and a freeze or a listing of a later date says nothing about an earlier payment.")
    if c["own_service"]:
        speak.append("A service moves money for many customers, so exposure of its wallet describes the service and none of its customers.")
    out.append(("What speaks against a quick conclusion", " ".join(speak) or "The sample is small; a single further transfer could change the picture."))
    return out


def timeline(c: dict, kept: dict, people: list[dict], ev: Evidence, most: int = 14) -> list[dict]:
    """Events in their order, each with the kind of its date. A transfer with a party that was listed or frozen later says so, and is never told as if the listing had stood."""
    out = [{**x, "kind": "Screening" if x["text"].startswith("Screened") else "List edition" if "OFAC edition" in x["text"] else "Issuer event" if x.get("url") or " froze " in x["text"] or " released " in x["text"] else "Transfer"} for x in c["dates"]]
    way = {"in": "received from", "out": "sent to"}
    size = lambda m: f"{amount(m['amount']) if m['amount'] else 'unknown amount of'} {m['asset'][:14]}" + (f" ({usd(float(m['usd']))})" if m["usd"] is not None else "")  # noqa: E731
    told, called = set(), {p["address"]: p["name"] or ("an unidentified address" if p["level"] in ("unknown", "contract") else f"an address marked \"{p['title'].lower()}\"") for p in people}
    for p in [p for p in people if p["level"] in ("high", "medium")][:4]:
        rows = sorted((m for m in kept["moves"] if m["other"] == p["address"] and m["time"]), key=lambda m: m["time"])
        top = max(rows, key=lambda m: float(m["usd"] or 0), default=None)
        for m in [m for m in rows if m is rows[0] or m is rows[-1] or m is top]:
            past = listing_dates.on(p["address"], m["time"]) if p["kind"] == "sanctioned" else None
            then = "" if p["kind"] != "sanctioned" else " Its listing on that day is not established." if past is None else f" The list edition archived for that day {'held' if past['listed'] else 'did not hold'} this address."
            out.append({"at": m["time"], "level": p["level"], "kind": "Transfer", "text": f"{size(m)} {way[m['way']]} {called[p['address']]} {p['address'][:8]}…{p['address'][-6:]}.{then} [{ev.tx(m['tx'])}]"})
            told.add(m["tx"])
    for m in sorted((m for m in kept["moves"] if m["usd"] is not None and m["time"] and m["tx"] not in told), key=lambda m: -float(m["usd"]))[:3]:
        out.append({"at": m["time"], "level": next((p["level"] for p in people if p["address"] == m["other"] and p["level"] in ("high", "medium")), "service"), "kind": "Transfer", "text": f"{size(m)} {way[m['way']]} {called[m['other']]} {m['other'][:8]}…{m['other'][-6:]}; among the largest. [{ev.tx(m['tx'])}]"})
    for b in [b for b in c["behaviour"] if b["id"] == "dormant_activation" and b["first"]][:1]:
        out.append({"at": b["last"], "level": "medium", "kind": "Pattern", "text": f"{b['title']}. {b['observed']}"})
    fixed = [x for x in out if x["kind"] in ("Screening", "List edition", "Issuer event")]
    return sorted([*fixed, *[x for x in out if x not in fixed][:most - len(fixed)]], key=lambda x: (x["at"], x["kind"] == "Screening"))


def conclusion(c: dict, found: list[dict], col: dict, asked: list[str] | None = None, steps: list[str] | None = None) -> list[tuple[str, list[str]]]:
    """What is confirmed, what only points to something, what else can explain it, and what stays open. No sentence names a culprit or promises a recovery."""
    firm = [f for f in found if f["firm"].startswith("High")]
    soft = [f for f in found if f not in firm]
    strength = {n: sum(f["firm"].startswith(n) for f in found) for n in ("High", "Medium", "Low")}
    line = lambda f: f"{f['title']}. {f['text']} [{f['evidence']}]"  # noqa: E731
    against = list(dict.fromkeys(f["against"] for f in found if f["against"]))
    e = c.get("entity") or {}
    named = [f"The address carries the officially confirmed label {e['name']}. It names a {'service and not its customer' if c.get('own_service') else 'party and not the person who uses the address'}."] if e.get("known") and e["classification"] == "OFFICIALLY CONFIRMED" and not e["warnings"] and not c["sanctions"]["matches"] else []
    return [("Confirmed by a record", [*named, *[line(f) for f in firm[:5]]] or ["No finding rests on an official record, a contract event or an officially confirmed label."]),
            ("Indicators to review", [line(f) for f in soft[:5]] or ["None beyond the confirmed findings."] if found else ["No finding of weight in what was reviewed."]),
            ("Other explanations", against[:5] or ["None was needed, because nothing of weight was found."]), ("Strength of the evidence", [", ".join(f"{n} {k.lower()}" for k, n in strength.items()) + f" of {len(found)} findings. The strength is the one of the source and not a probability."] if found else ["There is no finding to grade."]),
            ("Open questions", questions(c) if asked is None else asked), ("Recommended next steps", actions(c) if steps is None else steps), ("Limits of this investigation", gaps(c, col) or ["Every part that was requested could be read in full."])]


def gaps(c: dict, col: dict) -> list[str]:
    """What is missing, one line each. Taken from the states of the checks, so nothing that failed is left out."""
    names = {"trace": "Two-hop trace", "forensic": "Paths and loops", "related": "Related addresses", "company": "Company records", "before": "Origin of the funds", "after": "Later destinations", "sender": "Wallet of the sender", "receiver": "Wallet of the receiver"}
    made = {"Trace over two hops", "Chains and loops", "Related addresses", "Company records", "Receipts of the sender before", "Payments of the receiver after", "Wallet of the sender", "Wallet of the receiver"}
    out = [f"{k['name']}: {k['detail']}" for k in c["checked"] if k["state"] != "Completed" and k["name"] not in made and not (k["name"] == "Two-hop check" and (col["parts"].get("trace") or {}).get("data"))]
    for key, part in col["parts"].items():
        if part["state"] != "Completed":
            out.append(f"{names.get(key, key)}: {part.get('reason') or ('the trace met its limits, or a source gave only a part' if part['state'] == PARTIAL else part['state'].lower())}".rstrip(".") + ".")
    if c.get("cohort") is None and c.get("behaviour"):
        out.append("Activity patterns: how common they are on this network has not been measured.")
    return out


def questions(c: dict) -> list[str]:
    """Questions for enhanced due diligence. Each belongs to something that was found or is missing."""
    out, kinds = [], {f["kind"] for f in c["findings"]}
    x = c["exposure"]
    if "sanctions" in kinds:
        out.append("Who controlled the address at the time of the relevant payments, and which relation existed to the listed party?")
    if "freeze" in kinds:
        out.append("Did the issuer state a reason for the freeze, and is there a notice or a case number?")
    if "exposure" in kinds or "label" in kinds:
        out.append("What was the purpose of the transfers with the flagged addresses, and who are the people behind them?")
    if "pattern" in kinds and any(b["id"] in ("rapid_movement", "consolidation", "splitting", "possible_layering") for b in c["behaviour"]):
        out.append("Does the holder run a payment, trading or collection business, and can records show it?")
    if x["transfers"] and sum(r["share_pct"] or 0 for r in x["incoming"] if r["level"] in ("unknown", "contract")) > 50:
        out.append("Where does the unidentified incoming value come from? Ask for invoices, platform statements or contracts for the largest amounts.")
    if c["own_service"]:
        out.append(f"Which account at {c['entity']['name']} belongs to the payment? Only the service can answer this.")
    return [*out, "Is the address used alone or together with others, and since when?"][:6]


def actions(c: dict) -> list[str]:
    """Steps for the analyst, the most useful first."""
    path = c["next_step"]["escalation"].removeprefix("Analyst path: ")
    out, kinds = [path[0].upper() + path[1:]], {f["kind"] for f in c["findings"]}
    if "exposure" in kinds:
        out.append("Open the flagged transfers of the evidence list in an explorer and confirm amount, direction and date.")
    for b in c["behaviour"][:2]:
        out.append(STEP.get(b["id"], ""))
    if c["rating"]["state"] == "partial":
        out.append("Repeat the screening when the missing data can be read, and compare the two reports.")
    return [o for o in out if o][:6]


def trend(c: dict) -> str:
    before = c.get("previous")
    return "This is the first saved screening of this address, so there is no earlier score to compare with." if not before else f"Last screening {moment(before['screened_at'])}: {'no score' if before['score'] is None else format(before['score'], 'g') + ' of 100'}. {' '.join(before['changes'])}"


def company(data: dict | None) -> list[tuple[str, str, str, str | None]]:
    """Public company records: (what, text, kind of source, address). Only what the register or the publication itself states; a name in a case is no finding."""
    if not data:
        return []
    out = []
    for m in ((data.get("registry") or {}).get("data") or {}).get("matches", [])[:3]:
        out.append(("Legal entity", f"{m['legal_name']}, {m.get('country') or 'country not stated'}, {str(m.get('status') or '').lower() or 'status not stated'}; LEI {m['lei']} ({str(m.get('registration_status') or '').lower()})", "Official register (GLEIF, CC0)", m.get("url")))
    for case in (data.get("sec_cases") or {}).get("cases", [])[:2]:
        out.append(("Regulatory action", f"{case['number']} of {day(case['published'])} names {', '.join(case['companies'][:3])}. Being named is no finding.", "Official publication (US SEC)", case.get("url")))
    for x in (data.get("crypto_complaints") or {}).get("companies", [])[:1]:
        out.append(("Consumer complaints", f"{x['total']} about virtual currency at {x['company']} up to {day(x['last'])}. Counts grow with the size of a company.", "Public complaints, not verified (US CFPB)", None))
    fakes = ((data.get("amlpro") or {}).get("phishing_domains") or {})
    if fakes.get("count"):
        out.append(("Imitations", f"{fakes['count']} reported phishing domains contain the name, for example {', '.join(fakes['examples'][:2])}. They usually imitate the real company.", "Community list (polkadot-js)", None))
    return out


__all__ = ["Evidence", "account", "actions", "company", "conclusion", "timeline", "gaps", "material", "questions", "short_source", "trend"]
