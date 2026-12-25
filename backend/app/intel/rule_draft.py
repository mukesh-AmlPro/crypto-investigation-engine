"""A draft of an existing rule from one English sentence, by fixed patterns (roadmap S9.5.02). No AI call and nothing is saved.

Two kinds of rule exist already and only their fields can be drafted: a rule for a watched wallet (custom_rules: it looks at one transfer) and
an organisation risk rule (risk_rules). Every word is either used for a field, a filler that changes nothing, or named as not understood. A
part that a rule cannot do, such as a time window, is named with the reason. When the sentence joins parts with "or" in a way that could mean
two things, there is no draft at all. The person corrects the draft and saves it through the existing form.
"""
import re
from decimal import Decimal
from itertools import product

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, ValidationError

from app.auth import get_current_user

router = APIRouter(prefix="/api/v1/rule-drafts", tags=["Monitoring and alerts"])
NUM = r"(?<![\d.,$€£₹])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![\d%]|[.,]\d|\s*[kmb]\b)"
ASSETS = {"btc": "BTC", "bitcoin": "BTC", "bitcoins": "BTC", "eth": "ETH", "ether": "ETH", "usdt": "USDT", "tether": "USDT", "usdc": "USDC", "dai": "DAI", "trx": "TRX", "bnb": "BNB",
          "sol": "SOL", "ltc": "LTC", "litecoin": "LTC", "xrp": "XRP", "matic": "MATIC", "pol": "POL", "avax": "AVAX", "doge": "DOGE", "dogecoin": "DOGE", "bch": "BCH", "ada": "ADA"}
ASSET = r"\b(" + "|".join(sorted(ASSETS, key=len, reverse=True)) + r")\b"
LABELS = {r"sanctioned|sanctions?": "sanctioned", r"exchanges?": "exchange", r"bridges?": "bridge", r"mixers?|tumblers?": "mixer", r"scams?|scammers?": "scam", r"ransomware": "ransomware",
          r"dark ?net|dark web": "darknet", r"hacks?|hackers?|hacked": "hack", r"gambling|casinos?": "gambling", r"defi": "defi", r"custodians?": "custodian", r"merchants?": "merchant"}
LABEL = r"\b(?:(to|from)\s+)?(?:(?:an?|any|the)\s+)?(?:known\s+)?(" + "|".join(LABELS) + r")\b"
AT_LEAST, AT_MOST = r"at least|a minimum of|minimum|min|no less than|not less than", r"at most|up to|a maximum of|maximum|max|no more than|not more than"
MORE, LESS = (rf"(?<!no )(?<!not )(?:{words})" for words in ("more than|greater than|larger than|bigger than|over|above|exceeds?|exceeding", "less than|smaller than|below|under"))  # "not over 5" is no lower limit
PLACE = r"(?:this|the|my|our)\s+(?:watched\s+)?(?:wallet|address)"
NEW = r"\b(?:(to|from)\s+(?:an?\s+|any\s+|the\s+)?)?(?:(new|unknown|unseen)|(known))\s+(?:counterpart(?:y|ies)|address(?:es)?|wallets?|recipients?|senders?)\b|\b(never seen before)\b"
OUT = rf"\b(?:leaves?|leaving|outgoing|sent from {PLACE}|goes? out|going out|moves? out|goes(?= to\b)|sent(?= to\b(?! (?:me|us|{PLACE})))|(?:it|{PLACE}) sends?)\b"
IN = rf"\b(?:arrives?|arriving|incoming|receives?|received|receiving|comes? in|coming in|enters?|sen(?:ds?|t) (?:to )?(?:me|us|{PLACE}))\b"
TIME = r"(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)"
CANNOT = (
    (rf"\b(?:{'|'.join((AT_LEAST, AT_MOST, MORE, LESS))})?\s*(?:[$€£₹]\s*[\d.,]+\s*[kmb]?|[\d.,]+\s*[kmb]?\s*(?:dollars?|usd|euros?|eur|pounds?|gbp|rupees?|inr))(?!\w)", "Rules compare the amount of the asset, not its value in money."),
    (rf"\b(?:within|in|during|over|for|after|before|per|every|each)\s+(?:the\s+)?(?:last\s+|next\s+|same\s+)?(?:(?:an?|one|\d+|a few|two|three)\s+)?{TIME}\b|\b(?:hourly|daily|weekly|monthly|at night|at weekends?)\b",
     "A rule looks at one transfer at a time, so it cannot use a time window."),
    (rf"\b(?:(?:{'|'.join((AT_LEAST, AT_MOST, MORE, LESS))})\s+)?(?:\d+|two|three|several|many)\s+(?:transfers?|transactions?|payments?|times|deposits?|withdrawals?)\b|\brepeated(?:ly)?\b|\bin total\b|\btotal of\b",
     "A rule looks at one transfer at a time, so it cannot count or add up transfers."),
    (r"\d+(?:\.\d+)?\s*(?:%|percent)", "A rule cannot use a percentage."),
    (r"\b(?:e-?mail|sms|text|call|telegram|slack)\s+(?:me|us)\b|\bby (?:e-?mail|sms|phone)\b", "How you are told is set under notifications, not in a rule."),
)
NEGATION = r"\b(?:not|no|never|except|excluding|unless|without|other than|ignore|don'?t|isn'?t|aren'?t)\b[^,.;]*"
FILLER = set("""a an and any the me us i we my our please alert alerts warn notify tell flag show create make add rule rules draft when whenever if once want would like need of for is are be it its this that
    these there which who someone wallet wallets address addresses transfer transfers transaction transactions payment payments amount amounts asset assets coin coins token tokens funds money crypto
    counterparty side other labelled labeled label as with has have been was were gets got go goes in out move moves watched service services severity then""".split())


