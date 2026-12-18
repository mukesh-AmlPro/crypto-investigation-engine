"""Direct counterparty exposure percentages with stated denominators (roadmap S7.16.01-.03).

Every sampled transfer is put in exactly one category, so nothing is counted twice: sanctioned (list match) first,
then the highest-weight high-risk label, then service (exchange, bridge, DeFi, custodian), then other labelled,
then unknown. Shares are computed separately for source of funds (incoming) and use of funds (outgoing), and per
asset, because amounts of different assets cannot be added without prices. Each share states its denominator, the
period covered and how much of the value is unknown. Exchange or other service context never lowers any share or
the risk score; it is shown as its own category only. Direct (1-hop) only; indirect exposure needs a trace.
"""
from app.intel.risk import HIGH_RISK_CATEGORIES, SERVICE_CATEGORIES

METHODOLOGY = "exposure-breakdown-1 (2026-12-18)"
SANCTION_HITS = ("Confirmed sanctions address match", "Potential match")


def _amt(v):
    try:
        return max(float(v), 0.0)
    except (TypeError, ValueError):
        return 0.0


def category(labels: list[dict], sanction: str | None) -> str:
    if sanction in SANCTION_HITS:
        return "sanctioned"
    cats = [str(l.get("category") or "").lower() for l in labels or []]
    risky = sorted((c for c in cats if c in HIGH_RISK_CATEGORIES and c != "sanctioned"), key=lambda c: -HIGH_RISK_CATEGORIES[c])
    if risky:
        return risky[0]
    if any(c in SERVICE_CATEGORIES for c in cats):
        return "service"
    return "other-labelled" if cats else "unknown"


def breakdown(items: list[dict], address: str, cp_labels: dict, cp_screens: dict, tiers: dict | None = None) -> dict:
    own = address.lower()
    out = {"source_of_funds": {}, "use_of_funds": {}}
    times = []
    for t in items:
        d = t.get("direction")
        if d not in ("in", "out"):
            continue
        cp = t.get("from_address") if d == "in" else t.get("to_address")
        if not cp or str(cp).lower() == own:
            continue
        cat = category(cp_labels.get(cp, []), (cp_screens.get(cp) or {}).get("classification"))
        if tiers and cp in tiers and cat in ("service", "other-labelled", "unknown"):  # S7.16.04: workspace tiers only raise
            cat = f"workspace-{tiers[cp]['tier']}"
        side = out["source_of_funds" if d == "in" else "use_of_funds"].setdefault(str(t.get("asset") or "?"), {"total": 0.0, "transfers": 0, "by_category": {}})
        v = _amt(t.get("amount"))
        side["total"] += v
        side["transfers"] += 1
        c = side["by_category"].setdefault(cat, {"value": 0.0, "transfers": 0})
        c["value"] += v
        c["transfers"] += 1
        if t.get("timestamp"):
            times.append(str(t["timestamp"]))
    for side in out.values():
        for asset, s in side.items():
            tot = s["total"]
            for c in s["by_category"].values():
                c["share_pct"] = round(100 * c["value"] / tot, 2) if tot else None
                c["value"] = round(c["value"], 8)
            s["total"] = round(tot, 8)
            s["denominator"] = f"all sampled {'incoming' if side is out['source_of_funds'] else 'outgoing'} {asset} value with a counterparty"
            s["unknown_share_pct"] = s["by_category"].get("unknown", {}).get("share_pct", 0.0 if tot else None)
    return {"methodology": METHODOLOGY, "hops": 1, "period": [min(times), max(times)] if times else None, **out,
            "exchange_reduces_risk": False,
            "note": ("Direct exposure in the sampled history only, each transfer counted once. Service context (for example an "
                     "exchange) is shown separately and never lowers risk. Unknown means no label, not clean. Leads, not proof.")}
