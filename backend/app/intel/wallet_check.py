"""The answer of a wallet screening: one score, what it rests on, the exposure in percent by kind of counterparty, and one next step (S7.21.14).

Nothing is scored anew. The number is the risk score of the wallet page (app/intel/risk.py), worked out from the transfers that this screening read.
The percentages add up every settled transfer that was read by what is known about the other side. They go by value when a market price is known
(today's price, for every asset the same way), otherwise by the number of transfers, and the answer says which of the two.
Rules for every reader of it: "unidentified" is a part of its own and is never called clean; a score that rests on too little is no score; what was skipped,
failed or cut short says so; a transfer without a price is named and never counted as zero; and what is true now stands apart from what happened before.
"""
import asyncio
import logging
import re
import time
from datetime import date
from decimal import Decimal, localcontext

from app import address_index
from app.chains.base import ChainError
from app.intel import check_words, exposure_breakdown, listing_dates, next_step, usd_value
from app.intel.behaviour import _transaction_hashes
from app.intel.check_words import DONE, FAILED, LEVELS, NOT_ASKED, NOT_HERE, PARTIAL, SKIPPED, count, day, moment
from app.intel.poisoning import _identity
from app.intel.risk import FREEZE, HIGH_RISK_CATEGORIES, SERVICE_CATEGORIES

log = logging.getLogger(__name__)
METHODOLOGY = "wallet-check-3"
PRICE_SECONDS, PRICE_TTL = 8, 300
MIN_PRICE_CONFIDENCE = 0.7                # a thinly traded token must not decide a percentage
MAX_TRANSACTIONS, MAX_ENTITIES, MAX_FACTORS, MAX_TOKENS = 5, 5, 4, 30
TITLES = {"sanctioned": "Sanctioned", "ransomware": "Ransomware", "darknet": "Darknet market", "mixer": "Mixing service", "scam": "Scam", "hack": "Stolen funds", "law-enforcement-seizure": "Seized by an authority", "issuer-freeze": "Frozen by the issuer",
          "gambling": "Gambling", "exchange": "Exchange", "bridge": "Bridge", "defi": "DeFi", "custodian": "Custodian", "merchant": "Merchant", "other-labelled": "Other labelled address", "contract": "Contract without a label", "unknown": "Unidentified"}
# The same as a caption beside a percentage: "59.54% freeze-linked". A link to a kind of address, not a statement about this wallet.
LINKS = {"sanctioned": "sanctions-linked", "ransomware": "ransomware-linked", "darknet": "darknet-linked", "mixer": "mixer-linked", "scam": "scam-linked", "hack": "linked to stolen funds", "law-enforcement-seizure": "linked to seized funds",
         "issuer-freeze": "freeze-linked", "exchange": "exchange", "other-labelled": "other labels", "contract": "contracts without a label", "unknown": "unidentified"}
LEVEL_TITLES = {"high": "Flagged", "medium": "Elevated", "service": "Known service", "named": "Other label", "contract": "Contract, no label", "unknown": "Unidentified"}
NO_LABEL = "Unidentified means that no source names the counterparty. It is no sign of low risk."
EDITION_DAYS = 7                          # an older edition may still be the newest one; the answer then says that this is not confirmed
_prices: dict[str, tuple[float, dict | None]] = {}


def level_of(category: str) -> str:
    if category in HIGH_RISK_CATEGORIES:
        return "high" if HIGH_RISK_CATEGORIES[category] >= 60 else "medium"
    if category.startswith("workspace-"):
        return "high" if category in ("workspace-high", "workspace-block-review") else "medium"
    return "service" if category in SERVICE_CATEGORIES else {"other-labelled": "named", "contract": "contract"}.get(category, "unknown")


def title_of(category: str) -> str:
    return TITLES.get(category) or ("Your own list: " + category.removeprefix("workspace-").replace("-", " ") if category.startswith("workspace-") else category.replace("-", " "))


def link_of(category: str) -> str:
    return LINKS.get(category) or ("on your own list" if category.startswith("workspace-") else title_of(category))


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


def _share(part, whole) -> float | None:
    return round(float(100 * part / whole), 2) if whole else None


def _name(labels: list, screen: dict | None) -> str | None:
    """The name of a counterparty: the official list first, then a label. A freeze is a fact about an address and names nobody."""
    listed = next((m["entity_name"] for m in (screen or {}).get("confirmed") or [] if m.get("entity_name")), None)
    return (listed or next((str(l.get("entity") or l.get("label")) for l in labels if l.get("category") != FREEZE and (l.get("entity") or l.get("label"))), None) or "")[:80].removeprefix("OFAC SDN: ") or None


