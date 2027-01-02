"""The short answer of a screening: one score, the exposure in percent by kind of counterparty, and whose address it is if that is known (S7.21.14).

Nothing is scored anew. The number is the risk score of the wallet page (app/intel/risk.py), worked out from the transfers that this screening read.
The percentages add up every settled transfer that was read by what is known about the other side. They go by value when a market price is known
(today's price, for every asset the same way), otherwise by the number of transfers, and the answer says which of the two.
Two rules hold for every reader of it: "no label" is a part of its own and is never called clean, and a score that rests on too little is no score.
"""
import asyncio
import logging
import re
import time
from decimal import Decimal, localcontext

from app import address_index
from app.chains.base import ChainError
from app.intel import exposure_breakdown, usd_value
from app.intel.behaviour import _transaction_hashes
from app.intel.poisoning import _identity
from app.intel.risk import FREEZE, HIGH_RISK_CATEGORIES, SERVICE_CATEGORIES

log = logging.getLogger(__name__)
METHODOLOGY = "wallet-check-1"
PRICE_SECONDS, PRICE_TTL = 8, 300
MIN_PRICE_CONFIDENCE = 0.7                # a thinly traded token must not decide a percentage
MAX_TRANSACTIONS, MAX_ENTITIES, MAX_FACTORS, MAX_TOKENS = 5, 5, 4, 30
TITLES = {"sanctioned": "Sanctioned", "ransomware": "Ransomware", "darknet": "Darknet market", "mixer": "Mixer", "scam": "Scam", "hack": "Stolen funds", "law-enforcement-seizure": "Seized by law enforcement",
          "issuer-freeze": "Frozen by Tether or Circle", "gambling": "Gambling", "exchange": "Exchange", "bridge": "Bridge", "defi": "DeFi", "custodian": "Custodian", "other-labelled": "Other named addresses",
          "contract": "Smart contract, owner not known", "unknown": "No label"}
LEVELS = ("high", "medium", "service", "named", "contract", "unknown")
LEVEL_TITLES = {"high": "High risk", "medium": "Needs attention", "service": "Known services", "named": "Other named addresses", "contract": "Contracts without a known owner", "unknown": "No label"}
NO_LABEL = "No label means that nobody has told AMLPro who that is. It does not mean clean."
_prices: dict[str, tuple[float, dict | None]] = {}


def level_of(category: str) -> str:
    if category in HIGH_RISK_CATEGORIES:
        return "high" if HIGH_RISK_CATEGORIES[category] >= 60 else "medium"
    if category.startswith("workspace-"):
        return "high" if category in ("workspace-high", "workspace-block-review") else "medium"
    return "service" if category in SERVICE_CATEGORIES else {"other-labelled": "named", "contract": "contract"}.get(category, "unknown")


def title_of(category: str) -> str:
    return TITLES.get(category) or ("Your list: " + category.removeprefix("workspace-").replace("-", " ") if category.startswith("workspace-") else category.replace("-", " "))


async def quotes(keys: list[str]) -> dict:
    """The latest market prices, kept for five minutes. Without an answer there are no prices, and the percentages go by the number of transfers."""
    now = time.monotonic()
    missing = [k for k in keys if k not in _prices or now - _prices[k][0] > PRICE_TTL]
    if missing:
        try:
            size = usd_value.MAX_ASSETS
            parts = await asyncio.wait_for(asyncio.gather(*(usd_value.fetch_prices(missing[i:i + size], None) for i in range(0, len(missing), size))), PRICE_SECONDS)
            found = {k: v for part in parts for k, v in part.items()}
        except (ChainError, asyncio.TimeoutError) as exc:
            log.info("no prices for a screening: %s", type(exc).__name__)
            found = None
        if found is not None:
            if len(_prices) > 5000:
                _prices.clear()
            _prices.update({k: (now, found.get(k)) for k in missing})
    return {k: _prices[k][1] for k in keys if k in _prices and _prices[k][1]}


def _category(network: str, cp: str, labels: list, sanction: str | None, tier: dict | None) -> str:
    cat = exposure_breakdown.category(labels, sanction)
    if tier and cat in ("service", "other-labelled", "unknown"):
        return f"workspace-{tier['tier']}"
    if cat == "service":
        return next(c for c in (str(l.get("category") or "").lower() for l in labels) if c in SERVICE_CATEGORIES)
    return "contract" if cat == "unknown" and address_index.short(network, cp) else cat


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _share(part, whole) -> float | None:
    return round(float(100 * part / whole), 2) if whole else None