class DraftIn(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str = Field(pattern="^(watch|risk)$")
    text: str = Field(min_length=3, max_length=400)


def _plain(value: str) -> str:
    return format(Decimal(value.replace(",", "")).normalize(), "f")


def draft(text: str, kind: str) -> dict:
    text = " ".join(text.replace("’", "'").split())
    used, fields, missed, notes = [], [], [], []

    def find(pattern):
        for m in re.finditer(pattern, text, re.I):
            if m.group().strip() and all(m.end() <= a or m.start() >= b for a, b in used):
                yield m

    def take(m):
        used.append(m.span())
        return m.group().strip()

    def miss(words, why):
        missed.append({"text": words, "why": why})

    def field(name, value, words):
        fields.append({"field": name, "value": value, "from": words})

    new = set()
    ways = set()
    for m in list(find(r"\b(?:want|like|need|wish) to\b")):
        take(m)
    for m in list(find(NEW)):
        value, words = not m.group(3), take(m)
        if m.group(1):
            ways.add("out" if m.group(1).lower() == "to" else "in")
        if kind == "risk":
            miss(words, "An organisation risk rule cannot check whether the other address is new.")
        else:
            new.add(value)
            field("new counterparty", value, words)
    for pattern, why in CANNOT:
        for m in list(find(pattern)):
            miss(take(m), why)
    limits = {}

    def amount(op, number, words, strict):
        value = _plain(number)
        if op in limits or Decimal(value) <= 0 or (kind == "risk" and op == "at_most"):
            miss(words, "This is a second limit of the same kind." if op in limits else "An organisation risk rule has only a lowest amount." if Decimal(value) > 0 else "An amount must be above zero.")
            return
        limits[op] = value
        field("amount at least" if op == "at_least" else "amount at most", value, words)
        if strict:
            notes.append(f'"{words}" became {"at least" if op == "at_least" else "at most"} {value}: a transfer of exactly {value} also matches.')
    for m in list(find(rf"\bbetween\s+{NUM}\s+and\s+{NUM}")):
        words = take(m)
        amount("at_least", m.group(1), words, False)
        amount("at_most", m.group(2), words, False)
    limits_by = (("at_least", AT_LEAST, MORE, "more"), ("at_most", AT_MOST, LESS, "less"))
    for op, inclusive, _, _ in limits_by:  # before the negations: "no more than 5" is a limit
        for m in list(find(rf"\b(?:{inclusive})\s+{NUM}")):
            amount(op, m.group(1), take(m), False)
    for m in list(find(NEGATION)):
        miss(take(m), "A part with \"not\" or \"except\" cannot be drafted. Add it by hand.")
    for op, _, strict, tail in limits_by:
        for m in list(find(rf"\b(?:{strict})\s+{NUM}")):
            amount(op, m.group(1), take(m), True)
        for m in list(find(rf"{NUM}(?=(?:\s+{ASSET[2:-2]})?\s+or\s+{tail}\b)")):
            words = take(m)
            end = next(find(rf"\bor\s+{tail}\b"))
            amount(op, m.group(1), f"{words} … {take(end)}", False)
    for m in list(find(rf"\b(?:token|contract|asset)\s+(0x[0-9a-f]{{40}})\b")) if kind == "watch" else ():
        field("asset", m.group(1), take(m))
    for m in list(find(r"\b(?:to|from)?\s*0x[0-9a-f]{40}\b")):
        miss(take(m), "A rule cannot name one other address. Watch that address instead.")

    def alternatives(pattern, name, clean, what):
        """Values of one kind. Several count only when the sentence joins them with "or"."""
        hits = list(find(pattern))
        joins = [text[a.end():b.start()] for a, b in zip(hits, hits[1:])]
        listed = all(re.fullmatch(r"\s*(?:,|,?\s*or|/)\s*(?:labelled\s+)?", j, re.I) for j in joins) and (not joins or any(re.search(r"or|/", j, re.I) for j in joins))
        values = []
        for m in hits:
            words = take(m)
            if not listed:
                miss(words, f'Several {what}: join them with "or", or add them by hand.')
                continue
            value = clean(m)
            if value not in values:
                values.append(value)
                field(name, value, words)
            if name == "label" and m.group(1):
                ways.add("out" if m.group(1).lower() == "to" else "in")
        if listed:
            used.extend((a.end(), b.start()) for a, b in zip(hits, hits[1:]))
        return values
    for way, pattern in (("in", IN), ("out", OUT)):
        for m in list(find(pattern)):
            ways.add(way)
            words = take(m)
            if not any(f["field"] == "direction" and f["value"] == way for f in fields):
                field("direction", way, words)
    labels = alternatives(LABEL, "label", lambda m: next(v for k, v in LABELS.items() if re.fullmatch(k, m.group(2), re.I)), "labels")
    contract = [f["value"] for f in fields if f["field"] == "asset"]
    assets = contract + alternatives(ASSET, "asset", lambda m: ASSETS[m.group(1).lower()], "assets")
    if len(ways) == 1 and not any(f["field"] == "direction" for f in fields):
        field("direction", *ways, "to" if "out" in ways else "from")
    if len(ways) == 2:
        fields[:] = [f for f in fields if f["field"] != "direction"]
        miss("in and out", "The sentence names both directions, so none is set and transfers in both directions match.")
    severity = None
    if kind == "risk":
        found = list(find(r"\b(low|medium|high|critical)\b"))
        for m in found:
            words = take(m)
            if len(found) == 1:
                severity = m.group(1).lower()
                field("severity", severity, words)
            else:
                miss(words, "More than one severity.")
    for m in list(find(rf"{NUM}")):
        miss(take(m), "Say whether the number is \"at least\" or \"at most\".")
    rest, blocked = [], False
    for m in re.finditer(r"[^\s,;:!?()\"]+(?:,\d+)*", text):
        word = m.group().strip(".'")
        if not word or any(m.start() < b and m.end() > a for a, b in used):
            rest.append(None)
        elif word.lower() == "or":
            blocked = True
            rest.append(None)
        else:
            rest.append(None if word.lower() in FILLER else word)
    run = []
    for word in [*rest, None]:
        if word:
            run.append(word)
        elif run:
            miss(" ".join(run), "Not understood.")
            run = []
    out = {"kind": kind, "text": text, "fields": fields, "not_understood": missed, "notes": notes, "rule": None, "missing": []}
    if blocked or len(new) > 1 or ("at_least" in limits and "at_most" in limits and Decimal(limits["at_least"]) > Decimal(limits["at_most"])):
        out["notes"].append('The sentence can be read in more than one way ("or", or two parts that exclude each other), so there is no draft. Write one rule for each case.')
        return out
    if limits and not assets:
        notes.append("No asset is named, so the amount counts for every asset.")
    one_way = next(iter(ways)) if len(ways) == 1 else None
    # named after what the rule does, not after the sentence, which can say more
    name = ", ".join(([{"in": "incoming", "out": "outgoing"}[one_way]] if one_way else []) + [f"{'at least' if op == 'at_least' else 'at most'} {v}" for op, v in limits.items()]
                     + [" or ".join(x[:12] for x in assets)] * bool(assets) + [" or ".join(labels)] * bool(labels) + ["new counterparty" if v else "known counterparty" for v in new])[:80]
    name = name[:1].upper() + name[1:] if len(name) >= 3 else "Draft rule"
    if kind == "risk":
        if any(a.startswith("0x") for a in assets) or len(assets) > 1:
            notes.append("A risk rule has one asset. Choose it by hand.")
            assets = []
        out["missing"] = [*([] if labels else ["a label category"]), *([] if severity else ["a severity"])]
        out["rule"] = {"name": name, "categories": labels, "direction": one_way or "both", "min_amount": limits.get("at_least"), "asset": assets[0] if assets else "", "severity": severity} if fields else None
        return out
    common = ([{"field": "direction", "value": one_way}] if one_way else []) + [{"field": "amount", "op": op, "value": v} for op, v in limits.items()] + [{"field": "new_counterparty", "value": v} for v in new]
    groups = [common + [{"field": "asset", "value": a} for a in ([a] if a else [])] + ([{"field": "label", "value": x}] if x else []) for a, x in product(assets or [None], labels or [None])]
    if not groups[0]:
        return out
    from app.intel.custom_rules import Rule
    try:
        out["rule"] = Rule(name=name, groups=groups).model_dump()
    except ValidationError:
        notes.append("The sentence needs more alternatives or conditions than one rule can hold, so there is no draft. Write several rules.")
    return out


@router.post("")
def make_draft(payload: DraftIn, user=Depends(get_current_user)):
    return {**draft(payload.text, payload.kind), "note": "Made by fixed patterns, no AI. English only. Nothing is saved until you check the fields and save the rule."}