def _people(moves: list[dict], whole, weight: str, most: int = 5) -> list[dict]:
    """The other addresses of these transfers, the largest first: what came from each and went to it, its part of the whole, and two transactions that show it."""
    groups: dict[str, list[dict]] = {}
    for m in moves:
        groups.setdefault(m["other"], []).append(m)
    out = []
    for address, rows in groups.items():
        part, side = sum((m[weight] or 0 for m in rows), Decimal(0)), lambda way, rows=rows: [m for m in rows if m["direction"] == way]
        value = lambda rows: float(round(sum((m["usd"] or 0 for m in rows), Decimal(0)), 2)) if any(m["usd"] is not None for m in rows) else None  # noqa: E731
        out.append({"address": address, "name": next((m["name"] for m in rows if m["name"]), None), "title": title_of(rows[0]["category"]), "level": level_of(rows[0]["category"]), "way": "both" if side("in") and side("out") else "in" if side("in") else "out", "usd": value(rows), "in_usd": value(side("in")), "out_usd": value(side("out")),
                    "part": part, "share_text": check_words.share_text(_share(part, whole), part > 0, part == whole), "transfers": len(rows), "transactions": list(dict.fromkeys(m["tx"] for m in rows if m["tx"]))[:2]})
    return [{k: v for k, v in p.items() if k != "part"} for p in sorted(out, key=lambda p: (-p["part"], -p["transfers"], p["address"]))[:most]]


def _top(moves: list[dict], weight: str) -> list[dict]:
    """Up to five counterparties that matter most: flagged ones first, then the largest."""
    whole = sum((m[weight] or 0 for m in moves), Decimal(0))
    return sorted(_people(moves, whole, weight, most=len(moves)), key=lambda p: p["level"] not in ("high", "medium"))[:5]


def _rows(moves: list[dict], weight: str) -> list[dict]:
    """One row per kind of counterparty: what share it has, who is in it, and the transactions that show it."""
    whole = sum((m[weight] or 0 for m in moves), Decimal(0))
    kinds: dict[str, dict] = {}
    for m in moves:
        k = kinds.setdefault(m["category"], {"sum": Decimal(0), "usd": Decimal(0), "transfers": 0, "without_price": 0, "transactions": [], "names": {}, "others": set(), "times": [], "rows": [], "at": {}})
        k["sum"] += m[weight] or 0
        k["usd"] += m["usd"] or 0
        k["transfers"] += 1
        k["without_price"] += m["usd"] is None
        k["others"].add(m["other"])
        k["rows"].append(m)
        k["times"] += [m["time"]] if m["time"] else []
        if m["tx"] and m["tx"] not in k["transactions"] and len(k["transactions"]) < MAX_TRANSACTIONS:
            k["transactions"].append(m["tx"])
            k["at"][m["tx"]] = m["time"]
        if m["name"]:
            named = k["names"].setdefault(m["name"], [Decimal(0), 0])
            named[0] += m[weight] or 0
            named[1] += 1
    parts = sum(k["sum"] > 0 for k in kinds.values())
    rows = [{"category": c, "title": title_of(c), "share_text": check_words.share_text(_share(k["sum"], whole), k["sum"] > 0, parts == 1), "people": _people(k["rows"], whole, weight), "link": link_of(c), "level": level_of(c), "counterparties": len(k["others"]), "first": min(k["times"], default=None), "last": max(k["times"], default=None), "share_pct": _share(k["sum"], whole), "usd": float(round(k["usd"], 2)) if k["without_price"] < k["transfers"] else None,
             "transfers": k["transfers"], "without_price": k["without_price"], "transactions": k["transactions"], "transaction_times": k["at"],
             "entities": [{"name": n, "share_pct": _share(v, whole), "transfers": t} for n, (v, t) in sorted(k["names"].items(), key=lambda x: (-x[1][0], -x[1][1], x[0]))[:MAX_ENTITIES]]}
            for c, k in kinds.items()]
    return sorted(rows, key=lambda r: (LEVELS.index(r["level"]), -(r["share_pct"] or 0), r["title"]))


def _amount(value) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except ArithmeticError:
        return None
    return number if number.is_finite() else None


