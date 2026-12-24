"""Where the traced funds went: labelled destinations of a forward trace, grouped by category and entity.

Built only from the trace's own edges and labels. For each labelled address reached by the trace it sums the
value the traced edges sent into it, per asset, and states that share against what the seed sent out in the
first hop. This is a flow summary, not taint analysis: an address can receive unrelated funds through the same
transfers, and unlabelled addresses are listed separately rather than guessed.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation

from app.chains.base import rounded

NOTE = ("Sums of traced transfers into labelled addresses, compared with what the seed sent in the first hop. "
        "Not taint-adjusted: a destination can also receive unrelated funds, and amounts can be counted at more than "
        "one hop. Use it to decide where to send preservation requests, then confirm each deposit transaction.")


def _dec(v) -> Decimal | None:
    try:
        return Decimal(str(v)) if v not in (None, "") else None
    except InvalidOperation:
        return None


def _fmt(d: Decimal) -> str:
    text = format(rounded(d, 8), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def summarise(trace: dict) -> dict:
    seed = trace.get("seed")
    if trace.get("direction") != "forward":
        return {"available": False, "reason": "Destinations are summarised for forward traces only.", "categories": []}
    nodes = {n["address"]: n for n in trace.get("nodes", [])}
    sent = defaultdict(Decimal)
    for e in trace.get("edges", []):
        amt = _dec(e.get("amount"))
        if amt is not None and e.get("from") == seed and e.get("hop") == 1:
            sent[e.get("asset") or "?"] += amt
    inbound = defaultdict(lambda: defaultdict(Decimal))
    deposits = defaultdict(list)
    for e in trace.get("edges", []):
        amt = _dec(e.get("amount"))
        to = e.get("to")
        if amt is None or to == seed or to not in nodes:
            continue
        inbound[to][e.get("asset") or "?"] += amt
        deposits[to].append({"tx_hash": e.get("tx_hash"), "asset": e.get("asset"), "amount": e.get("amount"),
                             "timestamp": e.get("timestamp"), "hop": e.get("hop")})
    cats: dict[str, dict] = {}
    unlabelled_endpoints = 0
    for addr, per_asset in inbound.items():
        node = nodes[addr]
        labels = node.get("labels") or []
        if not labels:
            if not node.get("expanded"):
                unlabelled_endpoints += 1
            continue
        top = labels[0]
        category = top.get("category") or "other"
        entity = top.get("label") or category
        c = cats.setdefault(category, {"category": category, "received": defaultdict(Decimal), "entities": {}})
        ent = c["entities"].setdefault(entity, {"entity": entity, "received": defaultdict(Decimal), "addresses": [],
                                               "source": top.get("source") or top.get("source_name")})
        for asset, amt in per_asset.items():
            c["received"][asset] += amt
            ent["received"][asset] += amt
        ent["addresses"].append({"address": addr, "hop": node.get("hop"), "sanctions": node.get("sanctions"),
                                 "deposits": sorted(deposits[addr], key=lambda d: str(d.get("timestamp") or ""))[:20]})

    def amounts(received: dict) -> list[dict]:
        out = []
        for asset, amt in sorted(received.items(), key=lambda kv: -kv[1]):
            base = sent.get(asset)
            share = round(float(amt / base * 100), 1) if base and base > 0 else None
            out.append({"asset": asset, "amount": _fmt(amt), "share_of_sent": share})
        return out

    categories = []
    for c in cats.values():
        entities = [{"entity": e["entity"], "received": amounts(e["received"]), "source": e["source"],
                     "addresses": e["addresses"]} for e in c["entities"].values()]
        entities.sort(key=lambda e: -(e["received"][0]["share_of_sent"] or 0) if e["received"] else 0)
        categories.append({"category": c["category"], "received": amounts(c["received"]), "entities": entities})
    categories.sort(key=lambda c: -(c["received"][0]["share_of_sent"] or 0) if c["received"] else 0)
    return {"available": True, "seed_sent": [{"asset": a, "amount": _fmt(v)} for a, v in sent.items()],
            "categories": categories, "unlabelled_endpoints": unlabelled_endpoints, "note": NOTE}