def _name(labels: list, screen: dict | None) -> str | None:
    """The name of a counterparty: the official list first, then a label. A freeze is a fact about an address and names nobody."""
    listed = next((m["entity_name"] for m in (screen or {}).get("confirmed") or [] if m.get("entity_name")), None)
    return (listed or next((str(l.get("entity") or l.get("label")) for l in labels if l.get("category") != FREEZE and (l.get("entity") or l.get("label"))), None) or "")[:80].removeprefix("OFAC SDN: ") or None


def _rows(moves: list[dict], weight: str) -> list[dict]:
    """One row per kind of counterparty: what share it has, who is in it, and the transactions that show it."""
    whole = sum((m[weight] or 0 for m in moves), Decimal(0))
    kinds: dict[str, dict] = {}
    for m in moves:
        k = kinds.setdefault(m["category"], {"sum": Decimal(0), "usd": Decimal(0), "transfers": 0, "without_price": 0, "transactions": [], "names": {}})
        k["sum"] += m[weight] or 0
        k["usd"] += m["usd"] or 0
        k["transfers"] += 1
        k["without_price"] += m["usd"] is None
        if m["tx"] and m["tx"] not in k["transactions"] and len(k["transactions"]) < MAX_TRANSACTIONS:
            k["transactions"].append(m["tx"])
        if m["name"]:
            named = k["names"].setdefault(m["name"], [Decimal(0), 0])
            named[0] += m[weight] or 0
            named[1] += 1
    rows = [{"category": c, "title": title_of(c), "level": level_of(c), "share_pct": _share(k["sum"], whole), "usd": float(round(k["usd"], 2)) if k["without_price"] < k["transfers"] else None,
             "transfers": k["transfers"], "without_price": k["without_price"], "transactions": k["transactions"],
             "entities": [{"name": n, "share_pct": _share(v, whole), "transfers": t} for n, (v, t) in sorted(k["names"].items(), key=lambda x: (-x[1][0], -x[1][1], x[0]))[:MAX_ENTITIES]]}
            for c, k in kinds.items()]
    return sorted(rows, key=lambda r: (LEVELS.index(r["level"]), -(r["share_pct"] or 0), r["title"]))


def exposure(network: str, symbol: str, address: str, real: list[dict], cp_labels: dict, cp_screens: dict, tiers: dict, prices: dict, now: int | None = None) -> dict:
    """Every transfer once, by the kind of its other side. ``prices``: latest quotes by coin (usd_value.coin_key)."""
    with localcontext() as ctx:
        ctx.prec = 120
        own, moves = _identity(address), []
        valued = usd_value.apply_prices(network, {"transfers": real}, prices, symbol, now=now or int(time.time()))["rows"] if prices else [{}] * len(real)
        for t, v in zip(real, valued):
            cp = t.get("from_address") if t.get("direction") == "in" else t.get("to_address")
            if not cp or _identity(str(cp)) == own:
                continue
            labels = cp_labels.get(cp) or []
            usable = v.get("usd_value") is not None and (v.get("confidence") is None or v["confidence"] >= MIN_PRICE_CONFIDENCE)
            moves.append({"direction": t["direction"], "category": _category(network, cp, labels, (cp_screens.get(cp) or {}).get("classification"), (tiers or {}).get(cp)),
                          "usd": Decimal(str(v["usd_value"])) if usable else None, "count": Decimal(1), "tx": t.get("tx_hash"),
                          "name": _name(labels, cp_screens.get(cp))})
        priced = [m for m in moves if m["usd"] is not None]
        by_value = sum((m["usd"] for m in priced), Decimal(0)) > 0
        weight = "usd" if by_value else "count"
        sides = {"all": _rows(moves, weight), "incoming": _rows([m for m in moves if m["direction"] == "in"], weight), "outgoing": _rows([m for m in moves if m["direction"] == "out"], weight)}
        levels = [{"level": x, "title": LEVEL_TITLES[x], "share_pct": round(sum(r["share_pct"] or 0 for r in sides["all"] if r["level"] == x), 2), "transfers": sum(r["transfers"] for r in sides["all"] if r["level"] == x)} for x in LEVELS]
        named = [r for r in sides["all"] if r["level"] not in ("unknown", "contract")]
        return {"basis": "value" if by_value else "transfers", "transfers": len(moves), "without_price": len(moves) - len(priced) if by_value else None,
                "total_usd": float(round(sum((m["usd"] for m in priced), Decimal(0)), 2)) if by_value else None, **sides, "levels": [x for x in levels if x["transfers"]],
                "identified_pct": round(sum(r["share_pct"] or 0 for r in named), 2) if moves else None,
                "risky_pct": {k: round(sum(r["share_pct"] or 0 for r in sides[k] if r["level"] in ("high", "medium")), 2) if sides[k] else None for k in sides},
                "risky_means": "Risky means: " + ", ".join(TITLES[c][0].lower() + TITLES[c][1:] for c in TITLES if c in HIGH_RISK_CATEGORIES) + ", and the addresses on your own lists.",
                "basis_note": ("Shares of the value that moved, at today's market prices (DefiLlama)." + (f" {_count(len(moves) - len(priced), 'transfer')} of assets without a usable price {'is' if len(moves) - len(priced) == 1 else 'are'} listed without a share." if len(priced) < len(moves) else "")
                               if by_value else "Shares of the number of transfers, because no market price was available.") if moves else "No transfer with another address was read.",
                "note": NO_LABEL}