def _assets(network: str, moves: list[dict]) -> list[dict]:
    """What moved per asset, in its own units. Two contracts with the same name are two assets, and only the issuer's contract is called that."""
    from app.intel.poisoning import _listed_contracts
    kinds: dict[tuple, dict] = {}
    for m in moves:
        k = kinds.setdefault((m["asset"], _identity(str(m["contract"] or ""))), {"asset": m["asset"][:40], "contract": m["contract"], "in": Decimal(0), "out": Decimal(0), "transfers": 0, "priced": 0, "usd": Decimal(0)})
        k[m["direction"]] += m["amount"] or 0
        k["transfers"] += 1
        k["priced"] += m["usd"] is not None
        k["usd"] += m["usd"] or 0
    listed = _listed_contracts()
    return [{"asset": k["asset"], "contract": k["contract"], "identity": "native" if not k["contract"] else "issuer" if _identity(str(k["contract"])) in listed.get((network, k["asset"].upper()), ()) else "unverified", "received": f"{k['in']:f}", "sent": f"{k['out']:f}",
             "transfers": k["transfers"], "without_price": k["transfers"] - k["priced"], "usd": float(round(k["usd"], 2)) if k["priced"] else None} for k in sorted(kinds.values(), key=lambda k: (-k["usd"], -k["transfers"], k["asset"]))][:25]


def moves_of(network: str, symbol: str, address: str, real: list[dict], cp_labels: dict, cp_screens: dict, tiers: dict, prices: dict, now: int | None = None) -> tuple[list[dict], int]:
    """Every settled transfer with another address once, with its value and the kind of its other side. Second: how many named no other address."""
    with localcontext() as ctx:
        ctx.prec = 120
        own, moves, alone = _identity(address), [], 0
        valued = usd_value.apply_prices(network, {"transfers": real}, prices, symbol, now=now or int(time.time()))["rows"] if prices else [{}] * len(real)
        for t, v in zip(real, valued):
            cp = t.get("from_address") if t.get("direction") == "in" else t.get("to_address")
            if not cp or cp == "coinbase" or _identity(str(cp)) == own:
                alone += 1
                continue
            labels = cp_labels.get(cp) or []
            usable = v.get("usd_value") is not None and (v.get("confidence") is None or v["confidence"] >= MIN_PRICE_CONFIDENCE)
            moves.append({"direction": t["direction"], "category": _category(network, cp, labels, (cp_screens.get(cp) or {}).get("classification"), (tiers or {}).get(cp)),
                          "usd": Decimal(str(v["usd_value"])) if usable else None, "count": Decimal(1), "tx": t.get("tx_hash"), "other": cp, "time": t.get("timestamp"), "block": t.get("block"),
                          "asset": str(t.get("asset") or symbol), "contract": t.get("contract"), "amount": _amount(t.get("amount")), "name": _name(labels, cp_screens.get(cp))})
    return moves, alone


def exposure(network: str, symbol: str, address: str, real: list[dict], cp_labels: dict, cp_screens: dict, tiers: dict, prices: dict, now: int | None = None) -> dict:
    """Every transfer once, by the kind of its other side. ``prices``: latest quotes by coin (usd_value.coin_key)."""
    with localcontext() as ctx:
        ctx.prec = 120
        moves, alone = moves_of(network, symbol, address, real, cp_labels, cp_screens, tiers, prices, now)
        priced = [m for m in moves if m["usd"] is not None]
        by_value = sum((m["usd"] for m in priced), Decimal(0)) > 0
        weight = "usd" if by_value else "count"
        sides = {"all": _rows(moves, weight), "incoming": _rows([m for m in moves if m["direction"] == "in"], weight), "outgoing": _rows([m for m in moves if m["direction"] == "out"], weight)}
        shade: dict[str, int] = {}
        for r in sides["all"]:                                                # a kind keeps its colour in every view
            shade[r["category"]] = sum(1 for q in sides["all"][:sides["all"].index(r)] if q["level"] == r["level"])
        for r in (r for rows in sides.values() for r in rows):
            r["shade"] = min(shade[r["category"]], 3)
        levels = [{"level": x, "title": LEVEL_TITLES[x], "share_pct": round(sum(r["share_pct"] or 0 for r in sides["all"] if r["level"] == x), 2), "transfers": sum(r["transfers"] for r in sides["all"] if r["level"] == x)} for x in LEVELS]
        named = [r for r in sides["all"] if r["level"] not in ("unknown", "contract")]
        return {"basis": "value" if by_value else "transfers", "transfers": len(moves), "without_price": len(moves) - len(priced) if by_value else None,
                "total_usd": float(round(sum((m["usd"] for m in priced), Decimal(0)), 2)) if by_value else None, **sides, "levels": [x for x in levels if x["transfers"]], "alone": alone, "assets": _assets(network, moves), "top": _top(moves, weight), "priced": len(priced), "counterparties": len({m["other"] for m in moves}),
                "identified_pct": round(sum(r["share_pct"] or 0 for r in named), 2) if moves else None,
                "risky_pct": {k: round(sum(r["share_pct"] or 0 for r in sides[k] if r["level"] in ("high", "medium")), 2) if sides[k] else None for k in sides},
                "risky_means": "Flagged covers: " + ", ".join(TITLES[c][0].lower() + TITLES[c][1:] for c in TITLES if c in HIGH_RISK_CATEGORIES) + ", and addresses on your own lists.",
                "basis_note": ("Shares go by transferred value at the market prices of the screening time (DefiLlama)." + (f" {count(len(moves) - len(priced), 'transfer')} without a reliable price {'is' if len(moves) - len(priced) == 1 else 'are'} listed and not in the shares." if len(priced) < len(moves) else "")
                               if by_value else "Shares go by the number of transfers, because no market price was available.") if moves else "No transfer with another address was available, so there is no exposure to show.",
                "note": NO_LABEL}


