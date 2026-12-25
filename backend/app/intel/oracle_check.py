"""Price feed against a second on-chain price (roadmap S5.11.01). Read only; evidence, not a verdict.

A feed that answers like a Chainlink aggregator is compared with the time-weighted average price (TWAP) of one Uniswap V3 pool. Both are read
at the same block. The feed's answer is from the moment of its last update, so the pool's average that ended at that moment is compared too.

A difference is only given when the feed's pair and the pool's tokens fit. A stablecoin counted as US dollar, or wrapped coin as coin, is named as
an assumption. The feed's promised update interval is not on the chain, so its age is shown beside the gaps between its own last rounds.
"""
import asyncio
import re
import time
from decimal import Decimal, localcontext

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.chains.abi import function_selector
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.chains.evm import _abi_string
from app.intel import governance
from app.intel.asset_registry import issuer_asset_records
from app.intel.contract_forensics import _number, _word_address
from app.intel.defi import _official_pool_manager as _official
from app.intel.governance import ADDRESS, NET, _answer, _ask, _ask_all, plain

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
WINDOWS = (1800, 300)       # seconds of the average; the short one only when the pool keeps too little history
FEES = (100, 500, 3000, 10000)
PAST_ROUNDS = 6
BEHIND = 2                  # blocks behind the newest, so that every public node has the block
SECONDS = 40
REGISTRY = {"ethereum": "0x47fb2585d2c56fe188d0e6ec628a38b74fceeedf"}  # Chainlink Feed Registry (docs.chain.link/data-feeds/feed-registry)
DOLLARS = {"USDC", "USDT", "DAI", "USDS", "PYUSD"}
WRAPPED = {"WETH": "ETH", "WBTC": "BTC", "CBBTC": "BTC", "WBNB": "BNB", "WAVAX": "AVAX", "WPOL": "POL"}
RENAMED = {"MATIC": "POL"}  # Polygon renamed its coin one to one; the feed kept the old name
NOTES = (
    "A difference is a fact to look into, not proof of manipulation or of a broken feed. Feeds update only after a set price move or time, and one pool is one market.",
    "The pool's price can be moved by trading in it. The less it holds, the cheaper that is. Its average reacts slower than its present price.",
    "Which protocols use this feed is not known from this check.")


def _signed(word: str) -> int:
    value = int(word, 16)
    return value - (1 << 256) if value >> 255 else value


def _words(answer: str | None, count: int) -> list[str] | None:
    return [answer[2 + 64 * i:66 + 64 * i] for i in range(count)] if answer and len(answer) >= 2 + 64 * count else None


def _show(value: Decimal | None) -> str | None:
    return None if value is None else format(+value.normalize(), "f")


def _percent(feed: Decimal, other: Decimal | None) -> str | None:
    """How far the feed is above (+) or below (-) the other price."""
    return format((feed / other - 1) * 100, "+.3f") if other else None


# ---------------------------------------------------------------- the feed
async def _feed(adapter, network: str, address: str, block: str, now: int) -> dict:
    (raw, decimals, text, aggregator, owner), failed = await _ask_all(
        adapter, address, [(n, None, block) for n in ("latestRoundData()", "decimals()", "description()", "aggregator()", "owner()")])
    if {"latestRoundData()", "decimals()"} & set(failed):
        raise SourceUnavailable("The feed could not be read just now, so its price is unknown")
    words = _words(raw, 5)
    if not words or not decimals or int(decimals, 16) > 36:
        raise ValueError("This contract does not answer like a Chainlink price feed (latestRoundData and decimals)")
    round_id, answer, updated = int(words[0], 16), _signed(words[1]), int(words[3], 16)
    digits, notes = int(decimals, 16), []
    known = 0 < updated <= now
    if answer <= 0:
        notes.append("The feed's answer is zero or negative, so it is not a usable price.")
    if not known:
        notes.append("The feed gives no usable time for its last update, so its age is unknown.")
    past = await asyncio.gather(*(_ask(adapter, address, "getRoundData(uint80)", round_id - i, block) for i in range(1, PAST_ROUNDS + 1)
                                  if (round_id & (1 << 64) - 1) > i), return_exceptions=True)
    times = [updated] if known else []
    for got in past:
        rows = None if isinstance(got, ChainError) else _words(got, 5) if not isinstance(got, BaseException) else None
        if isinstance(got, BaseException) and not isinstance(got, ChainError):
            raise got
        stamp = int(rows[3], 16) if rows else 0
        if not times or not 0 < stamp <= times[-1]:
            break  # a missing round makes the older gaps unknown
        times.append(stamp)
    gaps = [a - b for a, b in zip(times, times[1:])]
    listed, source = None, _word_address(aggregator)
    if network in REGISTRY and source:
        try:
            found = await _answer(adapter, REGISTRY[network], function_selector("isFeedEnabled(address)") + source[2:].rjust(64, "0"), block)
            listed = None if found is None else int(found, 16) == 1
        except ChainError:
            listed = None
    return {"address": address, "description": plain(_abi_string(text), 80) if text else None, "decimals": digits, "raw_answer": str(answer),
            "price": scaled(answer, digits) if answer > 0 else None, "round": str(round_id), "updated_at": ts_iso(updated) if known else None,
            "age_seconds": now - updated if known else None, "past_gaps_seconds": gaps, "longest_past_gap_seconds": max(gaps, default=None),
            "aggregator": source, "owner": _word_address(owner), "in_feed_registry": listed, "notes": notes, "updated": updated if known else None}


