"""First funder and exchange endpoints for a wallet (roadmap S3.22.01, S3.22.04).

First funder: the sender of the earliest incoming transfer AMLPro read. It is called the first funder only when the
whole history was read; otherwise it is the earliest funder in the sample and says so. Its labels and sanctions
result are shown with it. Funding a wallet does not show who controls it.

Exchange endpoints: counterparties labelled as an exchange, with a confidence that comes only from the labels
themselves (classification, stated confidence, number of independent sources). Sending to an exchange never lowers
risk; the confidence is about whether the endpoint really is the exchange, so an investigator knows where to send a
preservation or information request.
"""
from app.intel.exposure_breakdown import SANCTION_HITS

STRONG = {"OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED"}


def first_funder(items: list[dict], address: str, complete: bool, cp_labels: dict, cp_screens: dict) -> dict | None:
    own = address.lower()
    ins = [t for t in items if t.get("direction") == "in" and t.get("timestamp") and t.get("from_address")
           and str(t["from_address"]).lower() != own]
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
    own, agg = address.lower(), {}
    for t in items:
        d = t.get("direction")
        cp = t.get("from_address") if d == "in" else t.get("to_address") if d == "out" else None
        if not cp or str(cp).lower() == own or not any(str(l.get("category")) == "exchange" for l in cp_labels.get(cp, [])):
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