def entity(network: str, address: str, labels: list[dict]) -> dict:
    """What a source calls the address, if any does. The type of a contract and a freeze are facts about it and no name."""
    strength = ("OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED", "PUBLICLY REPORTED")
    rank = lambda l: strength.index(l["classification"]) if l.get("classification") in strength else len(strength)  # noqa: E731
    named = sorted((l for l in labels if l.get("category") != FREEZE and (l.get("entity") or l.get("label"))), key=rank)
    best, code = named[0] if named else None, address_index.short(network, address)
    warnings = [{"category": l["category"], "level": level_of(l["category"]), "title": title_of(l["category"]), "label": str(l.get("label") or "")[:200], "classification": l.get("classification"), "source": l.get("source")} for l in sorted(labels, key=rank) if l.get("category") in HIGH_RISK_CATEGORIES]
    return {"known": best is not None, "name": str(best.get("entity") or best.get("label")).removeprefix("OFAC SDN: ")[:120] if best else None, "category": title_of(str(best["category"]).lower()) if best and best.get("category") else None,
            "classification": best.get("classification") if best else None, "source": best.get("source") if best else None, "contract_type": code["title"] if code else None, "warnings": warnings[:5],
            "text": None if best else "No label"}


FREEZE_COINS = {"tron": "USDT", "ethereum": "USDT and USDC"}


def freeze_part(network: str, live: dict | None, events: list[dict], read_at: str | None, asked: bool = True) -> dict:
    """What the issuer's contract says now, apart from what its events say about the past. Neither stands in for the other."""
    from app.intel import issuer_freezes
    coins = FREEZE_COINS.get(network)
    if not coins:
        return {"state": "not_applicable", "coins": None, "tokens": [], "read_at": None, "text": "No issuer contract can be read on this network."}
    past = {r["token"]: r for r in events}
    now = {c["token"]: c for c in (live or {}).get("checks") or [{"token": t, "issuer": issuer_freezes.issuer(network, t), "contract": None, "frozen": None} for t in coins.split(" and ")]}
    tokens = [{"token": t, "issuer": c["issuer"], "contract": c["contract"], "now": {True: "frozen", False: "not_frozen"}.get(c["frozen"], "unknown"),
               "frozen_on": issuer_freezes.moment((e := past.get(t) or {}).get("frozen_at")), "frozen_tx": e.get("frozen_tx"), "frozen_url": issuer_freezes.TX_PAGES[network] + e["frozen_tx"] if e.get("frozen_tx") else None,
               "released_on": issuer_freezes.moment(e.get("released_at")), "destroyed_on": issuer_freezes.moment(e.get("destroyed_at"))} for t, c in now.items()]
    frozen, silent = [t["token"] for t in tokens if t["now"] == "frozen"], [t["token"] for t in tokens if t["now"] == "unknown"]
    state = "frozen" if frozen else "unknown" if silent else "not_frozen"
    text = (f"{' and '.join(frozen)} {'is' if len(frozen) == 1 else 'are'} frozen at this address by the issuer." if frozen else
            ("Not requested for this screening." if not asked else f"The {' and '.join(silent)} contract did not answer.") if silent else f"The {coins} contract{'s' if ' and ' in coins else ''} reported no freeze.")
    return {"state": state, "coins": coins, "tokens": tokens, "read_at": read_at if live else None, "text": text, "asked": asked}