# ---------------------------------------------------------------- the pool
def _side(network: str, native: str, token: dict, wanted: str, coin: str | None) -> tuple[bool, str | None]:
    """(the token stands for this side of the feed's pair, the assumption that this takes)."""
    symbol, name = (token["symbol"] or "").upper(), wanted.upper()
    if name == "USD" and symbol in DOLLARS:
        return True, f"1 {token['symbol']} is counted as 1 US dollar; {token['symbol']}'s own distance from a dollar is part of the difference."
    if coin and token["address"] == coin:
        old = RENAMED.get(name) == native.upper()
        return old or name == native.upper(), f"The feed's {name} is counted as {native}, its new name." if old else None
    if WRAPPED.get(symbol) == name:
        return True, f"1 {token['symbol']} is counted as 1 {name}."
    return bool(symbol) and symbol == name, None


async def _coin(adapter, network: str, block: str) -> str | None:
    """The network's wrapped coin, as Uniswap's own position manager names it."""
    manager = _official(network, "Uniswap V3 NonfungiblePositionManager")
    try:
        return _word_address(await _ask(adapter, manager["address"], "WETH9()", None, block)) if manager else None
    except ChainError:
        return None


async def _get_pool(adapter, factory: str, a: str, b: str, fee: int, block: str) -> str | None:
    found = _word_address(await _answer(adapter, factory, function_selector("getPool(address,address,uint24)") + a[2:].rjust(64, "0") + b[2:].rjust(64, "0")
                                        + format(fee, "064x"), block))
    return found if found and int(found, 16) else None


async def _held(adapter, token: str, holder: str, block: str) -> int | None:
    try:
        got = _words(await _ask(adapter, token, "balanceOf(address)", int(holder, 16), block), 1)
    except ChainError:
        return None
    return int(got[0], 16) if got else None


async def _find(adapter, network: str, pair: tuple[str, str], coin: str | None, factory: dict | None, block: str) -> tuple[str | None, str]:
    """For a feed of the network's own coin in US dollars: the official pool with the most dollars in it. Others must be named by the person."""
    dollars = [r["identifier"].lower() for r in issuer_asset_records() if r["network"] == network and r["symbol"] in ("USDC", "USDT")]
    if not (coin and factory and dollars and RENAMED.get(pair[0].upper(), pair[0].upper()) == adapter.symbol.upper() and pair[1].upper() == "USD"):
        return None, "AMLPro finds a pool by itself only for a network's own coin in US dollars, and not on every network. Enter the address of a Uniswap V3 pool for this pair."
    options = [(d, fee) for d in dollars for fee in FEES]
    pools = await asyncio.gather(*(_get_pool(adapter, factory["address"], coin, d, fee, block) for d, fee in options), return_exceptions=True)
    here = [(p, d) for p, (d, _) in zip(pools, options) if isinstance(p, str)]
    held = await asyncio.gather(*(_held(adapter, d, p, block) for p, d in here))
    best = max(((v, p) for v, (p, _) in zip(held, here) if v), default=None)  # USDC and USDT have the same decimals as each other on a network
    missed = sum(isinstance(p, BaseException) for p in pools) + sum(v is None for v in held)
    if best is None:
        return None, "No Uniswap V3 pool for this pair could be read. Enter the address of one."
    return best[1], f"Chosen by AMLPro: the pool with the most dollars among {len(here)} official Uniswap V3 pools" + (f"; {missed} could not be read." if missed else ".")


