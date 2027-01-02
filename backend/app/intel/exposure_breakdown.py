"""Direct counterparty exposure percentages with stated denominators (roadmap S7.16.01-.03).

Every sampled transfer is put in exactly one category, so nothing is counted twice: sanctioned (list match) first,
then the highest-weight high-risk label, then service (exchange, bridge, DeFi, custodian), then other labelled,
then unknown. Shares are computed separately for source of funds (incoming) and use of funds (outgoing), and per
asset, because amounts of different assets cannot be added without prices. Each share states its denominator, the
period covered and how much of the value is unknown. Exchange or other service context never lowers any share or
the risk score; it is shown as its own category only. Direct (1-hop) only; indirect exposure needs a trace.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext

from app.intel.poisoning import _identity
from app.intel.risk import HIGH_RISK_CATEGORIES, SERVICE_CATEGORIES

METHODOLOGY = "exposure-breakdown-3 (2027-01-02)"
MAX_TRANSACTIONS = 20  # hashes listed for one share; "transfers" holds the full number
WINDOWS_DAYS = (30, 90, 365)
SANCTION_HITS = ("Confirmed sanctions address match", "Potential match")


def _amt(v):
    try:
        amount = Decimal(str(v))
    except InvalidOperation:
        return Decimal(0)
    return amount if amount.is_finite() and amount > 0 else Decimal(0)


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


def breakdown(items: list[dict], address: str, cp_labels: dict, cp_screens: dict, tiers: dict | None = None,
              now: datetime | None = None) -> dict:
    with localcontext() as context:
        context.prec = 120  # sums of token amounts keep every digit; the default of 28 would round them
        return _breakdown(items, address, cp_labels, cp_screens, tiers, now)


def _breakdown(items: list[dict], address: str, cp_labels: dict, cp_screens: dict, tiers: dict | None, now: datetime | None) -> dict:
    own = _identity(address)
    out = {"source_of_funds": {}, "use_of_funds": {}}
    # Anyone can name a token USDT. Where several contracts use one symbol, each gets its own row with its contract (S2.16.03).
    contracts: dict[str, set] = {}
    for t in items:
        contracts.setdefault(str(t.get("asset") or "?"), set()).add(_identity(str(t.get("contract") or "")))

    def asset_name(t: dict) -> str:
        symbol, contract = str(t.get("asset") or "?"), _identity(str(t.get("contract") or ""))
        return symbol if len(contracts[symbol]) == 1 or not contract else f"{symbol} ({contract[:8]}…{contract[-4:]})"
    times, tagged = [], []
    for t in items:
        d = t.get("direction")
        if d not in ("in", "out"):
            continue
        cp = t.get("from_address") if d == "in" else t.get("to_address")
        if not cp or _identity(str(cp)) == own:
            continue
        cat = category(cp_labels.get(cp, []), (cp_screens.get(cp) or {}).get("classification"))
        if tiers and cp in tiers and cat in ("service", "other-labelled", "unknown"):  # S7.16.04: workspace tiers only raise
            cat = f"workspace-{tiers[cp]['tier']}"
        side = out["source_of_funds" if d == "in" else "use_of_funds"].setdefault(asset_name(t), {"total": Decimal(0), "transfers": 0, "contract": t.get("contract") or None, "by_category": {}})
        v = _amt(t.get("amount"))
        side["total"] += v
        side["transfers"] += 1
        c = side["by_category"].setdefault(cat, {"value": Decimal(0), "transfers": 0, "transactions": []})
        c["value"] += v
        c["transfers"] += 1
        if t.get("tx_hash") and t["tx_hash"] not in c["transactions"] and len(c["transactions"]) < MAX_TRANSACTIONS:
            c["transactions"].append(t["tx_hash"])
        # S7.22.07: within a category, which named entity (for example which exchange) the value went to or came from.
        ents = cp_labels.get(cp, [])
        name = next((str(l.get("entity") or l.get("label")) for l in ents if (l.get("entity") or l.get("label"))), None)
        if name:
            e = c.setdefault("by_entity", {}).setdefault(name[:80], {"value": Decimal(0), "transfers": 0})
            e["value"] += v
            e["transfers"] += 1
        if t.get("timestamp"):
            times.append(str(t["timestamp"]))
        tagged.append((t, d, cat, v, asset_name(t)))
    for side in out.values():
        for asset, s in side.items():
            tot = s["total"]
            for c in s["by_category"].values():
                c["share_pct"] = float(round(100 * c["value"] / tot, 2)) if tot else None
                for e in (c.get("by_entity") or {}).values():
                    e["share_pct"] = float(round(100 * e["value"] / tot, 2)) if tot else None
                    e["value"] = float(round(e["value"], 8))
                if "by_entity" in c:
                    c["by_entity"] = dict(sorted(c["by_entity"].items(), key=lambda kv: -kv[1]["value"])[:10])
                c["value_exact"], c["value"] = format(c["value"], "f"), float(round(c["value"], 8))
            s["total_exact"], s["total"] = format(tot, "f"), float(round(tot, 8))
            s["denominator"] = f"all sampled {'incoming' if side is out['source_of_funds'] else 'outgoing'} {asset} value with a counterparty"
            s["unknown_share_pct"] = s["by_category"].get("unknown", {}).get("share_pct", 0.0 if tot else None)
    return {"methodology": METHODOLOGY, "hops": 1, "period": [min(times), max(times)] if times else None, **out,
            "windows": windows(tagged, now), "in_out_comparison": compare(out),
            "exchange_reduces_risk": False,
            "note": ("Direct exposure in the sampled history only, each transfer counted once. Service context (for example an "
                     "exchange) is shown separately and never lowers risk. Unknown means no label, not clean. Leads, not proof.")}


FEW_TRANSFERS = 5
SIMILAR_POINTS = 5.0


def compare(out: dict) -> list[dict]:
    """S7.16.06: incoming against outgoing high-risk share, per asset, from the same figures as the breakdown. The gap is only called
    a difference when both sides have enough transfers and mostly labelled value; it describes direction, never intent."""
    def side(s):
        risky = sum(c["value"] for k, c in s["by_category"].items() if k == "sanctioned" or k in HIGH_RISK_CATEGORIES)
        return {"transfers": s["transfers"], "sanctioned_or_high_risk_pct": round(100 * risky / s["total"], 2) if s["total"] else None,
                "unknown_pct": s["unknown_share_pct"]}
    rows = []
    for asset in sorted(set(out["source_of_funds"]) | set(out["use_of_funds"])):
        i, o = (side(s) if (s := out[k].get(asset)) else None for k in ("source_of_funds", "use_of_funds"))
        gap = None
        if not i or not o:
            reading = f"only {'incoming' if i else 'outgoing'} transfers were sampled"
        elif i["sanctioned_or_high_risk_pct"] is None or o["sanctioned_or_high_risk_pct"] is None:
            reading = "no value to compare"
        else:
            gap = round(o["sanctioned_or_high_risk_pct"] - i["sanctioned_or_high_risk_pct"], 2)
            if min(i["transfers"], o["transfers"]) < FEW_TRANSFERS:
                reading = "too few transfers to compare"
            elif max(i["unknown_pct"], o["unknown_pct"]) > 50:
                reading = "not conclusive: most value on one or both sides is unlabelled"
            elif abs(gap) < SIMILAR_POINTS:
                reading = "similar on both sides"
            else:
                reading = f"higher on the {'outgoing' if gap > 0 else 'incoming'} side"
        rows.append({"asset": asset, "incoming": i, "outgoing": o, "gap_points": gap, "reading": reading})
    return rows


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def windows(tagged: list, now: datetime | None = None) -> list[dict]:
    """S7.16: the same shares over the last 30, 90 and 365 days (by value, per direction and asset). Transfers without a
    timestamp are left out of every window and counted, so a window never looks cleaner than its data."""
    now = now or datetime.now(timezone.utc)
    undated = sum(1 for t, *_ in tagged if _ts(t.get("timestamp")) is None)
    res = []
    for days in WINDOWS_DAYS:
        since = now - timedelta(days=days)
        agg: dict = {}
        for t, d, cat, v, name in tagged:
            ts = _ts(t.get("timestamp"))
            if ts is None or ts < since:
                continue
            a = agg.setdefault(("in" if d == "in" else "out", name), {"total": Decimal(0), "risky": Decimal(0), "unknown": Decimal(0), "transfers": 0})
            a["total"] += v
            a["transfers"] += 1
            if cat == "sanctioned" or cat in HIGH_RISK_CATEGORIES:
                a["risky"] += v
            elif cat == "unknown":
                a["unknown"] += v
        res.append({"days": days, "since": since.isoformat(), "undated_transfers_excluded": undated,
                    "by_direction_asset": [{"direction": k[0], "asset": k[1], "transfers": a["transfers"], "total": float(round(a["total"], 8)),
                                            "sanctioned_or_high_risk_pct": float(round(100 * a["risky"] / a["total"], 2)) if a["total"] else None,
                                            "unknown_pct": float(round(100 * a["unknown"] / a["total"], 2)) if a["total"] else None}
                                           for k, a in sorted(agg.items())]})
    return res
