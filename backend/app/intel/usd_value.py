"""USD value of a transaction's transfers at the time they happened (DefiLlama coins API, free, no key).

Investigators and MLROs need "how much was this worth then", not today's price. Prices come from
coins.llama.fi/prices/historical/{unix_time}/{coins}, which aggregates public market data. Each value states its
price, the price's own timestamp and DefiLlama's confidence, so a reader can judge it. Assets DefiLlama does not
price are listed as "not priced" rather than guessed. Read-only; amounts are never changed.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path

from app.auth import get_current_user
from app.chains.base import ChainError, now_iso
from app.chains.registry import UnknownNetwork, get_adapter

API = "https://coins.llama.fi/prices/historical"
SOURCE = {"name": "DefiLlama coins API", "url": "https://coins.llama.fi", "terms": "https://defillama.com/docs/api"}
SEARCH_WIDTH = "6h"   # how far from the transaction time a price may be
MAX_ASSETS = 40
# DefiLlama chain names for contract tokens, and CoinGecko ids for native coins.
CHAINS = {"ethereum": "ethereum", "bnb-smart-chain": "bsc", "polygon": "polygon", "arbitrum-one": "arbitrum",
          "optimism": "optimism", "avalanche-c": "avax", "base": "base", "sonic": "sonic", "scroll": "scroll",
          "celo": "celo", "mantle": "mantle", "zksync-era": "era", "tron": "tron", "solana": "solana"}
NATIVE = {"bitcoin": "bitcoin", "ethereum": "ethereum", "tron": "tron", "bnb-smart-chain": "binancecoin",
          "polygon": "polygon-ecosystem-token", "arbitrum-one": "ethereum", "optimism": "ethereum", "base": "ethereum",
          "avalanche-c": "avalanche-2", "solana": "solana", "litecoin": "litecoin", "dogecoin": "dogecoin",
          "bitcoin-cash": "bitcoin-cash", "xrp-ledger": "ripple", "cardano": "cardano", "ton": "the-open-network",
          "stellar": "stellar", "algorand": "algorand", "cosmos": "cosmos", "near": "near", "sonic": "sonic-3",
          "scroll": "ethereum", "zksync-era": "ethereum", "celo": "celo", "mantle": "mantle"}
router = APIRouter(prefix="/intel/usd", tags=["USD value"])


def coin_key(network: str, item: dict, native_symbol: str) -> str | None:
    contract = item.get("contract")
    if contract and item.get("kind") in (None, "token"):
        chain = CHAINS.get(network)
        return f"{chain}:{contract}" if chain else None
    if not contract and item.get("asset") == native_symbol and network in NATIVE:
        return f"coingecko:{NATIVE[network]}"
    return None


def _unix(ts) -> int | None:
    try:
        return int(datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return None


def apply_prices(network: str, tx: dict, prices: dict, native_symbol: str) -> dict:
    rows, total, priced, unpriced = [], Decimal(0), 0, []
    for item in tx.get("transfers") or []:
        key = coin_key(network, item, native_symbol)
        p = prices.get(key) if key else None
        row = {"from_address": item.get("from_address"), "to_address": item.get("to_address"), "asset": item.get("asset"),
               "amount": item.get("amount"), "contract": item.get("contract"), "coin": key}
        try:
            amount = Decimal(str(item.get("amount")))
        except (InvalidOperation, TypeError):
            amount = None
        if p and p.get("price") is not None and amount is not None:
            value = amount * Decimal(str(p["price"]))
            row.update(usd_value=format(value.quantize(Decimal("0.01")), "f"), usd_price=p["price"],
                       price_time=datetime.fromtimestamp(p["timestamp"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if p.get("timestamp") else None,
                       confidence=p.get("confidence"))
            total += value
            priced += 1
        else:
            row["usd_value"] = None
            unpriced.append(item.get("asset") or "?")
        rows.append(row)
    return {"rows": rows, "total_usd": format(total.quantize(Decimal("0.01")), "f") if priced else None,
            "priced": priced, "not_priced": sorted(set(unpriced))}


async def fetch_prices(keys: list[str], when: int, client: httpx.AsyncClient | None = None) -> dict:
    if not keys:
        return {}
    own = client is None
    client = client or httpx.AsyncClient(timeout=15, follow_redirects=False)
    try:
        r = await client.get(f"{API}/{when}/{','.join(keys[:MAX_ASSETS])}", params={"searchWidth": SEARCH_WIDTH})
        if r.status_code != 200:
            raise ChainError(f"DefiLlama prices answered HTTP {r.status_code}")
        coins = (r.json() or {}).get("coins") or {}
        return {k: v for k, v in coins.items() if isinstance(v, dict)}
    except (httpx.HTTPError, ValueError) as exc:
        raise ChainError(f"DefiLlama prices unavailable ({type(exc).__name__})") from exc
    finally:
        if own:
            await client.aclose()


@router.get("/tx/{network}/{tx_hash}")
async def transaction_usd(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"),
                          tx_hash: str = Path(min_length=8, max_length=160), user=Depends(get_current_user)):
    """USD value of each transfer in a transaction at its block time. Prices are estimates from public market data."""
    try:
        adapter = get_adapter(network)
        tx = await adapter.transaction(tx_hash)
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail="Unknown network") from None
    except ChainError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from None
    when = _unix(tx.get("timestamp"))
    if when is None:
        raise HTTPException(status_code=409, detail="The transaction has no timestamp, so a historical price cannot be chosen.")
    keys = sorted({k for i in tx.get("transfers") or [] if (k := coin_key(network, i, adapter.symbol))})
    try:
        prices = await fetch_prices(keys, when)
        error = None
    except ChainError as exc:
        prices, error = {}, str(exc)
    out = apply_prices(network, tx, prices, adapter.symbol)
    return {"network": network, "tx_hash": tx.get("tx_hash"), "timestamp": tx.get("timestamp"), **out,
            "error": error, "source": SOURCE, "retrieved_at": now_iso(),
            "note": "Estimated value at the transaction time from public market prices. Not an exchange rate a party "
                    "actually received; illiquid tokens can be mispriced."}
