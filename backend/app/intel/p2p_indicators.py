"""Facts about a wallet that fit person-to-person stablecoin trading (roadmap S7.15.06). Not calibrated, and no statement about a person.

People who trade stablecoins with each other often leave the same picture: many different counterparties that come once or twice, amounts that are round and alike,
money in both directions, and a short stay. Each fact is counted over the transfers that were read, with its limit and result. Exchanges, payment services,
shops and trading programs leave the same picture, so the answer lists them, and never adds the facts up to a judgement.
"""
from collections import Counter, deque
from datetime import datetime
from decimal import Decimal, InvalidOperation
from statistics import median

from fastapi import APIRouter, Depends, Path

from app.auth import get_current_user
from app.chains.base import SourceUnavailable, now_iso
from app.chains.registry import get_adapter
from app.db import connect
from app.intel.labels import labels_for
from app.intel.one_click import metered
from app.intel.poisoning import _identity, _listed_contracts, is_noise, is_unsettled
from app.intel.profile import collect_history
from app.intel.risk import SERVICE_CATEGORIES

router = APIRouter(prefix="/intel", tags=["Wallet intelligence"])
PAGES, MIN_TRANSFERS, COINS = 4, 20, ("USDT", "USDC")
PEOPLE, FEW_TIMES, ONCE_SHARE, ROUND, ROUND_SHARE, ALIKE_SHARE, BOTH_SHARE, STAY_HOURS = 15, 2, Decimal("0.7"), 10, Decimal("0.5"), Decimal("0.5"), Decimal("0.2"), 24
ORDINARY = (
    "An exchange, a payment service or a custodian moves money for many customers.",
    "A shop, a payroll or a donation address is paid by, or pays, many people in round amounts.",
    "A trading or arbitrage program turns money over quickly.",
    "A family or a group that shares expenses pays round amounts in both directions.")
NOTES = (
    "These limits are a design choice. They were not tested against wallets of known traders, so nobody can say how often they are right.",
    "Person-to-person trading is legal in many places. The facts do not show that it takes place here, that it is unlawful, or who uses the wallet.",
    "Bank transfers and messages, which make up the other half of such a trade, are not on the chain.",
    "Only issuer-listed USDT and USDC are counted, and only in the newest pages of the history.")


def _time(value) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return when if when.tzinfo else None
    except ValueError:
        return None


def _rows(network: str, items: list[dict]) -> list[dict]:
    listed = {c: s for s in COINS for c in _listed_contracts().get((network, s), ())}
    rows = []
    for t in items:
        coin, when = listed.get(_identity(str(t.get("contract") or ""))), _time(t.get("timestamp"))
        if not coin or not when or t.get("direction") not in ("in", "out") or is_noise(t) or is_unsettled(t):
            continue
        try:
            amount = Decimal(str(t.get("amount")))
        except InvalidOperation:
            continue
        other = t.get("from_address") if t["direction"] == "in" else t.get("to_address")
        if amount.is_finite() and 0 < amount < 10 ** 15 and other:  # more than was ever issued is not an amount
            rows.append({"coin": coin, "way": t["direction"], "amount": amount, "at": when, "other": other})
    return sorted(rows, key=lambda r: r["at"])


def _stay(rows: list[dict]) -> tuple[float | None, Decimal]:
    """(hours that the middle unit of money stayed, amount that this rests on). First in, first out, per coin; arithmetic, not proof of which coins left."""
    waiting, stayed = {c: deque() for c in COINS}, []
    for r in rows:
        queue, left = waiting[r["coin"]], r["amount"]
        if r["way"] == "in":
            queue.append([r["amount"], r["at"]])
            continue
        while left > 0 and queue:
            part = min(left, queue[0][0])
            stayed.append(((r["at"] - queue[0][1]).total_seconds() / 3600, part))
            left -= part
            queue[0][0] -= part
            if not queue[0][0]:
                queue.popleft()
    total, run = sum((a for _, a in stayed), Decimal(0)), Decimal(0)
    for hours, amount in sorted(stayed):
        run += amount
        if run * 2 >= total:
            return round(hours, 1), total
    return None, total


