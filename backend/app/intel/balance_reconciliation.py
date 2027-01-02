"""Do the transfers that were read explain the balance? (roadmap S2.17)

Native coin only: what came in, less what went out, less the fees this address paid, against the balance that the source gives now. It can only
be said when the whole history was read. A difference is shown with its usual reasons and never explained away: a missing row, a payment that
explorers do not list (validator withdrawals, coins given at the start of a chain), or a fee part that a list leaves out.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from app.chains.base import scaled
from app.chains.evm_config import WHOLE_FEE_NETWORKS
from app.intel.poisoning import is_unsettled


def _raw(row: dict, decimals: int) -> int:
    return int(row["raw_amount"]) if row.get("raw_amount") not in (None, "") else int(Decimal(str(row["amount"])).scaleb(decimals))


def _units(amount, decimals: int) -> int:
    return int(Decimal(str(amount)).scaleb(decimals))


def totals(adapter, items: list, fees: dict | None) -> dict:
    """In, out and fees in base units. Raises when a row cannot be read exactly."""
    d, into, out, paid = adapter.decimals, 0, 0, 0
    rows = [t for t in items if not is_unsettled(t) and not t.get("contract") and t.get("kind") in ("native", "internal")]
    if adapter.family == "EVM":
        if not fees or not fees["exact"]:
            raise ValueError("the source does not give the fees as whole numbers")
        for t in rows:
            into += _raw(t, d) if t["direction"] == "in" else 0
            out += _raw(t, d) if t["direction"] == "out" else 0
        return {"in": into, "out": out, "fees": int(fees["raw"])}
    spending = defaultdict(list)
    for t in rows:
        if t["direction"] == "in":
            into += _raw(t, d)
        elif t["direction"] in ("out", "self"):
            spending[t["tx_hash"]].append(t)
    for group in spending.values():
        fee = _units(group[0]["fee"], d)
        if group[0].get("net_sent") is not None:  # several addresses paid together: this one's own part, in which the fee cannot be told apart
            out += _units(group[0]["net_sent"], d)
        else:
            out, paid = out + sum(_raw(t, d) for t in group if t["direction"] == "out"), paid + fee
    return {"in": into, "out": out, "fees": paid}


def compare(adapter, items: list, balance: dict, coverage: dict) -> dict:
    decimals, symbol = adapter.decimals, adapter.symbol
    base = {"asset": symbol, "in": None, "out": None, "fees": None, "expected": None, "balance": balance.get("balance") if isinstance(balance, dict) else None, "difference": None}
    no = lambda why: {**base, "state": "NOT_CHECKED", "detail": why}
    if adapter.family not in ("EVM", "UTXO"):
        return no("On this network an account also pays for storage, staking or account creation in ways that are not listed as transfers, so the sum is not compared.")
    try:
        found = totals(adapter, items, coverage.get("fees_paid"))
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        return no("The sum cannot be made exactly: " + (str(exc) if isinstance(exc, ValueError) else "a row has no exact amount or fee") + ".")
    base.update({k: scaled(v, decimals) for k, v in found.items()})
    if not coverage.get("complete_history"):
        return no("Only a part of the history was read, so the sum cannot be compared with the balance.")
    if base["balance"] is None or balance.get("raw_balance") is None:
        return no("The balance is unknown.")
    expected = found["in"] - found["out"] - found["fees"]
    gap = int(balance["raw_balance"]) - expected
    base.update(expected=scaled(expected, decimals), difference=scaled(gap, decimals))
    if gap == 0:
        return {**base, "state": "MATCHES", "detail": "Incoming less outgoing less fees gives exactly this balance."}
    return {**base, "state": "DIFFERENT", "detail": f"The balance is {scaled(abs(gap), decimals)} {symbol} {'higher' if gap > 0 else 'lower'} than the transfers read explain. Usual reasons: "
            "validator withdrawals or coins from the start of the chain, which explorers do not list as transfers; a transfer after the history was read; or a row that the source is missing"
            + ("." if adapter.family == "UTXO" or adapter.id in WHOLE_FEE_NETWORKS else "; or the fee part for the parent chain, which the list does not contain.")}
