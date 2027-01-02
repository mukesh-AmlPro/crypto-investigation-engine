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
import re
from decimal import Decimal, InvalidOperation

UNCOVERED = "not covered by history read"


def _amount(value) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Invalid transfer amount in history") from exc
    # Bound provider exponents before expanding to integer accounting units.
    if not amount.is_finite() or amount < 0 or amount.adjusted() > 255 or amount.as_tuple().exponent < -255:
        raise ValueError("Invalid or unsupported transfer amount in history")
    return amount


METHODOLOGY = "fund-models-1.1"  # change it with every change of the rules below, so a saved figure names the rules that made it


def _format_units(units: int, places: int) -> str:
    digits = str(units).zfill(places + 1)
    return (digits[:-places] + "." + digits[-places:]).rstrip("0").rstrip(".")


def _identity(address: str) -> str:
    value = address.strip()
    return value.lower() if re.fullmatch(r"0[xX][0-9a-fA-F]{40}", value) else value


def _eligible(row: dict) -> bool:
    # Older providers omit status. Exclude explicit non-settlements from both sides.
    return str(row.get("status") or "").strip().lower() not in {
        "failed", "error", "failure", "reverted", "pending", "dropped", "cancelled", "canceled", "rejected",
    }


def _instrument(row: dict) -> tuple[str, str]:
    contract = _identity(str(row.get("contract") or ""))
    token_id = row.get("token_id")
    return contract, "" if token_id is None else str(token_id).strip()


def attribute(items: list[dict], address: str, tx_hash: str, asset: str) -> dict:
    own = _identity(address)
    rows = sorted((t for t in items if str(t.get("asset") or "").upper() == asset.upper() and t.get("direction") in ("in", "out")
                   and _eligible(t) and t.get("timestamp")), key=lambda t: (str(t["timestamp"]), t.get("direction") != "in"))
    matches = [t for t in rows if t.get("direction") == "out" and str(t.get("tx_hash")) == tx_hash]
    if not matches:
        raise ValueError("That outgoing transfer of this asset is not in the history read")
    if len(matches) != 1:
        raise ValueError("Multiple outgoing transfers share that hash and asset. A single transfer is required.")
    target = matches[0]
    contract, token_id = _instrument(target)
    if not contract and (target.get("kind") in ("token", "nft", "multi_token") or token_id):
        raise ValueError("The outgoing token transfer has no contract identifier")
    if target.get("kind") in ("nft", "multi_token") and not token_id:
        raise ValueError("The outgoing transfer has no token identifier")
    rows = [t for t in rows[:rows.index(target) + 1] if _instrument(t) == (contract, token_id)
            and (contract or t.get("kind") not in ("token", "nft", "multi_token"))]
    amounts = [_amount(t.get("amount")) for t in rows]
    # Accounting precision, independent of the token's display decimals.
    places = max(18, max(-amount.as_tuple().exponent for amount in amounts))
    scale = 10 ** places
    units = []
    for amount in amounts:
        numerator, denominator = amount.as_integer_ratio()
        units.append(numerator * scale // denominator)
    models = {}
    for name in ("fifo", "lifo", "pro_rata"):
        lots: list[list] = []  # [source, remaining]
        result = None
        for t, amt in zip(rows, units):
            if t.get("direction") == "in":
                src = str(t.get("from_address") or "?")
                if _identity(src) != own:
                    lots.append([src, amt])
                continue
            # A self-transfer can be inspected as the target, but its principal
            # remains available for subsequent payments. Fees are separate.
            if t is not target and own and _identity(str(t.get("to_address") or "")) == own:
                continue
            take: dict[str, int] = {}
            need = amt
            if name == "pro_rata":
                held = sum(l[1] for l in lots)
                share = min(need, held)
                # Allocate cumulative proportions in history order. The final
                # boundary is exactly share, even for repeating fractions.
                cumulative = assigned = 0
                for lot in lots:
                    if not held:
                        break
                    cumulative += lot[1]
                    boundary = (share * cumulative + held // 2) // held
                    part = boundary - assigned
                    assigned = boundary
                    if part:
                        take[lot[0]] = take.get(lot[0], 0) + part
                        lot[1] -= part
                need -= share
            else:
                order = lots if name == "fifo" else list(reversed(lots))
                for l in order:
                    if need <= 0:
                        break
                    part = min(need, l[1])
                    if part:
                        take[l[0]] = take.get(l[0], 0) + part
                        l[1] -= part
                        need -= part
            if need > 0:
                take[UNCOVERED] = take.get(UNCOVERED, 0) + need
            lots = [l for l in lots if l[1] > 0]
            if t is target:
                result = take
                break
        total = sum(result.values()) or 1
        models[name] = [{"source": s, "amount": _format_units(v, places), "share_pct": float(round(Decimal(100 * v) / total, 2))}
                        for s, v in sorted(result.items(), key=lambda kv: -kv[1])]
    # Any contact at all: who had paid in before this transfer. It is a yes or no and says nothing about how much of the money is theirs.
    contact: dict[str, int] = {}
    for t, units_in in zip(rows, units):
        source = str(t.get("from_address") or "?")
        if t.get("direction") == "in" and units_in and _identity(source) != own:
            contact[source] = contact.get(source, 0) + units_in
    return {"methodology": METHODOLOGY, "any_contact": [{"source": s, "received_before": _format_units(v, places)} for s, v in sorted(contact.items(), key=lambda kv: -kv[1])],
            "any_contact_note": "These senders had paid in before this transfer. That is contact only; it does not say that any part of this transfer is their money.",
            "tx_hash": tx_hash, "asset": asset.upper(), "amount": target.get("amount"), "timestamp": target.get("timestamp"),
            "models": models, "contract": target.get("contract"), "token_id": target.get("token_id"),
            "note": "Accounting conventions over the history read, not facts about ownership. Each model's parts add up to the "
                    "outgoing amount. Only matching contract and token identifiers are included. Missing identifiers limit attribution. Funds not explained by received transfers are shown as not covered. Rows without status are included. Pro-rata rounding uses cumulative shares in history order."}