def measure(rows: list[dict], service: set[str]) -> dict:
    """The four facts over the transfers with addresses that are not known services."""
    people = [r for r in rows if r["other"] not in service]
    if len(people) < MIN_TRANSFERS:
        return {"enough": False, "transfers": len(people), "facts": []}
    met, total = Counter(r["other"] for r in people), len(people)
    seldom = Decimal(sum(1 for r in people if met[r["other"]] <= FEW_TIMES)) / total
    middle = median(r["amount"] for r in people)
    whole = Decimal(sum(r["amount"] % ROUND == 0 for r in people)) / total
    alike = Decimal(sum(middle / 2 <= r["amount"] <= middle * 2 for r in people)) / total
    ways = Counter(r["way"] for r in people)
    smaller = Decimal(min(ways["in"], ways["out"])) / total
    hours, basis = _stay(rows)
    percent = lambda v: f"{(v * 100).quantize(Decimal(1))}%"
    facts = [
        {"fact": "Many different counterparties that come only once or twice", "value": f"{len(met)} addresses; {percent(seldom)} of the transfers are with addresses met at most {FEW_TIMES} times",
         "limit": f"at least {PEOPLE} addresses and {percent(ONCE_SHARE)}", "fits": len(met) >= PEOPLE and seldom >= ONCE_SHARE},
        {"fact": "Round amounts of a similar size", "value": f"{percent(whole)} are multiples of {ROUND}; {percent(alike)} lie between half and double the middle amount of {middle.normalize():f}",
         "limit": f"at least {percent(ROUND_SHARE)} and {percent(ALIKE_SHARE)}", "fits": whole >= ROUND_SHARE and alike >= ALIKE_SHARE},
        {"fact": "Money in both directions", "value": f"{ways['in']} in and {ways['out']} out", "limit": f"at least {percent(BOTH_SHARE)} in the smaller direction", "fits": smaller >= BOTH_SHARE},
        {"fact": "Money stays only a short time", "value": "not known: nothing that was received here left again in what was read" if hours is None else f"half of the {basis.normalize():f} that came in and left again stayed at most {hours} hours",
         "limit": f"at most {STAY_HOURS} hours", "fits": None if hours is None else hours <= STAY_HOURS}]
    return {"enough": True, "transfers": total, "facts": facts}


async def indicators(network: str, address: str, tenant_id: str = "default") -> dict:
    adapter = get_adapter(network)
    address = adapter.validate(address)
    if not any(_listed_contracts().get((network, s)) for s in COINS):
        raise ValueError("No USDT or USDC contract that its issuer lists is known on this network, so nothing can be counted")
    items, coverage = await collect_history(adapter, address, PAGES)
    if not coverage["pages_fetched"]:
        raise SourceUnavailable(coverage["history_error"] or "The history source gave nothing")
    rows = _rows(network, items)
    with connect() as db:
        labels = labels_for(db, network, [address, *dict.fromkeys(r["other"] for r in rows)], tenant_id)
    service = {a for a, xs in labels.items() if any(x.get("category") in SERVICE_CATEGORIES for x in xs)}
    found = measure(rows, service)
    fits = sum(f["fits"] is True for f in found["facts"])
    statement = (f"Too few transfers to say anything: {found['transfers']} with addresses that are not known services, {MIN_TRANSFERS} are needed." if not found["enough"] else
                 f"{fits} of {len(found['facts'])} facts fit the picture of person-to-person trading. This is not a finding: other uses leave the same picture.")
    return {"network": network, "address": address, "statement": statement, **found, "fitting": fits if found["enough"] else None, "own_service": [x.get("label") for x in labels.get(address, []) if x.get("category") in SERVICE_CATEGORIES],
            "stablecoin_transfers": len(rows), "with_services": len(rows) - found["transfers"], "first": rows[0]["at"].isoformat() if rows else None, "last": rows[-1]["at"].isoformat() if rows else None,
            "whole_history": bool(coverage["complete_history"]), "history_problem": coverage["history_error"], "also_explained_by": list(ORDINARY), "notes": list(NOTES), "source": ", ".join(coverage["sources"]), "retrieved_at": now_iso()}


@router.get("/p2p-indicators/{network}/{address}")
async def p2p_indicators(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"), address: str = Path(min_length=2, max_length=130), user=Depends(get_current_user)):
    return await metered(user, lambda: indicators(network, address, user.get("tenant_id", "default")))