def safety(network: str, items: list[dict], freeze: dict, family: str) -> dict:
    """What can cost money beside the score: a freeze by the issuer, copies of known tokens, and addresses made to be mistaken for a real one."""
    from app.intel.poisoning import is_noise
    from app.intel.recipient_check import token_safety
    fake = token_safety(network, items)["warnings"]
    alike = sorted({str(t.get("to_address") if t.get("direction") == "out" else t.get("from_address")) for t in items if "lookalike_address" in (t.get("flags") or [])})
    return {"freeze": freeze, "left_out": sum(is_noise(t) for t in items),
            "fake_tokens": [{"asset": str(w["asset"])[:40], "contract": w["contract"], "text": w["text"], "transfers": w["transfers"]} for w in fake[:5]], "fake_token_count": len(fake), "lookalikes": alike[:5], "lookalike_count": len(alike),
            "network_note": "The same address can be used on every EVM network. This result covers one network only." if family == "EVM" else None}


def iso_day(value: str | None) -> str | None:
    """OFAC writes 12/18/2026; a reader in another country would take 05/06 for another day."""
    parts = str(value or "").split("/")
    return f"{parts[2]}-{parts[0]}-{parts[1]}" if len(parts) == 3 and all(p.isdigit() for p in parts) and len(parts[2]) == 4 else value or None


def list_part(dataset: dict | None, stale: bool, screened_at: str) -> dict:
    """Which edition was used, when it was received, and whether anybody can say that it was the newest. A fresh download does not prove that."""
    d = dataset or {}
    out = {"available": dataset is not None, "stale": stale, "published": iso_day(d.get("publish_date")), "version": d.get("id"), "source": d.get("source"), "retrieved_at": d.get("retrieved_at"), "age_days": None}
    if dataset is None:
        return {**out, "freshness": "none", "text": "No edition of the list was available."}
    if stale:
        return {**out, "freshness": "stale", "text": f"AMLPro last received the list on {day(out['retrieved_at'])}. It is out of date, so an absent match proves nothing."}
    try:
        out["age_days"] = (date.fromisoformat(screened_at[:10]) - date.fromisoformat(out["published"])).days
    except (TypeError, ValueError):
        return {**out, "freshness": "undated", "text": "The edition states no readable date, so its age is not known."}
    if out["age_days"] > EDITION_DAYS:
        return {**out, "freshness": "unconfirmed", "text": f"It was {out['age_days']} days old at screening; that no newer one existed is not confirmed."}
    return {**out, "freshness": "recent", "text": f"It was {count(out['age_days'], 'day')} old at screening."}


def _row(name: str, state: str, detail: str) -> dict:
    return {"name": name, "state": state, "done": state in (DONE, PARTIAL), "detail": detail}


def list_row(listed: dict) -> dict:
    if not listed["available"]:
        return _row("Sanctions list", NOT_HERE, listed["text"])
    note = {"recent": "", "unconfirmed": " That it was the newest one is not confirmed.", "stale": " It is out of date.", "undated": " It states no date."}[listed["freshness"]]
    return _row("Sanctions list", PARTIAL if listed["stale"] else DONE, f"OFAC SDN List, edition {day(listed['published'])}.{note}")


def _checked(listed: dict, sample: dict, labels: int, hops: dict, freeze: dict) -> list[dict]:
    """What the result covers. Nothing that was skipped, cut short or failed may look finished."""
    tx, n = count(sample.get("transactions") or 0, "transaction"), count(sample["transfers"], "transfer")
    history = (_row("Transaction history", FAILED, "The transactions could not be read.") if sample.get("asked", True) else _row("Transaction history", NOT_ASKED, "Transactions were not requested.")) if not sample["read"] else \
        _row("Transaction history", DONE, f"{tx} with {n}: the full history.") if sample["complete"] else _row("Transaction history", PARTIAL, f"Latest {tx} with {n}. " + ("Then the source stopped answering." if sample.get("stopped") else "Earlier activity is outside this check."))
    issuer = _row("Issuer freeze", {"frozen": DONE, "not_frozen": DONE, "unknown": FAILED if freeze.get("asked") else NOT_ASKED, "not_applicable": NOT_HERE}[freeze["state"]], freeze["text"] + (f" Read at {moment(freeze['read_at'])}." if freeze["read_at"] else ""))
    return [list_row(listed), issuer, _row("Labels", DONE, f"{count(labels, 'label')} on this address; counterparties compared with AMLPro's labels."), history, _row("Two-hop check", hops["state"], hops["text"])]


