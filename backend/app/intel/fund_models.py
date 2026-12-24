"""Alternative fund attribution models for one outgoing transfer (roadmap S3.15.01).

When a wallet mixes funds from several sources and then sends some on, "whose money left?" has no single answer.
AMLPro shows the outgoing transfer split by source under three standard accounting models, side by side:
- FIFO: the oldest unspent incoming funds leave first;
- LIFO: the newest incoming funds leave first;
- pro rata (haircut): every source contributes in proportion to what the wallet held from it.
Only the one asset is considered, in time order, using the history AMLPro read. Values are conserved: each model's
parts add up to the outgoing amount, and anything not covered by received funds in the read history is shown as
'not covered by history read' rather than assigned to anyone. The models are conventions, not facts about ownership.
"""
from decimal import Decimal, InvalidOperation

from app.chains.base import rounded

UNCOVERED = "not covered by history read"


def _d(v):
    try:
        return max(Decimal(str(v)), Decimal(0))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(0)


def _q(x: Decimal) -> str:
    text = format(rounded(x, 8), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def attribute(items: list[dict], address: str, tx_hash: str, asset: str) -> dict:
    own = address.lower()
    rows = sorted((t for t in items if str(t.get("asset") or "").upper() == asset.upper() and t.get("direction") in ("in", "out")
                   and t.get("timestamp")), key=lambda t: (str(t["timestamp"]), t.get("direction") != "in"))
    target = next((t for t in rows if t.get("direction") == "out" and str(t.get("tx_hash")) == tx_hash), None)
    if target is None:
        raise ValueError("That outgoing transfer of this asset is not in the history read")
    models = {}
    for name in ("fifo", "lifo", "pro_rata"):
        lots: list[list] = []  # [source, remaining]
        result = None
        for t in rows:
            amt = _d(t.get("amount"))
            if t.get("direction") == "in":
                src = str(t.get("from_address") or "?")
                if src.lower() != own:
                    lots.append([src, amt])
                continue
            take: dict[str, Decimal] = {}
            need = amt
            if name == "pro_rata":
                held = sum(l[1] for l in lots)
                share = min(need, held)
                for l in lots:
                    if held and l[1]:
                        part = share * l[1] / held
                        take[l[0]] = take.get(l[0], Decimal(0)) + part
                        l[1] -= part
                need -= share
            else:
                order = lots if name == "fifo" else list(reversed(lots))
                for l in order:
                    if need <= 0:
                        break
                    part = min(need, l[1])
                    if part:
                        take[l[0]] = take.get(l[0], Decimal(0)) + part
                        l[1] -= part
                        need -= part
            if need > 0:
                take[UNCOVERED] = take.get(UNCOVERED, Decimal(0)) + need
            lots = [l for l in lots if l[1] > 0]
            if t is target:
                result = take
                break
        total = sum(result.values()) or Decimal(1)
        models[name] = [{"source": s, "amount": _q(v), "share_pct": float(round(100 * v / total, 2))}
                        for s, v in sorted(result.items(), key=lambda kv: -kv[1])]
    return {"tx_hash": tx_hash, "asset": asset.upper(), "amount": target.get("amount"), "timestamp": target.get("timestamp"),
            "models": models,
            "note": "Accounting conventions over the history read, not facts about ownership. Each model's parts add up to the "
                    "outgoing amount; funds not explained by received transfers are shown as not covered."}
