"""Where a trace starts and which token it follows (roadmap S3.1; final roadmap T01-01, T07-03).

A transaction id can be a start: the trace then begins at the wallet that received the money (backward: that sent it), at the time of that transaction.
A token symbol is turned into the contract that the issuer lists. When something fits several wallets or contracts, nothing is chosen here: the
choices are returned and the investigator picks one. Two tokens with one symbol are never followed as one.

A trace that ended at a limit can go on. What was read stays in memory for a short time, for the same user and the same settings, and only wallets
that were not opened yet are read. The result is then worked out again over everything, as if it had been one trace.
"""
from __future__ import annotations

import secrets
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

from app.chains.base import NotFound, SourceUnavailable
from app.chains.registry import get_adapter
from app.chains.validation import InvalidAddress, same_transaction, tx_hash_ok, validate
from app.intel.burn_addresses import is_nobody
from app.intel.labels import norm
from app.intel.poisoning import _listed_contracts, is_noise, is_unsettled

MAX_CHOICES = 25


class ChoiceNeeded(ValueError):
    """Several wallets or contracts fit. ``code`` names the field, ``choices`` lists them."""

    def __init__(self, code: str, message: str, choices: list[dict], **more):
        super().__init__(message)
        self.code, self.choices, self.more = code, choices[:MAX_CHOICES], {**more, "choices_left_out": max(0, len(choices) - MAX_CHOICES)}

    def detail(self) -> dict:
        return {"code": self.code, "message": str(self), "choices": self.choices, **self.more}


# ---------------------------------------------------------------- a transaction as the start
async def from_transaction(network: str, value: str, direction: str) -> dict | None:
    """None when ``value`` is an address. Else {"seed", "date_from" or "date_to", "transaction"}."""
    adapter, value = get_adapter(network), value.strip()
    try:
        adapter.validate(value)
        return None
    except (InvalidAddress, ValueError):
        if not tx_hash_ok(network, value):
            raise
    try:
        found = await adapter.transaction(value)
    except NotFound:
        raise NotFound(f"{adapter.name} has no address and no transaction with this name.") from None
    if not same_transaction(value, found.get("tx_hash")):
        raise SourceUnavailable("The source answered with another transaction, so this trace was not started.")
    rows = [t for t in found.get("transfers") or [] if not is_unsettled(t) and not is_noise(t)]
    payers = {a for t in rows for a in [t.get("from_address"), *(t.get("input_addresses") or [])] if a}
    ends = OrderedDict()
    for t in rows:
        for way, a in (("received", t.get("to_address")), ("sent", t.get("from_address"))):
            if direction == "forward" and way == "sent" or direction == "backward" and way == "received" or not a or a == "coinbase" or is_nobody(a):
                continue
            if way == "received" and a in payers and adapter.family == "UTXO":
                continue  # change goes back to the payer
            ends.setdefault((way, norm(network, a)), []).append({k: t.get(k) for k in ("amount", "asset", "contract")})
    when = found.get("timestamp")
    limit = {"date_from": when} if direction == "forward" else {"date_to": when} if direction == "backward" else {}
    if not ends or not when:
        raise NotFound("This transaction has no settled transfer with a time, so there is nothing to follow from it.")
    if len(ends) > 1:
        raise ChoiceNeeded("choose_seed", "This transaction has several wallets to start from. Choose one.",
                           [{"address": a, "way": way, "transfers": moved[:5]} for (way, a), moved in ends.items()], **limit)
    (_, seed), _ = ends.popitem()
    return {"seed": seed, **limit, "transaction": {"tx_hash": found["tx_hash"], "block": found.get("block"), "timestamp": when, "source": found.get("source")}}