async def _average(adapter, pool: str, start_ago: int, end_ago: int, block: str) -> Decimal | None:
    """The mean tick between two moments, or None when the pool's record does not reach that far."""
    data = function_selector("observe(uint32[])") + format(32, "064x") + format(2, "064x") + format(start_ago, "064x") + format(end_ago, "064x")
    got = _words(await _answer(adapter, pool, data, block), 5)  # offset of the first list, of the second list, then length and two values
    if not got or int(got[0], 16) != 64 or int(got[2], 16) != 2:
        return None
    return Decimal(_signed(got[4]) - _signed(got[3])) / (start_ago - end_ago)


async def _pool(adapter, network: str, address: str, factory: dict | None, block: str, age: int | None) -> dict:
    (t0, t1, fee, by, slot0, liquidity), failed = await _ask_all(
        adapter, address, [(n, None, block) for n in ("token0()", "token1()", "fee()", "factory()", "slot0()", "liquidity()")])
    if {"token0()", "token1()", "fee()", "slot0()"} & set(failed):
        raise SourceUnavailable("The pool could not be read just now, so there is no second price")
    tokens, state = [_word_address(t0), _word_address(t1)], _words(slot0, 7)
    if None in tokens or not fee or not state:
        raise ValueError("The second address does not answer like a Uniswap V3 pool")
    official = None
    if factory:
        try:
            official = _word_address(by) == factory["address"] and await _get_pool(adapter, factory["address"], *tokens, int(fee, 16), block) == address
        except ChainError:
            official = None
    meta = await asyncio.gather(*(adapter._token_meta(t) for t in tokens))
    held = await asyncio.gather(*(_held(adapter, t, address, block) for t in tokens))
    sides = [{"address": t, "symbol": plain(s, 20) or None, "decimals": d if d is not None and 0 <= d <= 36 else None,
              "held": scaled(h, d) if h is not None and d is not None and 0 <= d <= 36 else None} for t, (s, d), h in zip(tokens, meta, held)]
    now = at_update = window = None
    for size in WINDOWS:
        now = await _average(adapter, address, size, 0, block)
        if now is not None:
            window = size
            break
    if age == 0:
        at_update = now
    elif window and age:
        try:
            at_update = await _average(adapter, address, age + window, age, block)
        except ChainError:
            at_update = None
    return {"address": address, "official": official, "fee_percent": _show(Decimal(int(fee, 16)) / 10000), "tokens": sides, "window_seconds": window,
            "active_liquidity": str(int(liquidity, 16)) if liquidity else None, "observations_kept": int(state[3], 16),
            "ticks": (now, at_update), "root": int(state[0], 16)}


def _price(tick: Decimal | None, tokens: list[dict], flip: bool) -> Decimal | None:
    """Quote per base from a mean tick. ``flip``: the feed's base is the pool's second token."""
    if tick is None:
        return None
    raw = Decimal("1.0001") ** tick * Decimal(10) ** (tokens[0]["decimals"] - tokens[1]["decimals"])
    return 1 / raw if flip else raw


