"""Second, on-chain price for a transaction's own coin (roadmap S2.15.03). Read only; free; no price provider.

The historical USD value of a transfer comes from one market-data source (usd_value.py). This compares it with a price that
AMLPro works out itself from the blockchain: the price after the last trade in an official Uniswap V3 pool of the network's coin
against USDC or USDT, before the transaction's block. Only public chain data is read, through the same public nodes as the rest
of the page, so no data licence of a price provider is involved.

Limits that the answer states: one pool is one market; a dollar stablecoin is counted as 1 US dollar; the pool is chosen by what
it holds today, not at the transaction time; only the network's own coin (and its wrapped form) is compared.
"""
from __future__ import annotations

from decimal import Decimal, localcontext

from fastapi import APIRouter, Depends, HTTPException, Path

from app.auth import get_current_user
from app.chains.base import ChainError, now_iso, ts_iso
from app.chains.registry import UnknownNetwork, get_adapter
from app.intel import oracle_check, usd_value
from app.intel.contract_control import _log_base, _logs, topic
from app.intel.contract_forensics import _word_address
from app.intel.defi import _official_pool_manager as _official
from app.intel.governance import _ask_all, _header

router = APIRouter(prefix="/intel/usd", tags=["USD value"])
SWAP = topic("Swap(address,address,int256,int256,uint160,uint128,int24)")
WINDOW = 100            # blocks per log request
MAX_WINDOWS = 6         # so at most 600 blocks before the transaction are read
MAX_GAP_SECONDS = 3600  # a trade further than this from the transaction is not used
SOURCE = {"name": "Uniswap V3 pool on the blockchain (read by AMLPro)", "kind": "on-chain"}
NOTES = (
    "The on-chain price is the price after one pool's last trade before the transaction's block. One pool is one market, and a trade can move it.",
    "A difference is a fact to look into, not proof that either price is wrong.")


def swap_price(data: str, decimals: tuple[int, int], coin_is_token0: bool) -> Decimal | None:
    """Dollars per coin from a Swap event's data (amount0, amount1, sqrtPriceX96, liquidity, tick)."""
    if len(data) < 64 * 5:
        return None
    root = int(data[128:192], 16)
    if not root:
        return None
    with localcontext() as ctx:
        ctx.prec = 40
        raw = (Decimal(root) / Decimal(2) ** 96) ** 2 * Decimal(10) ** (decimals[0] - decimals[1])  # token1 per token0
        if raw <= 0:
            return None
        return raw if coin_is_token0 else 1 / raw


def difference(market: Decimal | None, chain: Decimal | None) -> str | None:
    """How far the market-data price is above (+) or below (-) the on-chain price, in percent."""
    return format((market / chain - 1) * 100, "+.3f") if market and chain else None


async def _last_trade(adapter, pool: str, before: int) -> dict | None:
    end = before - 1
    for _ in range(MAX_WINDOWS):
        if end < 0:
            return None
        start = max(0, end - WINDOW + 1)
        found = [x for x in (_log_base(log, {pool}, start, end) for log in await _logs(adapter, pool, [SWAP], start, end)) if x]
        if found:
            return max(found, key=lambda x: (x["block"], x["log_index"]))
        end = start - 1
    return None