def hops_part(state: str | None, found: int, seen: dict | None) -> dict:
    """The check beyond the direct counterparties. One that met its limit is partial, never "nothing found"."""
    n = (seen or {}).get("addresses")
    where = f" {n} addresses were seen." if n else ""
    flagged = f"{count(found, 'flagged address').replace('addresss', 'addresses')} within two hops." if found else "No flagged address within two hops."
    return {"read": {"state": DONE, "note": f"{found} flagged", "text": flagged + where}, "limit": {"state": PARTIAL, "note": "address limit reached", "text": f"Stopped at its address limit; paths beyond it were not reviewed.{where}" + (f" {flagged}" if found else "")},
            "not_needed": {"state": SKIPPED, "note": "direct finding decides", "text": "Skipped, because a direct finding already decides the rating."}, "failed": {"state": FAILED, "note": "source did not answer", "text": "The paths could not be read."}}.get(
                state, {"state": NOT_ASKED, "note": "direct transfers only", "text": "Not requested for this screening."})


MINIMUM_RULES = (("Confirmed sanctions match", "sanctions match"), ("Direct transfer with a sanctioned", "direct transfer with a sanctioned address"), ("Own label Frozen by", "freeze by the issuer"), ("Own label", "risk label on the address itself"), ("Possible sanctions match", "possible sanctions match"),
                 ("Direct transfer with a high-risk", "direct transfer with a flagged address"), ("Many high-risk", "many flagged counterparties"))


def rating(score: dict, checked: list[dict]) -> dict:
    """How the number came about: the sum of the parts, the minimum that a rule set, and whether the data behind it was complete."""
    base = (score.get("sensitivity") or {}).get("weighted_average")
    rule = (score["overrides"] or [None])[-1]                                                     # the last rule that raised the score is the one that holds
    minimum = {"points": score["score"], "rule": next((name for start, name in MINIMUM_RULES if rule.startswith(start)), "rule of the model")} if rule and score["score"] is not None and base is not None and base < score["score"] else None
    return {"state": "insufficient" if score["score"] is None else "partial" if any(c["state"] in (PARTIAL, FAILED) and c["name"] != "Sanctions list" for c in checked) else "complete", "base": base if base is not None else score["score"], "minimum": minimum}


def sanctions_part(sanc: dict, listed: dict) -> dict:
    """The address's own result on the official lists. A match of a counterparty is exposure and stands there, never here."""
    matches = [{"result": title, "name": m.get("entity_name"), "list": m.get("source"), "programs": m.get("programs") or [], "currency": m.get("currency_code"), "url": m.get("source_url"), "listed_networks": m.get("listed_networks") or [],
                **entry_of(m)} for kind, title in (("confirmed", "Exact match"), ("potential", "Possible match"), ("historical", "Listed in the past")) for m in sanc.get(kind) or []]
    return {"classification": sanc["classification"] if listed.get("available") else "Insufficient data", "matches": matches[:10], "list": listed}


def entry_of(match: dict) -> dict:
    """The official record of this party, and since when an archive of the list holds the address."""
    uid = str(match.get("entity_uid") or "")
    ofac = "OFAC" in str(match.get("source") or "")
    return {"uid": uid or None, "entry_url": f"https://sanctionssearch.ofac.treas.gov/Details.aspx?id={uid}" if ofac and uid.isdigit() else None, "since": listing_dates.entry(str(match.get("address") or "")) if ofac else None}