def entity(network: str, address: str, labels: list[dict]) -> dict:
    """What a source calls the address, if any does. The type of a contract and a freeze are facts about it and no name."""
    strength = ("OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED", "PUBLICLY REPORTED")
    rank = lambda l: strength.index(l["classification"]) if l.get("classification") in strength else len(strength)  # noqa: E731
    named = sorted((l for l in labels if l.get("category") != FREEZE and (l.get("entity") or l.get("label"))), key=rank)
    best, code = named[0] if named else None, address_index.short(network, address)
    warnings = [{"category": l["category"], "title": title_of(l["category"]), "label": str(l.get("label") or "")[:200], "classification": l.get("classification"), "source": l.get("source")} for l in sorted(labels, key=rank) if l.get("category") in HIGH_RISK_CATEGORIES]
    return {"known": best is not None, "name": str(best.get("entity") or best.get("label")).removeprefix("OFAC SDN: ")[:120] if best else None, "category": title_of(str(best["category"]).lower()) if best and best.get("category") else None,
            "classification": best.get("classification") if best else None, "source": best.get("source") if best else None, "contract_type": code["title"] if code else None, "warnings": warnings[:5],
            "text": None if best else "No source names this address."}


FREEZE_COINS = {"tron": "USDT", "ethereum": "USDT and USDC"}


def safety(network: str, address: str, items: list[dict], freeze: dict | None, family: str) -> dict:
    """What can cost money beside the score: a freeze by the issuer, copies of known tokens, and addresses made to be mistaken for a real one."""
    from app.intel.poisoning import is_noise
    from app.intel.recipient_check import token_safety
    coins = FREEZE_COINS.get(network)
    if not coins:
        state, text = "not_applicable", "The freeze of a coin can be read on TRON and Ethereum only."
    elif not freeze:
        state, text = "unknown", "Whether the issuer froze this address was not read."
    elif freeze["frozen"]:
        state, text = "frozen", f"{' and '.join(freeze['frozen_tokens'])} on this address is frozen by the issuer and cannot be moved."
    elif freeze["unknown_tokens"]:
        state, text = "unknown", f"The contract of {' and '.join(freeze['unknown_tokens'])} gave no answer."
    else:
        state, text = "not_frozen", f"{coins} on this address is not frozen at the moment."
    fake = token_safety(network, items)["warnings"]
    alike = sorted({str(t.get("to_address") if t.get("direction") == "out" else t.get("from_address")) for t in items if "lookalike_address" in (t.get("flags") or [])})
    return {"freeze": {"state": state, "text": text, "coins": coins}, "left_out": sum(is_noise(t) for t in items),
            "fake_tokens": [{"asset": str(w["asset"])[:40], "contract": w["contract"], "text": w["text"], "transfers": w["transfers"]} for w in fake[:5]], "fake_token_count": len(fake), "lookalikes": alike[:5], "lookalike_count": len(alike),
            "network_note": "The same address exists on every network of this family. This result is about one network only." if family == "EVM" else None}


def iso_day(value: str | None) -> str | None:
    """OFAC writes 12/18/2026; a reader in another country would take 05/06 for another day."""
    parts = str(value or "").split("/")
    return f"{parts[2]}-{parts[0]}-{parts[1]}" if len(parts) == 3 and all(p.isdigit() for p in parts) and len(parts[2]) == 4 else value or None