async def coin_price_before(network: str, block: int, adapter) -> dict:
    """The on-chain coin price before ``block``. ``state`` is FOUND or NOT_FOUND with a reason."""
    factory = _official(network, "Uniswap V3 Factory")
    out = {"state": "NOT_FOUND", "reason": None, "price": None, "pool": None, "trade_block": None, "trade_time": None,
           "trade_tx": None, "how_chosen": None, "assumptions": []}
    if not factory:
        return {**out, "reason": "AMLPro knows no official Uniswap V3 factory on this network, so there is no on-chain price."}
    coin = await oracle_check._coin(adapter, network, "latest")
    pool, how = await oracle_check._find(adapter, network, (adapter.symbol, "USD"), coin, factory, "latest")
    out["how_chosen"] = how + " Chosen by what the pools hold today, not at the transaction time." if pool else how
    if not pool:
        return {**out, "reason": how}
    (t0, t1), failed = await _ask_all(adapter, pool, [("token0()", None, "latest"), ("token1()", None, "latest")])
    tokens = [_word_address(t0), _word_address(t1)]
    if failed or None in tokens or coin not in tokens:
        return {**out, "reason": "The pool's tokens could not be read."}
    meta = [await adapter._token_meta(t) for t in tokens]
    digits = tuple(d for _, d in meta)
    if any(d is None or not 0 <= d <= 36 for d in digits):
        return {**out, "reason": "A token of the pool does not give its number of decimals."}
    dollar = meta[1 - tokens.index(coin)][0] or "the stablecoin"
    out.update(pool=pool, assumptions=[f"1 {dollar} is counted as 1 US dollar.", "The network's coin and its wrapped form have the same price."])
    trade = await _last_trade(adapter, pool, block)
    if not trade:
        return {**out, "reason": f"The pool had no trade in the {WINDOW * MAX_WINDOWS} blocks before the transaction."}
    header = await _header(adapter, trade["block"])
    price = swap_price(trade["data"], digits, tokens.index(coin) == 0)
    if price is None:
        return {**out, "reason": "The pool's last trade does not give a usable price."}
    with localcontext() as ctx:
        ctx.prec = 12
        shown = format(+price, "f")
    return {**out, "state": "FOUND", "price": shown, "trade_block": trade["block"], "trade_tx": trade["tx_hash"],
            "trade_time": ts_iso(header["time"]) if header else None, "trade_unix": header["time"] if header else None}


async def compare(network: str, tx_hash: str, adapter=None, fetch=usd_value.fetch_prices) -> dict:
    adapter = adapter or get_adapter(network)
    tx = await adapter.transaction(tx_hash)
    when, block = usd_value._unix(tx.get("timestamp")), tx.get("block")
    native = usd_value.NATIVE.get(network)
    out = {"network": network, "tx_hash": tx.get("tx_hash"), "timestamp": tx.get("timestamp"), "asset": adapter.symbol, "state": "NOT_COMPARED",
           "reason": None, "market": None, "onchain": None, "difference_percent": None, "notes": list(NOTES),
           "sources": {"market": usd_value.SOURCE, "onchain": SOURCE}}

    def done(reason=None):
        return {**out, "reason": reason, "retrieved_at": now_iso()}
    if when is None or not isinstance(block, int):
        return done("The transaction has no time or block, so no historical price can be chosen.")
    if not native:
        return done("No market-data price is known for this network's coin.")
    key = f"coingecko:{native}"
    try:
        quote = (await fetch([key], when)).get(key) or {}
        market = Decimal(str(quote["price"])) if quote.get("price") is not None else None
    except (ChainError, ArithmeticError, ValueError):
        quote, market = {}, None
    stamp = quote.get("timestamp") if isinstance(quote.get("timestamp"), int) else None
    out["market"] = {"price": format(market, "f") if market and market > 0 else None, "price_time": ts_iso(stamp) if stamp else None}
    chain = await coin_price_before(network, block, adapter)
    gap = abs(chain["trade_unix"] - when) if chain.get("trade_unix") else None
    chain.pop("trade_unix", None)
    out["onchain"] = {**chain, "seconds_before_transaction": None if gap is None else gap}
    if chain["state"] != "FOUND":
        return done(chain["reason"])
    if gap is None or gap > MAX_GAP_SECONDS:
        return done("The pool's last trade before the transaction is more than an hour away from it, so it is not compared.")
    if not out["market"]["price"]:
        return done("The market-data source gave no price for this time, so only the on-chain price is shown.")
    out["difference_percent"] = difference(market, Decimal(chain["price"]))
    out["state"] = "COMPARED"
    return done()


@router.get("/compare/{network}/{tx_hash}")
async def price_comparison(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"), tx_hash: str = Path(pattern=r"^0x[0-9a-fA-F]{64}$"),
                           user=Depends(get_current_user)):
    """S2.15.03: the historical market-data price of the transaction's coin beside a price read from the blockchain."""
    try:
        adapter = get_adapter(network)
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail="Unknown network") from None
    if not hasattr(adapter, "_token_meta"):
        raise HTTPException(status_code=422, detail="An on-chain price is read only on EVM networks.")
    from app.intel.defi import _metered_pool_history as _metered
    return await _metered(user, lambda: compare(network, tx_hash, adapter))
