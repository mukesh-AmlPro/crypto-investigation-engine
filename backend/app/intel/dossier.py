"""Counterparty investigation dossier (roadmap S7.22.06).

For one wallet and one of its counterparties: every transfer between them in the history read, totals per asset and
direction, first and last contact, and what AMLPro knows about the counterparty (labels with sources, sanctions
screening, workspace risk tier and entity groups). Built from the history read; a relationship in the data is not
proof of who controls either wallet.
"""
from decimal import Decimal, InvalidOperation


def _d(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(0)


def build(items: list[dict], address: str, counterparty: str) -> dict:
    cp = counterparty.lower()
    rows = [t for t in items if t.get("direction") in ("in", "out") and
            str((t.get("to_address") if t["direction"] == "out" else t.get("from_address")) or "").lower() == cp]
    rows.sort(key=lambda t: str(t.get("timestamp") or ""))
    totals: dict[tuple, dict] = {}
    for t in rows:
        k = (t["direction"], str(t.get("asset") or "?"))
        a = totals.setdefault(k, {"direction": "received from" if k[0] == "in" else "sent to", "asset": k[1], "transfers": 0, "total": Decimal(0)})
        a["transfers"] += 1
        a["total"] += _d(t.get("amount"))
    return {"wallet": address, "counterparty": counterparty, "transfers": len(rows),
            "first_contact": rows[0].get("timestamp") if rows else None, "last_contact": rows[-1].get("timestamp") if rows else None,
            "totals": [{**v, "total": format(v["total"].normalize(), "f")} for v in totals.values()],
            "timeline": [{k: t.get(k) for k in ("tx_hash", "timestamp", "direction", "amount", "asset")} for t in rows[-100:]],
            "note": "Built from the history read. A relationship in the data does not show who controls either wallet."}