def _checked(sanctions_list: dict, sample: dict, labels: int, indirect: str | None) -> list[dict]:
    read = f"{sample['transfers']} transfer{'' if sample['transfers'] == 1 else 's'}"
    return [{"name": "Sanctions list", "done": bool(sanctions_list.get("available")) and not sanctions_list.get("stale"),
             "detail": "No list was loaded." if not sanctions_list.get("available") else f"OFAC list of {sanctions_list.get('published') or str(sanctions_list.get('retrieved_at') or '')[:10]}" + (", out of date." if sanctions_list.get("stale") else ".")},
            {"name": "Labels", "done": True, "detail": f"{labels} label{'' if labels == 1 else 's'} on this address."},
            {"name": "Transfers", "done": sample["read"], "detail": "The transfers were not read." if not sample["read"] else f"{read}, the whole history." if sample["complete"] else f"The newest {read}. " + ("The source then stopped answering, so more can be read later." if sample.get("stopped") else "Older ones are not covered.")},
            {"name": "Two steps away", "done": indirect == "read", "detail": {"read": "Paths of two steps were followed.", "failed": "The paths could not be read.", "not_needed": "Not followed, because a direct finding already decides."}.get(indirect, "Not asked for. Tick indirect exposure to include it.")}]


def headline(score: dict, parts: dict) -> str:
    """The result in one sentence. A low number on a wallet whose counterparties nobody has labelled says so beside it."""
    if score["score"] is None:
        return "Too little is known for a score. That is not a low risk."
    known = parts["identified_pct"]
    if score["band"] != "Low":
        return f"{score['band']} risk on what was read. The parts of the score stand below."
    if known is None:
        return "Nothing was found against this address, and no transfer with another address was read."
    unit = "value" if parts["basis"] == "value" else "transfers"
    return "Nothing serious was found in what was read." + (f" But {round(100 - known, 1):g}% of the {unit} is with addresses whose owner is not known." if known < 90 else "")


def sanctions_part(sanc: dict, listed: dict) -> dict:
    """The address's own result on the official lists. A match of a counterparty is exposure and stands there, never here."""
    matches = [{"result": title, "name": m.get("entity_name"), "list": m.get("source"), "programs": m.get("programs") or [], "currency": m.get("currency_code"), "url": m.get("source_url"), "listed_networks": m.get("listed_networks") or []}
               for kind, title in (("confirmed", "Exact match"), ("potential", "Possible match"), ("historical", "Listed in the past")) for m in sanc.get(kind) or []]
    return {"classification": sanc["classification"] if listed.get("available") else "Insufficient data", "matches": matches[:10], "list": listed}


def findings(check: dict) -> list[dict]:
    """What a reader must know first, the most serious on top. Built from the parts of this check by fixed rules; no text is written by a model."""
    out, x, named = [], check["exposure"], check["entity"]
    for m in check["sanctions"]["matches"]:
        programs = f" under {', '.join(m['programs'])}" if m["programs"] else ""
        out.append({"level": "high", "title": {"Exact match": "On an official sanctions list", "Possible match": "Possible sanctions match", "Listed in the past": "Was on a sanctions list"}[m["result"]], "text": f"{m['list']} names this address as {m['name'] or 'an entry without a name'}{programs}."})
    told = any(m["result"] == "Exact match" for m in check["sanctions"]["matches"])            # the label made from the same list would say it twice
    out += [{"level": level_of(w["category"]), "title": w["title"], "text": f"{w['label']}. Source: {w['source']}" + (f", {str(w['classification']).lower()}." if w["classification"] else ".")} for w in named["warnings"] if not (told and w["category"] == "sanctioned")]
    for r in x["all"]:
        if r["level"] in ("high", "medium"):
            share = "with no usable price" if r["share_pct"] is None else f"{r['share_pct']:g}% of the {'value' if x['basis'] == 'value' else 'transfers'}"
            out.append({"level": r["level"], "title": f"Dealt with: {r['title']}", "text": f"{r['transfers']} transfer{'' if r['transfers'] == 1 else 's'}, {share}" + (f", about ${r['usd']:,.0f}" if r["usd"] else "") + "."})
    if check["safety"]["freeze"]["state"] == "frozen" and not any(w["category"] == FREEZE for w in named["warnings"]):
        out.append({"level": "high", "title": "Frozen by the issuer", "text": check["safety"]["freeze"]["text"]})
    if check["safety"]["fake_token_count"]:
        out.append({"level": "medium", "title": "Copies of known tokens", "text": f"{_count(check['safety']['fake_token_count'], 'token')} in this wallet {'carries' if check['safety']['fake_token_count'] == 1 else 'carry'} the name of a known coin, but a contract that its issuer does not list. They are worth nothing until proven otherwise."})
    if check["safety"]["lookalike_count"]:
        out.append({"level": "medium", "title": "Look-alike addresses", "text": f"{_count(check['safety']['lookalike_count'], 'address').replace('addresss', 'addresses')} in the history {'copies' if check['safety']['lookalike_count'] == 1 else 'copy'} the first and last letters of a real counterparty. Never copy an address from the history."})
    if check["indirect"]:
        out.append({"level": "high", "title": "Flagged addresses two steps away", "text": f"{len(check['indirect'])} flagged address{'' if len(check['indirect']) == 1 else 'es'} can be reached through another wallet. That is a lead, and no dealing with them."})
    out += [{"level": "medium", "title": b["title"], "text": b["observed"]} for b in check["behaviour"]]
    return sorted(out, key=lambda f: LEVELS.index(f["level"]))


