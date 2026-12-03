"""Cross-chain correlation of a source and destination transaction.

Transactions are never linked because amounts are similar. A correlation
requires evidence that the source transaction interacted with a bridge
contract/address labelled with a documented source; amount and time
consistency only raise confidence once that evidence exists.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.chains.registry import get_adapter
from app.db import connect
from app.intel.labels import labels_for


def _d(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, TypeError):
        return None


async def correlate(source_network: str, source_tx: str, dest_network: str, dest_tx: str, tenant_id: str = "default") -> dict:
    src = await get_adapter(source_network).transaction(source_tx)
    dst = await get_adapter(dest_network).transaction(dest_tx)
    src_parties = {p for t in src["transfers"] for p in (t.get("from_address"), t.get("to_address")) if p}
    if src.get("to"):
        src_parties.add(src["to"])
    dst_parties = {p for t in dst["transfers"] for p in (t.get("from_address"), t.get("to_address")) if p}
    if dst.get("from"):
        dst_parties.add(dst["from"])
    with connect() as db:
        src_labels = labels_for(db, source_network, list(src_parties), tenant_id)
        dst_labels = labels_for(db, dest_network, list(dst_parties), tenant_id)
    bridge_src = [{"address": a, "labels": [l["label"] for l in ls], "sources": [l["source_url"] or l["source"] for l in ls]}
                  for a, ls in src_labels.items() if any(l["category"] == "bridge" for l in ls)]
    bridge_dst = [{"address": a, "labels": [l["label"] for l in ls]} for a, ls in dst_labels.items() if any(l["category"] == "bridge" for l in ls)]

    checks = []
    t_src = datetime.fromisoformat(src["timestamp"]) if src.get("timestamp") else None
    t_dst = datetime.fromisoformat(dst["timestamp"]) if dst.get("timestamp") else None
    time_ok = None
    if t_src and t_dst:
        minutes = (t_dst - t_src).total_seconds() / 60
        time_ok = 0 <= minutes <= 24 * 60
        checks.append({"check": "timestamp order", "result": "consistent" if time_ok else "inconsistent",
                       "detail": f"destination {round(minutes, 1)} minutes after source (expected 0 to 1440)"})
    else:
        checks.append({"check": "timestamp order", "result": "unknown", "detail": "a timestamp is missing"})
    best = None
    for s in src["transfers"]:
        for d in dst["transfers"]:
            sa, da = _d(s.get("amount")), _d(d.get("amount"))
            if sa and da and sa > 0:
                ratio = da / sa
                same_asset = (s.get("asset") or "").upper() == (d.get("asset") or "").upper()
                if best is None or abs(1 - ratio) < abs(1 - best["ratio"]):
                    best = {"ratio": ratio, "source_amount": s["amount"], "dest_amount": d["amount"], "same_asset": same_asset,
                            "source_asset": s.get("asset"), "dest_asset": d.get("asset")}
    amount_ok = bool(best and best["same_asset"] and Decimal("0.90") <= best["ratio"] <= Decimal("1.0"))
    checks.append({"check": "amount comparison", "result": "consistent" if amount_ok else "inconsistent or not comparable",
                   "detail": (f"destination/source = {best['ratio']:.4f} ({best['source_asset']} -> {best['dest_asset']})" if best else "no comparable amounts")})
    checks.append({"check": "bridge contract evidence (source)", "result": "present" if bridge_src else "absent",
                   "detail": bridge_src or "No party of the source transaction is labelled as a bridge. Import documented bridge "
                                           "contract labels (category 'bridge') to enable correlation."})
    checks.append({"check": "bridge evidence (destination)", "result": "present" if bridge_dst else "absent", "detail": bridge_dst or None})
    if not bridge_src:
        confidence = "Insufficient evidence"
    elif amount_ok and time_ok and bridge_dst:
        confidence = "High"
    elif amount_ok and time_ok:
        confidence = "Medium"
    else:
        confidence = "Low"
    return {"source": {"network": source_network, "tx": src["tx_hash"], "timestamp": src.get("timestamp"), "transfers": src["transfers"]},
            "destination": {"network": dest_network, "tx": dst["tx_hash"], "timestamp": dst.get("timestamp"), "transfers": dst["transfers"]},
            "checks": checks, "correlation_confidence": confidence,
            "rule": "Bridge evidence is mandatory; similar amounts alone never establish a link.",
            "limitations": "Correlation is an analytical assessment, not proof that the same person controls both sides."}