# ---------------------------------------------------------------- the token to follow
class AssetFilter:
    """Which rows belong to the asset that was asked for."""

    def __init__(self, network: str, symbol: str, asset: str | None):
        self.asked, self.native, self.contracts, self.by_contract = asset, False, None, False
        self.basis = None
        if not asset:
            return
        listed = _listed_contracts().get((network, asset.strip().upper()))
        try:
            self.contracts, self.by_contract, self.basis = {norm(network, validate(network, asset.strip()))}, True, "the contract that was asked for"
            return
        except (InvalidAddress, ValueError):
            pass
        if listed:
            self.contracts, self.basis = set(listed), "the contract that the issuer lists"
        elif asset.strip().upper() == symbol.upper():
            self.native, self.basis = True, "the network's own coin"

    def settle(self, rows: list[dict], network: str) -> None:
        """An unlisted symbol gets its contract from the start wallet's history: the only one there, or the one the investigator chooses."""
        if not self.asked or self.native or self.contracts is not None:
            return
        if any((t.get("contract") or "") == self.asked or norm(network, str(t.get("contract") or "")) == norm(network, self.asked) for t in rows):
            self.contracts, self.by_contract, self.basis = {norm(network, self.asked)}, True, "the contract that was asked for"
            return
        seen: OrderedDict[str, int] = OrderedDict()
        for t in rows:
            if t.get("asset") == self.asked and not is_noise(t):
                seen[t.get("contract") or ""] = seen.get(t.get("contract") or "", 0) + 1
        if len(seen) > 1:
            raise ChoiceNeeded("choose_asset", f"{len(seen)} different tokens in this wallet's history are called {self.asked}. Choose the contract.",
                               [{"contract": c or None, "asset": self.asked, "transfers": n} for c, n in seen.items()])
        if seen:
            self.contracts, self.basis = {norm(network, c) if c else "" for c in seen}, "the only contract with this name in the start wallet's history"

    def keeps(self, t: dict, network: str) -> bool:
        if not self.asked:
            return True
        contract = norm(network, t["contract"]) if t.get("contract") else ""
        if self.native:
            return not contract and str(t.get("asset") or "").upper() == self.asked.strip().upper()
        if self.contracts is not None:
            return contract in self.contracts
        return t.get("asset") == self.asked or contract == norm(network, self.asked)

    def describe(self) -> dict | None:
        return None if not self.asked else {"asked": self.asked, "contracts": sorted(c for c in self.contracts or () if c), "basis": self.basis}


# ---------------------------------------------------------------- going on
KEEP_SECONDS, KEEP_TRACES, KEEP_ROWS, MAX_WALLETS = 900, 20, 200_000, 240
SETTINGS = ("network", "seed", "direction", "max_hops", "asset", "min_amount", "date_from", "date_to", "exclude", "target", "through_services")


class _Kept:
    def __init__(self):
        self.items: OrderedDict[str, dict] = OrderedDict()

    def _tidy(self) -> None:
        now = time.monotonic()
        for key in [k for k, v in self.items.items() if now - v["at"] > KEEP_SECONDS]:
            del self.items[key]
        while len(self.items) > KEEP_TRACES or len(self.items) > 1 and sum(v["rows"] for v in self.items.values()) > KEEP_ROWS:
            self.items.popitem(last=False)

    def put(self, user: dict, settings: dict, histories: dict) -> dict:
        """Histories that ended with an error or at a time limit are not kept, so they are read again."""
        good = {a: h for a, h in histories.items() if not h["errors"] and not set(h["truncation_reasons"]) & {"address_time_budget_exhausted", "trace_time_budget_exhausted", "trace_page_budget_exhausted"}}
        key = secrets.token_urlsafe(16)
        self.items[key] = {"user": user["id"], "tenant": user.get("tenant_id", "default"), "settings": settings, "histories": good, "at": time.monotonic(),
                           "rows": sum(len(h["items"]) for h in good.values())}
        self._tidy()
        return {"id": key, "until": (datetime.now(timezone.utc) + timedelta(seconds=KEEP_SECONDS)).isoformat(timespec="seconds")}

    def take(self, key: str, user: dict, settings: dict) -> dict | None:
        self._tidy()
        found = self.items.get(key)
        if not found or found["user"] != user["id"] or found["tenant"] != user.get("tenant_id", "default"):
            return None
        if found["settings"] != settings:
            raise ValueError("The settings changed since the first part of this trace. Start a new trace.")
        del self.items[key]
        return found["histories"]


KEPT = _Kept()


def unopened(result: dict) -> int:
    """Wallets that a longer trace with the same settings would still open."""
    return sum(1 for n in result["nodes"] if not n["expanded"] and n["hop"] < result["max_hops"] and n["role"] != "mint_or_burn" and not n.get("stopped_at_service"))