PURPOSES = {"general": "General check", "before_sending": "Before sending", "before_receiving": "Before receiving", "received": "Money already received", "own_wallet": "My own wallet"}


def _for_purpose(check: dict) -> list[str]:
    """What matters for the reason of this check. It stands before the general advice and changes no figure."""
    serious = check["band"] in ("Critical", "High") or check["safety"]["freeze"]["state"] == "frozen"
    network = check["network_name"]
    return {"before_sending": (["Do not send yet."] if serious else []) + ["Compare the whole address with the one you were given, not only its first and last letters.", f"Make sure that the other side uses {network}. Money sent on another network can be lost."],
            "before_receiving": (["Hand nothing over before this is cleared."] if serious else []) + ["This result is about the past of the wallet. Screen the transaction as well when the money has arrived."],
            "received": (["Leave the money where it is until this is cleared, and keep all messages with the other side."] if serious else []) + ["Keep this report with the transaction hash. An exchange or bank can ask for it later."],
            "own_wallet": ["Exchanges see the same history. Keep proof of where the larger amounts came from."]}.get(check["purpose"], [])


def actions(check: dict) -> list[str]:
    """What to do next. Advice for a review, never a verdict about the money or its owner."""
    return [*_for_purpose(check), *_general_actions(check)][:5]


def _general_actions(check: dict) -> list[str]:
    band, x = check["band"], check["exposure"]
    nameless = lambda side: sum(r["share_pct"] or 0 for r in x[side] if r["level"] in ("unknown", "contract"))  # noqa: E731
    unknown = max(nameless("incoming"), nameless("outgoing")) > 50
    if any(m["result"] == "Exact match" for m in check["sanctions"]["matches"]):
        return ["Hold the transfer and give it to compliance before anything is sent or released.", "Compare the official list entry with the party you deal with.", "Record the decision and who made it."]
    if band == "Insufficient data":
        return ["Screen again when the missing data is there. The list of checks says what was not done.", "Until then, treat the address as not checked."]
    if band in ("Critical", "High"):
        return ["Give this result to compliance before the transfer.", "Ask for documents that show where the funds come from.", "Open a case and keep this report with it."]
    if band == "Medium":
        return ["Ask the other side about the findings above and about the source of the funds.", "Check the named transactions in the explorer.", "Watch the address for new activity."]
    return (["Ask who stands behind the addresses without a label when the amount matters to you."] if unknown else []) + ["Screen again before the next larger transfer. A result is true for the moment it was made.", "Keep this report with your records."]


