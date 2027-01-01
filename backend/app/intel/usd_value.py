"""USD value of a transaction's transfers at the time they happened, or now (DefiLlama coins API, free, no key).

Investigators and MLROs need "how much was this worth then", not today's price. Prices come from
coins.llama.fi/prices/historical/{unix_time}/{coins}, which aggregates public market data. Each value states its
price, the price's own timestamp and DefiLlama's confidence, so a reader can judge it. "Value now" (S2.15.02) is
a separate request against /prices/current; the two valuations are never added or mixed. Assets DefiLlama does not
price are listed as "not priced" rather than guessed. Read-only; amounts are never changed.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.auth import get_current_user
from app.chains.base import ChainError, now_iso
from app.chains.registry import UnknownNetwork, get_adapter

API = "https://coins.llama.fi/prices/historical"
CURRENT_API = "https://coins.llama.fi/prices/current"
SOURCE = {"name": "DefiLlama coins API", "url": "https://coins.llama.fi", "website": "https://defillama.com",
          "documentation": "https://api-docs.defillama.com/",
          "terms": "https://enterprise.defillama.com/terms"}
SEARCH_WIDTH = "6h"   # how far from the transaction time a price may be
MAX_PRICE_DELTA_SECONDS = 6 * 60 * 60
MAX_ASSETS = 40
# A "value now" quote older than this is marked stale; one older than MAX_PRICE_DELTA_SECONDS is not used at all.
STALE_AFTER_SECONDS = 60 * 60
MAX_FUTURE_SKEW_SECONDS = 5 * 60   # tolerated clock difference for a current quote
ESTIMATE_WARNING = "A market price is an estimate, not the amount anybody paid or received; illiquid tokens can be mispriced."
# DefiLlama chain names for contract tokens, and CoinGecko ids for native coins.
CHAINS = {"ethereum": "ethereum", "bnb-smart-chain": "bsc", "polygon": "polygon", "arbitrum-one": "arbitrum",
          "optimism": "optimism", "avalanche-c": "avax", "base": "base", "sonic": "sonic", "scroll": "scroll",
          "celo": "celo", "mantle": "mantle", "zksync-era": "era", "tron": "tron", "solana": "solana"}
NATIVE = {"bitcoin": "bitcoin", "ethereum": "ethereum", "tron": "tron", "bnb-smart-chain": "binancecoin",
          "polygon": "polygon-ecosystem-token", "arbitrum-one": "ethereum", "optimism": "ethereum", "base": "ethereum",
          "avalanche-c": "avalanche-2", "solana": "solana", "litecoin": "litecoin", "dogecoin": "dogecoin",
          "bitcoin-cash": "bitcoin-cash", "xrp-ledger": "ripple", "cardano": "cardano", "ton": "the-open-network",
          "stellar": "stellar", "algorand": "algorand", "cosmos": "cosmos", "near": "near", "sonic": "sonic-3",
          "scroll": "ethereum", "zksync-era": "ethereum", "celo": "celo", "mantle": "mantle",
          "rootstock": "rootstock", "fuse": "fuse-network-token", "metis": "metis-token", "flare": "flare-networks",
          **dict.fromkeys(("unichain", "ink", "soneium", "worldchain", "manta-pacific", "boba", "shape"), "ethereum")}
router = APIRouter(prefix="/intel/usd", tags=["USD value"])

# Historical price confidence (S2.15.01). A deterministic, documented rule, not a model: it combines how far the quote's
# own timestamp is from the transaction time with the confidence DefiLlama reports for that quote. It describes the
# reliability of the price estimate only; it is never a statement about the parties or the funds.
CONFIDENCE_LEVELS = ("high", "medium", "low")
HIGH_MAX_DELTA_SECONDS = 60 * 60
MEDIUM_MAX_DELTA_SECONDS = 3 * 60 * 60
HIGH_MIN_PROVIDER_CONFIDENCE = Decimal("0.9")
MEDIUM_MIN_PROVIDER_CONFIDENCE = Decimal("0.7")
CONFIDENCE_METHOD = ("Price confidence is high when the quote is within 1 hour of the transaction and the source "
                     "reports confidence of at least 0.9; medium within 3 hours and at least 0.7; otherwise low. A quote "
                     "without source confidence is at most medium. It rates the price estimate only, not the parties.")


def price_confidence(delta_seconds: int, provider_confidence: Decimal | None) -> dict:
    """Rate one historical quote. Returns the level and the reasons that lowered it (empty for an unqualified high)."""
    reasons, gap = [], abs(int(delta_seconds))
    if gap <= HIGH_MAX_DELTA_SECONDS:
        time_level = 0
    elif gap <= MEDIUM_MAX_DELTA_SECONDS:
        time_level = 1
        reasons.append("quote_more_than_1h_from_transaction")
    else:
        time_level = 2
        reasons.append("quote_more_than_3h_from_transaction")
    if provider_confidence is None:
        source_level = 1
        reasons.append("source_confidence_missing")
    elif provider_confidence >= HIGH_MIN_PROVIDER_CONFIDENCE:
        source_level = 0
    elif provider_confidence >= MEDIUM_MIN_PROVIDER_CONFIDENCE:
        source_level = 1
        reasons.append("source_confidence_below_0.9")
    else:
        source_level = 2
        reasons.append("source_confidence_below_0.7")
    return {"level": CONFIDENCE_LEVELS[max(time_level, source_level)], "reasons": reasons}


def confidence_summary(rows: list[dict]) -> dict:
    counts = {level: 0 for level in CONFIDENCE_LEVELS}
    for row in rows:
        level = (row.get("price_confidence") or {}).get("level")
        if level in counts:
            counts[level] += 1
    rated = [level for level in CONFIDENCE_LEVELS if counts[level]]
    return {**counts, "lowest": rated[-1] if rated else None, "method": CONFIDENCE_METHOD}


def coin_key(network: str, item: dict, native_symbol: str) -> str | None:
    contract = item.get("contract")
    if contract and item.get("kind") in (None, "token"):
        chain = CHAINS.get(network)
        return f"{chain}:{contract}" if chain else None
    if not contract and item.get("asset") == native_symbol and network in NATIVE:
        return f"coingecko:{NATIVE[network]}"
    return None


def _unix(ts) -> int | None:
    """Convert an ISO timestamp deterministically; naive chain timestamps are interpreted as UTC."""
    try:
        parsed = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp())
    except (OverflowError, OSError, TypeError, ValueError):
        return None


def apply_prices(network: str, tx: dict, prices: dict, native_symbol: str, now: int | None = None) -> dict:
    """Value each transfer. Without ``now`` the quotes are judged against the transaction time, with it against now."""
    rows, total, priced, unpriced = [], Decimal(0), 0, []
    transaction_time = _unix(tx.get("timestamp"))
    for item in tx.get("transfers") or []:
        key = coin_key(network, item, native_symbol)
        quote = prices.get(key) if key else None
        row = {"from_address": item.get("from_address"), "to_address": item.get("to_address"), "asset": item.get("asset"),
               "amount": item.get("amount"), "contract": item.get("contract"), "coin": key}
        reason = None
        try:
            amount = Decimal(str(item.get("amount")))
            if not amount.is_finite():
                amount = None
        except (InvalidOperation, TypeError, ValueError):
            amount = None
        if amount is None:
            reason = "invalid_transfer_amount"
        elif not isinstance(quote, dict) or quote.get("price") is None:
            reason = "price_unavailable"
        else:
            try:
                price = Decimal(str(quote["price"]))
                timestamp = quote.get("timestamp")
                if isinstance(timestamp, bool) or timestamp is None:
                    raise ValueError("invalid timestamp")
                timestamp_decimal = Decimal(str(timestamp))
                if not timestamp_decimal.is_finite() or timestamp_decimal != timestamp_decimal.to_integral_value():
                    raise ValueError("invalid timestamp")
                quote_time = int(timestamp_decimal)
                price_float = float(price)
                if not price.is_finite() or price <= 0 or not math.isfinite(price_float):
                    raise ValueError("invalid price")
                price_time = datetime.fromtimestamp(quote_time, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except (InvalidOperation, OverflowError, TypeError, ValueError):
                reason = "invalid_price_quote"
            else:
                if now is None and transaction_time is None:
                    reason = "transaction_time_unavailable"
                elif now is None and abs(quote_time - transaction_time) > MAX_PRICE_DELTA_SECONDS:
                    reason = "price_outside_search_window"
                elif now is not None and quote_time - now > MAX_FUTURE_SKEW_SECONDS:
                    reason = "invalid_price_quote"
                elif now is not None and now - quote_time > MAX_PRICE_DELTA_SECONDS:
                    reason = "price_too_old"
                else:
                    delta = None if now is not None else quote_time - transaction_time
                    confidence = quote.get("confidence")
                    try:
                        confidence_value = Decimal(str(confidence)) if confidence is not None else None
                        if confidence_value is not None and (not confidence_value.is_finite() or not 0 <= confidence_value <= 1):
                            confidence_value = None
                    except (InvalidOperation, TypeError, ValueError):
                        confidence_value = None
                    try:
                        usd_value = format((amount * price).quantize(Decimal("0.01")), "f")
                    except InvalidOperation:
                        reason = "valuation_out_of_range"
                    else:
                        row.update(usd_value=usd_value, usd_price=price_float, price_time=price_time,
                                   confidence=float(confidence_value) if confidence_value is not None else None)
                        if now is None:
                            row.update(price_time_delta_seconds=delta,
                                       price_confidence=price_confidence(delta, confidence_value))
                        else:
                            age = max(0, now - quote_time)
                            row.update(price_age_seconds=age, price_stale=age > STALE_AFTER_SECONDS)
                        total += amount * price
                        priced += 1
        if reason:
            row.update(usd_value=None, price_unavailable_reason=reason)
            unpriced.append(item.get("asset") or "?")
        rows.append(row)
    unpriced_assets = sorted(set(unpriced))
    return {"rows": rows, "total_usd": format(total.quantize(Decimal("0.01")), "f") if priced else None,
            "priced": priced, "not_priced": unpriced_assets, "total_is_partial": bool(priced and unpriced_assets),
            "price_confidence": confidence_summary(rows)}


async def fetch_prices(keys: list[str], when: int | None, client: httpx.AsyncClient | None = None) -> dict:
    """Quotes at ``when`` (unix seconds), or the latest quotes when it is None."""
    if not keys:
        return {}
    own = client is None
    client = client or httpx.AsyncClient(timeout=15, follow_redirects=False)
    base = CURRENT_API if when is None else f"{API}/{when}"
    try:
        r = await client.get(f"{base}/{','.join(keys[:MAX_ASSETS])}", params={"searchWidth": SEARCH_WIDTH})
        if r.status_code != 200:
            raise ChainError(f"DefiLlama prices answered HTTP {r.status_code}")
        body = r.json()
        coins = body.get("coins") if isinstance(body, dict) else None
        if not isinstance(coins, dict):
            raise ChainError("DefiLlama prices answered in an unexpected form")
        return {k: v for k, v in coins.items() if isinstance(v, dict)}
    except (httpx.HTTPError, ValueError) as exc:
        raise ChainError(f"DefiLlama prices unavailable ({type(exc).__name__})") from exc
    finally:
        if own:
            await client.aclose()


@router.get("/tx/{network}/{tx_hash}")
async def transaction_usd(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"),
                          tx_hash: str = Path(min_length=8, max_length=160),
                          at: str = Query("then", pattern="^(then|now)$"), user=Depends(get_current_user)):
    """USD value of each transfer at its block time (at=then) or now (at=now). Estimates from public market data."""
    try:
        adapter = get_adapter(network)
        tx = await adapter.transaction(tx_hash)
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail="Unknown network") from None
    except ChainError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from None
    when = _unix(tx.get("timestamp"))
    if when is None and at == "then":
        raise HTTPException(status_code=409, detail="The transaction has no timestamp, so a historical price cannot be chosen.")
    keys = sorted({k for i in tx.get("transfers") or [] if (k := coin_key(network, i, adapter.symbol))})
    try:
        prices = await fetch_prices(keys, when if at == "then" else None)
        error = None
    except ChainError as exc:
        prices, error = {}, str(exc)
    retrieved_at = now_iso()
    out = apply_prices(network, tx, prices, adapter.symbol, now=_unix(retrieved_at) if at == "now" else None)
    if at == "now":
        del out["price_confidence"]   # the confidence rule is defined for historical quotes only
        basis = "Estimated value now from the latest public market prices, not the value at the time of the transfer. "
    else:
        basis = "Estimated value at the transaction time from public market prices. "
    return {"network": network, "tx_hash": tx.get("tx_hash"), "timestamp": tx.get("timestamp"), "valuation": at, **out,
            "error": error, "source": SOURCE, "retrieved_at": retrieved_at, "note": basis + ESTIMATE_WARNING}