# What a pattern means: (title, what was observed, why it matters, what else can explain it).
PATTERNS = {
    "rapid_movement": ("Funds forwarded quickly", lambda n: f"At least 90% of an incoming amount left within 60 minutes, {count(n, 'time')}.", "Typical of wallets that only pass funds on.", "Payment services, traders and trading programs do the same."),
    "splitting": ("Funds sent to many recipients", lambda n: f"Five or more recipients at once or within 60 minutes of a receipt, {count(n, 'time')}.", "Splitting can hide the size of a payment.", "Payroll, airdrops and exchange payouts look the same."),
    "consolidation": ("Funds collected from many senders", lambda n: f"Five or more senders within 24 hours before a payment out, {count(n, 'time')}.", "Also seen with fraud proceeds and mule wallets.", "Merchants, donation addresses and exchanges collect this way."),
    "peel_chain_like": ("Small amounts peeled off", lambda n: f"{count(n, 'payment')} split off a small amount and moved the large rest on.", "Long chains of this kind blur a trail.", "An ordinary Bitcoin payment with change looks the same."),
    "dormant_activation": ("Active again after a long pause", lambda n: f"Activity resumed after at least 180 quiet days, {count(n, 'time')}.", "A wallet that wakes up can have changed hands.", "Long-term holders show the same pattern."),
    "unusual_frequency": ("Many transfers in a short time", lambda n: f"Peak of {count(n, 'transfer')} within 24 hours.", "Points to a service or a program.", "Busy merchants and trading programs reach this level."),
    "repeated_counterparty": ("Recurring counterparties", lambda n: f"{n} {'counterparty' if n == 1 else 'counterparties'} with five or more transfers.", "Shows an established relation.", "A supplier, an exchange account or a second own wallet."),
    "high_volume": ("Amounts far above the usual", lambda n: f"{count(n, 'transfer')} above ten times the median of this wallet.", "An amount outside the usual range needs a reason.", "A sale, a loan or a move to another wallet."),
    "possible_layering": ("Possible layering", lambda n: "Quick forwarding and many recipients in the same period.", "Together these are a known layering sign.", "A busy payment service shows both."),
}


def cohort(found: dict | None, network: str) -> dict | None:
    """The wallets that the patterns were measured on. Another network gets no percentage: what was not measured there is not claimed."""
    from app.intel import behaviour
    if not found or network not in behaviour.ORDINARY:
        return None
    return {"wallets": 100, "network": behaviour.NETWORK_NAME[network], "measured": "2026-12-25", "rules": found.get("methodology_version"), "report": "docs/benchmarks/behaviour" + ("" if network == "bitcoin" else f"_{network}") + ".json"}


def _behaviour(found: dict | None, network: str, when: dict) -> list[dict]:
    """The observed patterns with the transactions that show them and the share of ordinary wallets that show them too."""
    out = []
    for i in (found or {}).get("indicators") or []:
        if not i["triggered"]:
            continue
        title, seen, why, other = PATTERNS.get(i["id"], (i["title"], lambda _n, text=str(i["calculation"]): text, "", ""))
        n = sum(int(x) for x in re.findall(r"\d+", str(i["calculation"]).split(" with ")[0].split(" in ")[0])[:2])
        shown = _transaction_hashes(i["evidence"])
        times = sorted(when[h] for h in shown if when.get(h))
        out.append({"id": i["id"], "title": title, "observed": seen(n), "why": why, "other_reasons": other, "rule": str(i["rule"])[:400], "transactions": shown[:5],
                    "first": times[0] if times else None, "last": times[-1] if times else None, "ordinary_percent": (found.get("ordinary_percent") or {}).get(i["id"]) if cohort(found, network) else None})
    return out[:9]


def _explained(text: str, found: dict | None) -> str:
    """The reason of a factor without the names that the program uses for the patterns."""
    for i in (found or {}).get("indicators") or []:
        text = text.replace(i["id"], (PATTERNS[i["id"]][0] if i["id"] in PATTERNS else i["title"]).lower())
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


def reconcile(sample: dict, x: dict) -> dict:
    """From the transactions that were read to the transfers in the percentages, so that two different counts explain each other."""
    left = sample.get("left_out") or {}
    rows = sample.get("rows", sample["transfers"])
    return {"transactions": sample.get("transactions"), "rows": rows, "no_value_or_copied_name": left.get("noise", 0), "not_settled": left.get("unsettled", 0), "not_readable": left.get("unreadable", 0), "no_other_address": rows - sum(left.values()) - x["transfers"],
            "analysed": x["transfers"], "priced": x["priced"], "without_price": x["transfers"] - x["priced"],
            "unpriced_assets": [{"asset": a["asset"], "transfers": a["without_price"], "received": a["received"], "sent": a["sent"]} for a in x["assets"] if a["without_price"]][:5]}


