"""Lending positions of one wallet in Aave V3 and Compound V3, and liquidations of it (roadmap S5.10). Read only.

Only the markets whose address stands in the bundled official list are asked. Amounts, limits and the health factor are the market's own answers at one block.
Liquidations are read from events of recent blocks; older ones are unknown.
"""
import asyncio
import json
import time
from functools import lru_cache

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.intel import governance, smart_account
from app.intel.bridge_reserves import _address
from app.intel.contract_control import _latest, _log_base, _windows, topic
from app.intel.contract_forensics import _word_address
from app.intel.governance import ADDRESS, NET, _ask, plain
from app.intel.invariants import token, value
from app.intel.labels import PACK_DIR
from app.intel.liquidity import _Reader
from app.intel.oracle_check import BEHIND, _held, _words

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
MAX_ASSETS, WINDOWS, LOG_SECONDS, NO_DEBT = 25, 5, 30, 1 << 255
AAVE_LIQUIDATION = topic("LiquidationCall(address,address,address,uint256,uint256,address,bool)")
COMET_DEBT = topic("AbsorbDebt(address,address,uint256,uint256)")
NOTES = (
    "Health above 1 means that the collateral covers the debt by the market's own rules and prices now. It can change with the next price. Below 1 anyone may liquidate the position.",
    "Collateral and debt in US dollars use the market's own price feeds, not AMLPro's.",
    "Only Aave V3's main pool and the Compound V3 markets on AMLPro's official list are read. Other markets, and positions held through another contract, are not shown.",
    "A loan or a liquidation is ordinary use of a lending market. It does not show who owns the wallet.")


@lru_cache(maxsize=1)
def _markets() -> list[dict]:
    pack = json.loads((PACK_DIR / "official_defi.json").read_text(encoding="utf-8"))
    return [{"network": e["network"], "address": e["address"].lower(), "label": e["label"], "source": e["source"]} for e in pack["entries"]
            if e["label"] == "Aave V3 Pool" or e["label"].startswith("Compound V3 ")]


async def _aave(adapter, pool: dict, wallet: str, block: str) -> dict | None:
    """None when the wallet has nothing there."""
    account = _words(await _ask(adapter, pool["address"], "getUserAccountData(address)", int(wallet, 16), block), 6)
    if not account:
        raise SourceUnavailable("the pool gave no account data")
    collateral, debt, free, threshold, ltv, health = (int(w, 16) for w in account)
    config = await value(adapter, pool["address"], "getUserConfiguration(address)", wallet, block=block)
    if not collateral and not debt and not config:
        return None
    provider = await _address(adapter, pool["address"], "ADDRESSES_PROVIDER()", None, block)
    oracle = await _address(adapter, provider, "getPriceOracle()", None, block) if provider else None
    unit = await value(adapter, oracle, "BASE_CURRENCY_UNIT()", block=block) if oracle else None
    usd = lambda v: scaled(v, len(str(unit)) - 1) if unit and str(unit).strip("0") == "1" else None
    raw = await _ask(adapter, pool["address"], "getReservesList()", None, block)
    head = _words(raw, 2)
    reserves = [_word_address(w) for w in (_words(raw, 2 + int(head[1], 16)) or [])[2:]] if head else []
    used = [(a, bool(config >> 2 * i & 1), bool(config >> 2 * i + 1 & 1)) for i, a in enumerate(reserves) if a and config and config >> 2 * i & 3]

    async def asset(a, borrowed, as_collateral):
        row = {"address": a, "symbol": None, "supplied": None, "borrowed": None, "used_as_collateral": as_collateral, "is_borrowed": borrowed}
        try:
            data, about = _words(await _ask(adapter, pool["address"], "getReserveData(address)", int(a, 16), block), 11), await token(adapter, a)
            row["symbol"] = about["symbol"]
            if data and about["decimals"] is not None:
                have, owe = [_word_address(data[i]) for i in (8, 10)]
                held, due = await asyncio.gather(_held(adapter, have, wallet, block), _held(adapter, owe, wallet, block))
                row.update(supplied=None if held is None else scaled(held, about["decimals"]), borrowed=None if due is None else scaled(due, about["decimals"]))
        except (ChainError, TypeError):
            pass
        return row
    return {"market": pool["label"], "address": pool["address"], "collateral_usd": usd(collateral), "debt_usd": usd(debt), "can_still_borrow_usd": usd(free),
            "liquidation_threshold_percent": scaled(threshold, 2), "loan_to_value_percent": scaled(ltv, 2), "health": None if not debt or health >= NO_DEBT else scaled(health, 18),
            "state": "no debt" if not debt else "can be liquidated" if health < 10 ** 18 else "covered", "assets": await asyncio.gather(*(asset(*u) for u in used[:MAX_ASSETS])), "assets_omitted": max(0, len(used) - MAX_ASSETS)}