# ---------------------------------------------------------------- together
async def compare(network: str, feed: str, pool: str | None = None, adapter=None) -> dict:
    adapter, feed, latest = await governance._contract(network, feed, adapter)
    number = max(0, latest - BEHIND)
    header = await governance._header(adapter, number)
    if header is None:
        raise SourceUnavailable("The block could not be read, so the age of a price is unknown")
    block, started = hex(number), time.monotonic()
    about = await _feed(adapter, network, feed, block, header["time"])
    updated = about.pop("updated")
    pair = re.fullmatch(r"\s*([\w.+-]{1,20})\s*/\s*([\w.+-]{1,20})\s*", about["description"] or "")
    out = {"network": network, "block": number, "block_time": ts_iso(header["time"]), "feed": about, "pool": None, "state": "NOT_COMPARED", "reason": None,
           "unit": pair and f"{pair[2]} per {pair[1]}", "assumptions": [], "twap": None, "twap_at_update": None, "pool_price_now": None, "difference_percent": None,
           "difference_at_update_percent": None, "how_chosen": None, "notes": list(NOTES)}

    def done(reason=None):
        return {**out, "reason": reason, "source": adapter.source_name(), "retrieved_at": now_iso()}
    if not pair:
        return done("The feed does not say which pair it prices, so nothing can be compared with it.")
    factory, coin = _official(network, "Uniswap V3 Factory"), await _coin(adapter, network, block)
    if pool is None:
        pool, out["how_chosen"] = await _find(adapter, network, pair.groups(), coin, factory, block)
        if pool is None:
            return done(out["how_chosen"])
    else:
        out["how_chosen"] = "Chosen by the person who asked."
    left = SECONDS - (time.monotonic() - started)
    try:
        second = await asyncio.wait_for(_pool(adapter, network, pool.lower(), factory, block, about["age_seconds"]), max(1, left))
    except asyncio.TimeoutError as exc:
        raise SourceUnavailable("The pool took too long to read, so there is no second price") from exc
    (tick, tick_then), root = second.pop("ticks"), second.pop("root")
    out["pool"], tokens = second, second["tokens"]
    fits = [[_side(network, adapter.symbol, t, name, coin) for t in tokens] for name in pair.groups()]
    flip = None if (fits[0][0][0] and fits[1][1][0]) == (fits[0][1][0] and fits[1][0][0]) else not (fits[0][0][0] and fits[1][1][0])
    if flip is None:
        return done(f"The feed prices {plain(about['description'], 60)}, the pool holds {tokens[0]['symbol'] or 'an unnamed token'} and {tokens[1]['symbol'] or 'an unnamed token'}. "
                    "These are not the same pair, so no difference is given.")
    if None in (tokens[0]["decimals"], tokens[1]["decimals"]):
        return done("A token of the pool does not give its number of decimals, so the pool's price has no unit.")
    out["assumptions"] = [text for text in (fits[0][flip][1], fits[1][not flip][1]) if text]
    with localcontext() as ctx:
        ctx.prec = 40
        spot = (Decimal(root) / 2 ** 96) ** 2 * Decimal(10) ** (tokens[0]["decimals"] - tokens[1]["decimals"]) if root else None
        spot = 1 / spot if spot and flip else spot
        mean, then = _price(tick, tokens, flip), _price(tick_then, tokens, flip)
        price = Decimal(about["price"]) if about["price"] else None
        if price:
            out.update(difference_percent=_percent(price, mean), difference_at_update_percent=_percent(price, then))
        ctx.prec = 12
        out.update(twap=_show(mean), twap_at_update=_show(then), pool_price_now=_show(spot))
    known = {coin} | {r["identifier"].lower() for r in issuer_asset_records() if r["network"] == network}
    for t in tokens:
        if t["address"] not in known:
            out["notes"].insert(0, f"AMLPro knows the token {t['address']} only by the name that it gives itself ({t['symbol']}). A copy can use the same name.")
    if second["official"] is not True:
        out["notes"].insert(0, "The pool was not confirmed by Uniswap's official factory, so its price may be made up." if second["official"] is False else
                            "Whether Uniswap's official factory made this pool could not be read.")
    if second["window_seconds"] and second["window_seconds"] < WINDOWS[0]:
        out["notes"].insert(0, f"The pool keeps too little history for {WINDOWS[0] // 60} minutes; the average covers {second['window_seconds'] // 60} minutes and is easier to move.")
    if mean is not None and updated and then is None:
        out["notes"].insert(0, "The pool's average at the time of the feed's last update is unknown, so the difference also holds what the market did since then.")
    if price is None:
        return done("The feed gives no usable price.")
    if mean is None:
        return done("The pool keeps too little price history for an average, so there is no second price. Its present price alone can be moved within one block.")
    out["state"] = "COMPARED"
    return done()


@router.get("/{network}/oracle/{address}")
async def oracle_comparison(network: str = NET, address: str = ADDRESS, pool: str | None = Query(None, pattern=r"^0x[0-9a-fA-F]{40}$"), user=Depends(get_current_user)):
    return await governance._metered(user, lambda: compare(network, address, pool))