def build(*, network: str, address: str, symbol: str, score: dict, real: list, labels: list, cp_labels: dict, cp_screens: dict, tiers: dict, prices: dict, sanc: dict, dataset: dict | None, stale: bool, sample: dict,
          indirect: str | None, screened_at: str, behaviour: dict | None = None, balance: dict | None = None, trace_exposure: dict | None = None, hops_seen: dict | None = None, items: list | None = None, freeze: dict | None = None,
          freeze_events: list | None = None, freeze_asked: bool = True, family: str = "", network_name: str = "", purpose: str = "general") -> dict:
    factors = sorted((f for f in score["factors"] if f["available"] and f.get("contribution")), key=lambda f: -f["contribution"])[:MAX_FACTORS]
    parts, listed = exposure(network, symbol, address, real, cp_labels, cp_screens, tiers, prices), list_part(dataset, stale, screened_at)
    service = any(l.get("category") in SERVICE_CATEGORIES and l.get("classification") in ("OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED") for l in labels)
    held, further = freeze_part(network, freeze, freeze_events or [], screened_at, freeze_asked), _indirect(trace_exposure)
    hops = hops_part(indirect, len(further), hops_seen)
    checked = _checked(listed, sample, len(labels), hops, held)
    check = {"methodology": METHODOLOGY, "purpose": purpose, "purpose_title": next_step.PURPOSES[purpose], "symbol": symbol, "network": network, "address": address, "score": score["score"], "band": score["band"], "rating": rating(score, checked), "score_method": score["methodology_version"], "inputs_sha256": score.get("inputs_sha256"),
             "factors": [{"factor": f["factor"], "points": round(f["contribution"], 1), "explanation": _explained(f["explanation"], behaviour)} for f in factors], "minimum_rules": score["overrides"],
             "firmness": (score.get("sensitivity") or {}).get("text"), "disclaimer": score["disclaimer"], "entity": entity(network, address, labels), "own_service": service, "sanctions": sanctions_part(sanc, listed),
             "exposure": parts, "reconciliation": reconcile(sample, parts), "indirect": further, "indirect_state": indirect or "not_asked", "hops": hops, "behaviour": [] if service else _behaviour(behaviour, network, {t["tx_hash"]: str(t["timestamp"]) for t in real if t.get("tx_hash") and t.get("timestamp")}), "behaviour_read": bool(behaviour) and sample["read"], "cohort": cohort(behaviour, network),
             "balance": balance_part(network, symbol, balance, prices), "checked": checked, "sample": sample, "network_name": network_name or network,
             "safety": safety(network, items or [], held, family), "score_parts": [{k: f.get(k) for k in ("factor", "weight", "score", "contribution", "available")} for f in score["factors"]]}
    exact = next((m for m in check["sanctions"]["matches"] if m["result"] == "Exact match" and m["name"]), None)
    if exact and not check["entity"]["known"]:
        check["entity"].update(known=True, name=exact["name"], category=TITLES["sanctioned"], classification="OFFICIALLY CONFIRMED", source=exact["list"], text=None)
    check["findings"] = check_words.findings(check)
    check["main_findings"] = min(max(5, sum(f["level"] == "high" for f in check["findings"])), len(check["findings"]))      # a serious finding is never behind "more"
    check["lead"], check["why"], check["dates"] = check_words.lead(check), check_words.why(check), check_words.dates(check, screened_at)
    check["headline"] = f"{check['lead']['title']}. {check['lead']['text']}"
    situation, facts = check_words.situation_of(check)
    check["next_step"] = next_step.wallet(situation, purpose, **facts)
    check["p2p"] = check_words.p2p(check, network, items or [], {a for a, xs in cp_labels.items() if any(l.get("category") in SERVICE_CATEGORIES for l in xs)})
    parts["words"], check["reconciliation"]["text"], check["title"], check["figures"], check["now_past"] = check_words.sides(parts), check_words.reconciled(check), check_words.title(check), check_words.figures(check), check_words.now_and_past(check)
    check["links"] = check_words.links(check["sanctions"]["matches"], [{"text": f"Open the {t['token']} freeze transaction", "url": t["frozen_url"]} for t in held["tokens"]])
    check["statuses"], check["cards"], check["explained"], check["coverage"], check["evidence"] = check_words.statuses(check), check_words.cards(check), check_words.explained(check), check_words.coverage_lines(check), check_words.evidence(check, network)
    check["primary"], check["identity"], check["holdings"], check["address_url"] = check_words.primary(check), check_words.identity(check), check_words.holdings(check), check_words.address_page(network, address)
    check["sources"] = check_words.sources(check, "values at screening-time prices (DefiLlama)" if parts["basis"] == "value" else None)
    return check


def price_keys(network: str, symbol: str, real: list[dict]) -> list[str]:
    """The coins to ask for, the most used first."""
    counts: dict[str, int] = {}
    for t in real:
        if key := usd_value.coin_key(network, t, symbol):
            counts[key] = counts.get(key, 0) + 1
    return sorted(counts, key=lambda k: -counts[k])[:usd_value.MAX_ASSETS]