async def _comet(adapter, market: dict, wallet: str, block: str) -> dict | None:
    supplied, owed, count, base = await asyncio.gather(value(adapter, market["address"], "balanceOf(address)", wallet, block=block), value(adapter, market["address"], "borrowBalanceOf(address)", wallet, block=block),
                                                       value(adapter, market["address"], "numAssets()", block=block), _address(adapter, market["address"], "baseToken()", None, block))
    if None in (supplied, owed, count, base):
        raise SourceUnavailable("the market gave no balances")

    async def collateral(i):
        info = _words(await _ask(adapter, market["address"], "getAssetInfo(uint8)", i, block), 2)
        a = _word_address(info[1]) if info else None
        held = await value(adapter, market["address"], "userCollateral(address,address)", wallet, a, block=block) if a else None
        if not held:
            if held is None:
                raise SourceUnavailable("a collateral could not be read")
            return None
        about = await token(adapter, a)
        return {"address": a, "symbol": about["symbol"], "supplied": None if about["decimals"] is None else scaled(held, about["decimals"]), "borrowed": None, "used_as_collateral": True, "is_borrowed": False}
    rows = [r for r in await asyncio.gather(*(collateral(i) for i in range(min(count, MAX_ASSETS)))) if r]
    if not supplied and not owed and not rows:
        return None
    about = await token(adapter, base)
    amount = lambda v: None if about["decimals"] is None else scaled(v, about["decimals"])
    can = await value(adapter, market["address"], "isLiquidatable(address)", wallet, block=block) if owed else 0
    if supplied or owed:
        rows.insert(0, {"address": base, "symbol": about["symbol"], "supplied": amount(supplied), "borrowed": amount(owed), "used_as_collateral": False, "is_borrowed": bool(owed)})
    return {"market": market["label"], "address": market["address"], "collateral_usd": None, "debt_usd": None, "can_still_borrow_usd": None, "liquidation_threshold_percent": None, "loan_to_value_percent": None, "health": None,
            "state": "no debt" if not owed else "unknown" if can is None else "can be liquidated" if can else "covered", "assets": rows, "assets_omitted": max(0, count - MAX_ASSETS)}


async def _liquidations(adapter, node, markets: list[dict], wallet: str, latest: int) -> dict:
    """Events that name the wallet as the one that was liquidated, newest blocks first."""
    who, rows, start, deadline, error = "0x" + wallet[2:].rjust(64, "0"), [], None, time.monotonic() + LOG_SECONDS, None
    aave, comets = [m["address"] for m in markets if m["label"].startswith("Aave")], [m["address"] for m in markets if not m["label"].startswith("Aave")]
    names = {m["address"]: m["label"] for m in markets}
    for first, last in _windows(0, latest, WINDOWS):
        if time.monotonic() > deadline:
            error = "the time limit was reached"
            break
        try:
            for addresses, topics in ((aave, [AAVE_LIQUIDATION, None, None, who]), (comets, [COMET_DEBT, None, who])):
                query = [{"address": addresses, "topics": topics, "fromBlock": hex(first), "toBlock": hex(last)}]
                try:
                    logs = await node.rpc("eth_getLogs", query) if addresses else []
                except ChainError:  # a public node now and then does not answer once
                    logs = await node.rpc("eth_getLogs", query)
                for log in logs:
                    base = _log_base(log, set(addresses), first, last)
                    words = _words("0x" + base["data"], 2) if base else None
                    if not words:
                        error = "an event could not be read"
                        continue
                    row = {"market": names[base["contract"]], "block": base["block"], "tx_hash": base["tx_hash"], "debt_asset": None, "debt_repaid": None, "collateral_asset": None, "collateral_taken": None, "by": None}
                    if topics[0] == AAVE_LIQUIDATION:
                        taken, due = await token(adapter, _word_address(base["topics"][1])), await token(adapter, _word_address(base["topics"][2]))
                        put = lambda w, u: None if u["decimals"] is None else scaled(int(w, 16), u["decimals"])
                        row.update(debt_asset=due["symbol"], debt_repaid=put(words[0], due), collateral_asset=taken["symbol"], collateral_taken=put(words[1], taken), by=_word_address((_words("0x" + base["data"], 3) or [None] * 3)[2]))
                    else:
                        row["by"] = _word_address(base["topics"][1])
                    rows.append(row)
        except (ChainError, ValueError, TypeError, AttributeError) as exc:
            error = plain(str(exc), 150)
            break
        start = first
    rows.sort(key=lambda r: r["block"], reverse=True)
    return {"events": rows[:50], "omitted": max(0, len(rows) - 50), "from_block": start, "to_block": latest, "problem": error}


async def positions(network: str, address: str, adapter=None) -> dict:
    if not smart_account.ADDRESS_RE.fullmatch(address or ""):
        raise ValueError("Enter an EVM address")
    adapter, wallet = adapter or smart_account._adapter(network), address.lower()
    markets = [m for m in _markets() if m["network"] == network]
    if not markets:
        raise ValueError("No Aave V3 or Compound V3 market of this network is on AMLPro's official list")
    latest = await _latest(adapter)
    number, node = max(0, latest - BEHIND), _Reader(adapter)
    got = await asyncio.gather(*((_aave if m["label"].startswith("Aave") else _comet)(adapter, m, wallet, hex(number)) for m in markets), _liquidations(adapter, node, markets, wallet, latest), governance._header(adapter, number),
                               return_exceptions=True)
    for g in got:
        if isinstance(g, BaseException) and not isinstance(g, ChainError):
            raise g
    *found, past, header = got
    unread = [{"market": m["label"], "reason": plain(str(g), 150)} for m, g in zip(markets, found) if isinstance(g, ChainError)]
    if len(unread) == len(markets):
        raise SourceUnavailable("No lending market could be read, so the positions are unknown")
    return {"network": network, "address": wallet, "block": number, "block_time": ts_iso(header["time"]) if isinstance(header, dict) else None, "positions": [g for g in found if isinstance(g, dict)],
            "markets_read": len(markets) - len(unread), "markets": [m["label"] for m in markets], "not_read": unread, "liquidations": past, "notes": list(NOTES), "source": adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/{network}/lending/{address}")
async def lending_positions(network: str = NET, address: str = ADDRESS, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: positions(network, address))