# What a pattern means, in words for a reader who does not know the rule: (what was seen, why it matters, what else it can be).
PATTERNS = {
    "rapid_movement": ("Money came in and at least 90% of it left again within an hour, {n} times.", "Passing money on at once is typical for a stop on the way.", "Payment services, traders and bots do the same."),
    "splitting": ("Money went to five or more receivers at once, or within an hour after it came in, {n} times.", "Splitting can hide the size of a payment.", "Payrolls, airdrops and payouts of an exchange look the same."),
    "consolidation": ("Five or more senders paid in within a day before the money left, {n} times.", "Collecting from many senders is seen with fraud and with mule wallets.", "Shops, donation addresses and exchanges collect in the same way."),
    "peel_chain_like": ("{n} payments split off a small part and moved the large rest on.", "A long row of these can blur a trail.", "An ordinary Bitcoin payment with change looks like this too."),
    "dormant_activation": ("The wallet was silent for at least 180 days and then moved again, {n} times.", "An old wallet that wakes up can have a new holder.", "People who save for years do this."),
    "unusual_frequency": ("Up to {n} transfers within 24 hours.", "So many transfers point to a service or a program behind the wallet.", "Every busy shop or trading bot reaches this."),
    "repeated_counterparty": ("{n} counterparties with five or more transfers each.", "Steady dealings show a relationship.", "It can be a supplier, an exchange account or the same person's second wallet."),
    "high_volume": ("{n} transfers were at least ten times larger than usual for this wallet.", "A sudden large amount does not fit the habit.", "A sale, a loan or a move to another wallet does this."),
    "possible_layering": ("Money was passed on fast and split in the same period.", "Together, these two are a known sign of layering.", "A busy payment service does both."),
}


def _behaviour(found: dict | None) -> list[dict]:
    """The patterns that were seen, in plain words, with the transactions that show them and the share of ordinary wallets that show them too."""
    out = []
    for i in (found or {}).get("indicators") or []:
        if not i["triggered"]:
            continue
        seen, why, other = PATTERNS.get(i["id"], (str(i["calculation"]), "", ""))
        n = sum(int(x) for x in re.findall(r"\d+", str(i["calculation"]).split(" with ")[0].split(" in ")[0])[:2]) if "{n}" in seen else 0
        text = seen.format(n=n)
        out.append({"id": i["id"], "title": i["title"], "observed": text.replace(", 1 times.", ", once.").replace("1 counterparties with five or more transfers each", "1 counterparty with five or more transfers").replace("1 transfers were at least ten times larger", "1 transfer was at least ten times larger").replace("1 payments split", "1 payment split"),
                    "why": why, "other_reasons": other, "rule": str(i["rule"])[:400], "transactions": _transaction_hashes(i["evidence"])[:5], "ordinary_percent": (found.get("ordinary_percent") or {}).get(i["id"])})
    return out[:9]


def _explained(text: str, found: dict | None) -> str:
    """The reason of a factor without the names that the program uses for the patterns."""
    for i in (found or {}).get("indicators") or []:
        text = text.replace(i["id"], i["title"].lower())
    return text


def balance_part(network: str, symbol: str, balance: dict | None, prices: dict, now: int | None = None) -> dict | None:
    """What the address holds now, and what that is worth at the latest price. Tokens without a usable price are counted, not guessed."""
    if not balance:
        return None
    if balance.get("error") or balance.get("balance") is None:
        return {"read": False, "reason": str(balance.get("error") or "The balance was not given.")[:200]}
    rows = [{"asset": balance.get("asset") or symbol, "amount": str(balance["balance"]), "contract": None}] + [{"asset": t.get("asset"), "amount": str(t.get("balance")), "contract": t.get("contract"), "kind": "token"} for t in (balance.get("tokens") or [])[:MAX_TOKENS]]
    valued = usd_value.apply_prices(network, {"transfers": rows}, prices, symbol, now=now or int(time.time()))["rows"]
    usable = [v for v in valued if v.get("usd_value") is not None and (v.get("confidence") is None or v["confidence"] >= MIN_PRICE_CONFIDENCE)]
    return {"read": True, "amount": rows[0]["amount"], "asset": rows[0]["asset"], "usd": float(valued[0]["usd_value"]) if valued[0] in usable else None, "price_time": max((v["price_time"] for v in usable), default=None),
            "tokens": len(balance.get("tokens") or []), "tokens_valued": sum(1 for v in usable if v["contract"]), "total_usd": float(round(sum((Decimal(v["usd_value"]) for v in usable), Decimal(0)), 2)) if usable else None,
            "largest": [{"asset": v["asset"], "amount": v["amount"], "usd": float(v["usd_value"])} for v in sorted((u for u in usable if u["contract"]), key=lambda v: -Decimal(v["usd_value"]))[:5]], "retrieved_at": balance.get("retrieved_at"), "source": balance.get("source")}


