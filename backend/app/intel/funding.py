"""First funder and exchange endpoints for a wallet (roadmap S3.22.01, S3.22.04).

First funder: the sender of the earliest incoming transfer AMLPro read. It is called the first funder only when the
whole history was read; otherwise it is the earliest funder in the sample and says so. Its labels and sanctions
result are shown with it. Funding a wallet does not show who controls it.

Exchange endpoints: counterparties labelled as an exchange, with a confidence that comes only from the labels
themselves (classification, stated confidence, number of independent sources). Sending to an exchange never lowers
risk; the confidence is about whether the endpoint really is the exchange, so an investigator knows where to send a
preservation or information request.
"""
from app.intel.poisoning import _identity
from app.intel.burn_addresses import is_nobody
from app.intel.exposure_breakdown import SANCTION_HITS

STRONG = {"OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED"}


def first_funder(items: list[dict], address: str, complete: bool, cp_labels: dict, cp_screens: dict) -> dict | None:
    own = _identity(address)
    ins = [t for t in items if t.get("direction") == "in" and t.get("timestamp") and t.get("from_address")
           and _identity(str(t["from_address"])) != own and not is_nobody(t["from_address"])]  # newly created tokens have no funder
    if not ins:
        return None
    t = min(ins, key=lambda x: str(x["timestamp"]))
    cp = t["from_address"]
    sanc = (cp_screens.get(cp) or {}).get("classification")
    return {"address": cp, "tx_hash": t.get("tx_hash"), "timestamp": t["timestamp"], "amount": t.get("amount"), "asset": t.get("asset"),
            "scope": "first funder (full history read)" if complete else "earliest funder in the sample (history not fully read)",
            "labels": [{"label": l.get("label"), "category": l.get("category"), "source": l.get("source")} for l in cp_labels.get(cp, [])],
            "sanctions": sanc, "sanctions_match": sanc in SANCTION_HITS,
            "note": "Who funded a wallet first is a lead for tracing; it does not show who owns or controls the wallet."}


def endpoint_confidence(labels: list[dict]) -> tuple[str, str]:
    ex = [l for l in labels if str(l.get("category")) == "exchange"]
    sources = {str(l.get("source") or "") for l in ex}
    if any(l.get("classification") in STRONG for l in ex) or len(sources) >= 2:
        return "high", f"{len(sources)} source(s); strongest: {max((l.get('classification') or '' for l in ex), key=lambda c: c in STRONG)}"
    if any(l.get("confidence") in ("high", "medium") for l in ex):
        return "medium", "one source with stated medium/high confidence"
    return "low", "one low-confidence or unverified source"


def exchange_endpoints(items: list[dict], address: str, cp_labels: dict) -> list[dict]:
    own, agg = _identity(address), {}
    for t in items:
        d = t.get("direction")
        cp = t.get("from_address") if d == "in" else t.get("to_address") if d == "out" else None
        if not cp or _identity(str(cp)) == own or not any(str(l.get("category")) == "exchange" for l in cp_labels.get(cp, [])):
            continue
        a = agg.setdefault(cp, {"address": cp, "in": 0, "out": 0, "assets": set()})
        a[d] += 1
        a["assets"].add(str(t.get("asset") or "?"))
    out = []
    for cp, a in agg.items():
        level, why = endpoint_confidence(cp_labels[cp])
        names = sorted({str(l.get("entity") or l.get("label")) for l in cp_labels[cp] if str(l.get("category")) == "exchange"})
        out.append({"address": cp, "exchange": names[:3], "deposits_from_wallet": a["out"], "withdrawals_to_wallet": a["in"],
                    "assets": sorted(a["assets"]), "confidence": level, "basis": why})
    return sorted(out, key=lambda x: (-(x["deposits_from_wallet"] + x["withdrawals_to_wallet"]), x["address"]))


def destination_priority(items: list[dict], address: str, cp_labels: dict, cp_screens: dict, limit: int = 10) -> dict:
    """S3.22.07: which outgoing destinations to look at first, with every point explained. Points are a work order for
    the investigator, not a risk score: value share (up to 40 per asset), a sanctions match (50) or high-risk label (30),
    an exchange endpoint where funds may be frozen or requested (20), an unlabelled destination still to identify (10)
    and recency (10 if it is among the latest quarter of outgoing transfers)."""
    from app.intel.exposure_breakdown import category

    own = _identity(address)
    outs = [t for t in items if t.get("direction") == "out" and t.get("to_address") and _identity(str(t["to_address"])) != own]
    if not outs:
        return {"destinations": [], "note": "No outgoing transfers in the sample."}
    totals: dict[str, float] = {}
    for t in outs:
        totals[str(t.get("asset") or "?")] = totals.get(str(t.get("asset") or "?"), 0.0) + _amt(t.get("amount"))
    recent_cut = sorted(str(t.get("timestamp") or "") for t in outs)[int(len(outs) * 0.75)]
    agg: dict[str, dict] = {}
    for t in outs:
        cp, asset, v = t["to_address"], str(t.get("asset") or "?"), _amt(t.get("amount"))
        a = agg.setdefault(cp, {"share": {}, "transfers": 0, "recent": False, "last": ""})
        a["share"][asset] = a["share"].get(asset, 0.0) + (v / totals[asset] if totals[asset] else 0.0)
        a["transfers"] += 1
        a["recent"] |= str(t.get("timestamp") or "") >= recent_cut
        a["last"] = max(a["last"], str(t.get("timestamp") or ""))
    ranked = []
    for cp, a in agg.items():
        labels = cp_labels.get(cp, [])
        cat = category(labels, (cp_screens.get(cp) or {}).get("classification"))
        top_asset, top_share = max(a["share"].items(), key=lambda kv: kv[1])
        reasons = [(round(40 * top_share), f"{round(100 * top_share, 1)}% of outgoing {top_asset} value")]
        if cat == "sanctioned":
            reasons.append((50, "sanctions list match"))
        elif cat not in ("service", "other-labelled", "unknown"):
            reasons.append((30, f"high-risk label: {cat}"))
        if any(str(l.get("category")) == "exchange" for l in labels):
            reasons.append((20, "exchange endpoint: funds may be frozen or an information request sent"))
        if cat == "unknown":
            reasons.append((10, "not yet identified"))
        if a["recent"]:
            reasons.append((10, "among the most recent outgoing transfers"))
        ranked.append({"address": cp, "points": sum(p for p, _ in reasons), "category": cat, "transfers": a["transfers"],
                       "last_sent": a["last"] or None, "reasons": [f"+{p} {r}" for p, r in reasons if p]})
    ranked.sort(key=lambda x: (-x["points"], x["address"]))
    return {"destinations": ranked[:limit], "of": len(ranked),
            "note": "An order of work for the investigator, not a risk score. Points are listed so the order can be checked."}


def _amt(v):
    try:
        return max(float(v), 0.0)
    except (TypeError, ValueError):
        return 0.0
