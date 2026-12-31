"""One EVM address on every EVM network AMLPro reads (roadmap S4.14.01). Public nodes only.

For each network: the native balance, the number of transactions sent, whether there is code, and the stablecoins that their issuers list
there. An answer that did not come is "unknown", never "empty". Where the network's explorer is Blockscout, the other ERC-20 tokens the
address holds are listed apart: their names are what each contract says, they are not priced and not added to the value, because spam
tokens copy real names.
"""
import asyncio
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Path

from app.auth import get_current_user
from app.chains.base import ChainError, now_iso, scaled
from app.chains.registry import ORDER, get_adapter
from app.entitlements import finish as finish_search, reserve as reserve_search
from app.intel import usd_value
from app.intel.asset_registry import issuer_asset_records

router = APIRouter(prefix="/intel/portfolio", tags=["Wallet intelligence"])
SECONDS, PARALLEL, OTHER_SECONDS, MAX_OTHER = 10, 8, 6, 10
DECIMALS = {"USDC": 6, "USDT": 6, "EURC": 6}  # as the issuers state for the contracts in the registry
NOTE = ("A normal wallet has the same key on every EVM network, so activity elsewhere is the same key holder's. That is not true for contracts: "
        "the same contract address can belong to someone else on another network. Only the network's own coin and issuer-listed USDC and USDT are read, "
        "so other tokens are missing from the value; they are listed apart where the network's explorer can name them. Where the address sent no "
        "transaction, coins and tokens may have come from strangers.")
OTHER_NOTE = "Names and symbols are what each token contract says. Not issuer-listed, not priced, and often spam."


async def _other_tokens(adapter, address: str, listed: set[str]) -> dict:
    """ERC-20 tokens other than the issuer-listed ones, from the network's Blockscout explorer (S4.14.01)."""
    bases = [b for kind, b in (adapter.history_candidates() if hasattr(adapter, "history_candidates") else []) if kind == "blockscout"]
    if not bases:
        return {"state": "not_offered", "count": None, "items": [], "note": "This network's explorer cannot list tokens here."}
    key = {"apikey": adapter.blockscout_key} if "api.blockscout.com" in bases[0] and getattr(adapter, "blockscout_key", "") else None
    try:
        rows = await asyncio.wait_for(adapter.request("GET", f"{bases[0]}/addresses/{address}/token-balances", params=key, not_found_ok=True,
                                                      source="Blockscout", timeout=OTHER_SECONDS, attempts=1), OTHER_SECONDS + 1)
        tokens = adapter._token_rows(rows or []) if isinstance(rows or [], list) else None
    except (ChainError, asyncio.TimeoutError, AttributeError, TypeError, ValueError):
        tokens = None
    if tokens is None:
        return {"state": "unavailable", "count": None, "items": [], "note": "The explorer did not answer, so other tokens are unknown."}
    other = [t for t in tokens if t["contract"] and t["contract"] not in listed]
    return {"state": "read", "count": len(other), "items": [{"asset": str(t["asset"])[:40], "contract": t["contract"], "amount": str(t["balance"]),
                                                             "decimals_known": t.get("decimals_known", True)} for t in other[:MAX_OTHER]],
            "note": OTHER_NOTE}