def balance_keys(network: str, symbol: str, balance: dict | None) -> list[str]:
    if not balance or balance.get("error"):
        return []
    rows = [{"asset": symbol, "contract": None}] + [{"asset": t.get("asset"), "contract": t.get("contract"), "kind": "token"} for t in (balance.get("tokens") or [])[:MAX_TOKENS]]
    return [k for k in (usd_value.coin_key(network, r, symbol) for r in rows) if k]


def _indirect(traced: dict | None) -> list[dict]:
    """Flagged addresses that a possible chain of payments leads to, with the most that can have gone the whole way."""
    return [{"address": f["address"], "hops": f["hop"], "sanctions": f["classification"], "labels": [str(l.get("label") if isinstance(l, dict) else l)[:120] for l in f["labels"]][:3], "path": f["path"],
             "most_pct": max((v["value_weight_pct"] for v in f["value_by_asset"] if v.get("value_weight_pct") is not None), default=None)} for f in (traced or {}).get("findings") or []][:10]


def build(*, network: str, address: str, symbol: str, score: dict, real: list, labels: list, cp_labels: dict, cp_screens: dict, tiers: dict, prices: dict, sanc: dict, sanctions_list: dict, sample: dict,
          indirect: str | None, behaviour: dict | None = None, balance: dict | None = None, trace_exposure: dict | None = None, items: list | None = None, freeze: dict | None = None, family: str = "",
          network_name: str = "", purpose: str = "general") -> dict:
    factors = sorted((f for f in score["factors"] if f["available"] and f.get("contribution")), key=lambda f: -f["contribution"])[:MAX_FACTORS]
    parts = exposure(network, symbol, address, real, cp_labels, cp_screens, tiers, prices)
    service = any(l.get("category") in SERVICE_CATEGORIES and l.get("classification") in ("OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED") for l in labels)
    check = {"methodology": METHODOLOGY, "score": score["score"], "band": score["band"], "headline": headline(score, parts), "score_method": score["methodology_version"], "inputs_sha256": score.get("inputs_sha256"),
             "factors": [{"factor": f["factor"], "points": round(f["contribution"], 1), "explanation": _explained(f["explanation"], behaviour)} for f in factors], "minimum_rules": score["overrides"],
             "firmness": (score.get("sensitivity") or {}).get("text"), "disclaimer": score["disclaimer"], "entity": entity(network, address, labels), "sanctions": sanctions_part(sanc, sanctions_list),
             "exposure": parts, "indirect": _indirect(trace_exposure), "indirect_state": indirect or "not_asked", "behaviour": [] if service else _behaviour(behaviour), "balance": balance_part(network, symbol, balance, prices),
             "checked": _checked(sanctions_list, sample, len(labels), indirect), "sample": sample, "network_name": network_name or network, "purpose": purpose, "purpose_title": PURPOSES[purpose],
             "safety": safety(network, address, items or [], freeze, family), "score_parts": [{k: f.get(k) for k in ("factor", "weight", "score", "contribution", "available")} for f in score["factors"]]}
    state = check["safety"]["freeze"]
    if state["coins"]:
        check["checked"].insert(1, {"name": "Freeze of the coins", "done": state["state"] in ("frozen", "not_frozen"), "detail": state["text"]})
    exact = next((m for m in check["sanctions"]["matches"] if m["result"] == "Exact match" and m["name"]), None)
    if exact and not check["entity"]["known"]:
        check["entity"].update(known=True, name=exact["name"], category=TITLES["sanctioned"], classification="OFFICIALLY CONFIRMED", source=exact["list"], text=None)
    found = findings(check)
    if score["score"] is not None and score["band"] != "Low" and found:
        check["headline"] = found[0]["text"] if found[0]["text"].startswith(" ".join(found[0]["title"].split()[:2])) else f"{found[0]['title']}. {found[0]['text']}"
    shown = max(5, sum(f["level"] == "high" for f in found))                                   # a serious finding is never behind "more"
    return {**check, "findings": found, "main_findings": min(shown, len(found)), "actions": actions(check)}


def price_keys(network: str, symbol: str, real: list[dict]) -> list[str]:
    """The coins to ask for, the most used first."""
    counts: dict[str, int] = {}
    for t in real:
        if key := usd_value.coin_key(network, t, symbol):
            counts[key] = counts.get(key, 0) + 1
    return sorted(counts, key=lambda k: -counts[k])[:usd_value.MAX_ASSETS]
