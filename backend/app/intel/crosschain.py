"""Evidence-led cross-chain correlation of a source and destination transaction.

Bridge labels establish a candidate bridge interaction, not a cross-chain link.
Amounts and timestamps are supporting checks only. High confidence additionally
requires an explicit bridge message identifier present on both transaction
records; matching amounts alone can never establish a relationship.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from app.chains.registry import get_adapter
from app.db import connect
from app.intel.labels import labels_for


def _d(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, TypeError):
        return None


def _message_ids(tx: dict) -> set[str]:
    """Read only explicit bridge message identifiers; never treat a tx nonce as one."""
    values = []
    for key in ("bridge_message_id", "message_id"):
        values.append(tx.get(key))
    for event in tx.get("bridge_events") or []:
        if isinstance(event, dict):
            values.extend((event.get("bridge_message_id"), event.get("message_id")))
    for item in tx.get("transfers") or []:
        if isinstance(item, dict):
            values.extend((item.get("bridge_message_id"), item.get("message_id")))
    return {str(value).strip().lower() for value in values if value not in (None, "") and str(value).strip()}


def _provenance(tx: dict) -> dict:
    return {key: tx.get(key) for key in ("source", "source_url", "retrieved_at", "block") if tx.get(key) is not None}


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
    bridge_src = [
        {"address": a, "labels": [l["label"] for l in ls],
         "sources": [{"source": l["source"], "source_url": l["source_url"]} for l in ls if l["category"] == "bridge"]}
        for a, ls in src_labels.items() if any(l["category"] == "bridge" for l in ls)
    ]
    bridge_dst = [
        {"address": a, "labels": [l["label"] for l in ls],
         "sources": [{"source": l["source"], "source_url": l["source_url"]} for l in ls if l["category"] == "bridge"]}
        for a, ls in dst_labels.items() if any(l["category"] == "bridge" for l in ls)
    ]

    checks = []
    t_src = datetime.fromisoformat(src["timestamp"].replace("Z", "+00:00")) if src.get("timestamp") else None
    t_dst = datetime.fromisoformat(dst["timestamp"].replace("Z", "+00:00")) if dst.get("timestamp") else None
    time_ok = None
    time_minutes = None
    if t_src and t_dst:
        if t_src.tzinfo is None:
            t_src = t_src.replace(tzinfo=timezone.utc)
        if t_dst.tzinfo is None:
            t_dst = t_dst.replace(tzinfo=timezone.utc)
        time_minutes = (t_dst - t_src).total_seconds() / 60
        time_ok = 0 <= time_minutes <= 24 * 60
        checks.append({"check": "timestamp order", "result": "consistent" if time_ok else "inconsistent",
                       "detail": f"destination {round(time_minutes, 1)} minutes after source (expected 0 to 1440)"})
    else:
        checks.append({"check": "timestamp order", "result": "unknown", "detail": "a timestamp is missing"})

    # Compare only transfers with the same reported asset. Different assets are
    # not compared as if their raw amounts were interchangeable.
    best = None
    for s in src["transfers"]:
        for d in dst["transfers"]:
            sa, da = _d(s.get("amount")), _d(d.get("amount"))
            source_asset = (s.get("asset") or "").strip().upper()
            destination_asset = (d.get("asset") or "").strip().upper()
            same_asset = bool(source_asset and destination_asset and source_asset == destination_asset)
            if same_asset and sa is not None and da is not None and sa > 0 and da >= 0:
                ratio = da / sa
                candidate = {"ratio": ratio, "source_amount": s["amount"], "dest_amount": d["amount"],
                             "source_asset": s.get("asset"), "dest_asset": d.get("asset"),
                             "source_tx": s.get("tx_hash"), "destination_tx": d.get("tx_hash"),
                             "source_from": s.get("from_address"), "source_to": s.get("to_address"),
                             "destination_from": d.get("from_address"), "destination_to": d.get("to_address")}
                if best is None or abs(1 - ratio) < abs(1 - best["ratio"]):
                    best = candidate
    amount_ok = bool(best and Decimal("0.90") <= best["ratio"] <= Decimal("1.0"))
    checks.append({"check": "same-asset amount comparison",
                   "result": "consistent" if amount_ok else "inconsistent or not comparable",
                   "detail": (f"destination/source = {best['ratio']:.4f} ({best['source_asset']})" if best
                              else "no positive source and destination amounts with the same reported asset")})

    src_ids, dst_ids = _message_ids(src), _message_ids(dst)
    matched_ids = sorted(src_ids.intersection(dst_ids))
    message_match = bool(matched_ids)
    checks.append({"check": "bridge message identifier",
                   "result": "matched" if message_match else "unknown" if not src_ids or not dst_ids else "mismatch",
                   "detail": (matched_ids if message_match else
                              "No matching explicit bridge message identifier was supplied by both transaction records.")})
    checks.append({"check": "bridge contract evidence (source)", "result": "present" if bridge_src else "absent",
                   "detail": bridge_src or "No source transaction party is labelled as a documented bridge contract."})
    checks.append({"check": "bridge contract evidence (destination)", "result": "present" if bridge_dst else "absent",
                   "detail": bridge_dst or "No destination transaction party is labelled as a documented bridge contract."})

    if not bridge_src:
        confidence = "Insufficient evidence"
    elif amount_ok and time_ok and bridge_dst and message_match:
        confidence = "High"
    elif amount_ok and time_ok:
        confidence = "Medium" if bridge_dst else "Low"
    else:
        confidence = "Low"

    return {
        "source": {"network": source_network, "tx": src["tx_hash"], "timestamp": src.get("timestamp"),
                   "transfers": src["transfers"], **_provenance(src)},
        "destination": {"network": dest_network, "tx": dst["tx_hash"], "timestamp": dst.get("timestamp"),
                        "transfers": dst["transfers"], **_provenance(dst)},
        "evidence": {
            "source_bridge_contracts": bridge_src,
            "destination_bridge_contracts": bridge_dst,
            "matched_message_ids": matched_ids,
            "message_id_match": message_match,
            "timestamp_delta_minutes": round(time_minutes, 2) if time_minutes is not None else None,
            "amount_comparison": ({**best, "ratio": str(best["ratio"])} if best else None),
        },
        "checks": checks,
        "correlation_confidence": confidence,
        "rule": "A bridge label is candidate evidence only. High confidence requires source and destination bridge evidence, a matching explicit bridge message identifier, same-asset amount consistency, and timestamp order. Similar amounts alone never establish a link.",
        "limitations": "Correlation is an analytical assessment, not proof that the same person controls both sides. If a provider does not expose bridge message identifiers, confidence cannot be High.",
    }