async def _network(adapter, address: str, records: list[dict]) -> dict:
    out = {"network": adapter.id, "network_name": adapter.name, "symbol": adapter.symbol, "state": "unknown", "assets": [], "missing": []}
    call = "0x70a08231" + address[2:].rjust(64, "0")
    asked = [adapter.rpc("eth_getBalance", [address, "latest"], cache=False), adapter.rpc("eth_getTransactionCount", [address, "latest"], cache=False),
             adapter.rpc("eth_getCode", [address, "latest"], cache=False)]
    asked += [adapter.rpc("eth_call", [{"to": r["identifier"], "data": call}, "latest"], cache=False) for r in records]

    async def answer(request):
        try:
            return await asyncio.wait_for(request, SECONDS)
        except (ChainError, asyncio.TimeoutError):
            return None
    (balance, sent, code, *tokens), other = await asyncio.gather(asyncio.gather(*(answer(a) for a in asked)),
                                                                _other_tokens(adapter, address, {r["identifier"].lower() for r in records}))
    out["other_tokens"] = other

    def number(value):
        try:
            return int(value, 16)
        except (TypeError, ValueError):
            return None
    wei, count = number(balance), number(sent)
    if wei is None:
        out["missing"].append(adapter.symbol + " balance")
    elif wei:
        out["assets"].append({"asset": adapter.symbol, "contract": None, "amount": str(scaled(wei, 18))})
    for record, value in zip(records, tokens):
        raw = number(value)
        if raw is None:
            out["missing"].append(record["symbol"] + " balance")
        elif raw:
            out["assets"].append({"asset": record["symbol"], "contract": record["identifier"].lower(), "amount": str(scaled(raw, DECIMALS[record["symbol"]]))})
    if count is None:
        out["missing"].append("number of transactions")
    kind = None if not isinstance(code, str) else "wallet" if code in ("0x", "0x0", "") else "delegated wallet" if code.lower().startswith("0xef0100") else "contract"
    if kind is None:
        out["missing"].append("contract code")
    out.update(transactions_sent=count, kind=kind)
    if out["assets"] or count or kind in ("contract", "delegated wallet"):
        out["state"] = "used"
    elif not out["missing"]:
        out["state"] = "empty"
    return out


async def build(address: str) -> dict:
    adapters = [a for a in (get_adapter(n) for n in ORDER) if a.family == "EVM"]
    try:
        address = adapters[0].validate(address).lower()
    except (ChainError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Enter an EVM address (0x and 40 characters)") from exc
    gate = asyncio.Semaphore(PARALLEL)
    records = [r for r in issuer_asset_records() if r["symbol"] in DECIMALS]

    async def one(adapter):
        async with gate:
            return await _network(adapter, address, [r for r in records if r["network"] == adapter.id])
    rows = list(await asyncio.gather(*(one(a) for a in adapters)))
    keys = {}
    for row in rows:
        for asset in row["assets"]:
            key = usd_value.coin_key(row["network"], {"asset": asset["asset"], "contract": asset["contract"], "kind": "token" if asset["contract"] else None}, row["symbol"])
            if key:
                keys.setdefault(key, []).append(asset)
    prices, price_error, wanted = {}, None, sorted(keys)
    try:
        for start in range(0, len(wanted), usd_value.MAX_ASSETS):
            prices.update(await usd_value.fetch_prices(wanted[start:start + usd_value.MAX_ASSETS], None))
    except ChainError as exc:
        price_error = str(exc)
    total, unpriced = Decimal(0), 0
    for key, assets in keys.items():
        try:
            price = Decimal(str(prices[key]["price"]))
        except (KeyError, ArithmeticError):
            continue
        for asset in assets:
            value = Decimal(asset["amount"]) * price
            asset["usd_value"] = format(value, ".2f")
            total += value
    for row in rows:
        unpriced += sum("usd_value" not in a for a in row["assets"])
        row["usd_value"] = format(sum((Decimal(a["usd_value"]) for a in row["assets"] if "usd_value" in a), Decimal(0)), ".2f") if any("usd_value" in a for a in row["assets"]) else None
    rows.sort(key=lambda r: ({"used": 0, "unknown": 1, "empty": 2}[r["state"]], -float(r["usd_value"] or 0), r["network_name"]))
    count = {s: sum(r["state"] == s for r in rows) for s in ("used", "empty", "unknown")}
    priced = any(r["usd_value"] for r in rows)
    return {"address": address, "networks": rows, "counts": count, "networks_checked": len(rows), "total_usd": format(total, ".2f") if priced else None,
            "total_is_partial": bool(unpriced or count["unknown"] or any(r["missing"] for r in rows) or any(r["other_tokens"]["count"] for r in rows)),
            "unpriced": unpriced, "other_tokens": sum(r["other_tokens"]["count"] or 0 for r in rows),
            "prices": {"source": usd_value.SOURCE, "error": price_error}, "retrieved_at": now_iso(), "note": NOTE}


@router.get("/{address}")
async def portfolio(address: str = Path(..., min_length=42, max_length=42), user=Depends(get_current_user)):
    """Uses one wallet search, returned when no network answered."""
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await build(address)
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, result["counts"]["unknown"] < result["networks_checked"])
    return result
