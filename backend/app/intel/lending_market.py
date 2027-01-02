"""One asset in the lending markets of a network: rate now, use, and how much the largest suppliers and borrowers hold (roadmap S5.10). Read only.

Rates are the contract's own answer at one block: what it pays and charges now, without extra rewards. They change with every deposit and loan, so there is no forecast and no
advice. The largest accounts come from the explorer's holder list; every balance is then asked from the contract at the same block. Without that list only accounts that were
active in the newest blocks are known, and the shares are "at least": a larger account that stayed quiet would be missing.
"""
import asyncio

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.db import connect
from app.intel import governance, smart_account
from app.intel.bridge_reserves import _address
from app.intel.burn_addresses import is_burn
from app.intel.contract_control import TRANSFER, _latest, _log_base, _windows, topic
from app.intel.contract_forensics import _word_address
from app.intel.governance import ADDRESS, NET, _ask, plain
from app.intel.invariants import token, value
from app.intel.labels import labels_for
from app.intel.lending import _markets
from app.intel.liquidity import _Reader
from app.intel.oracle_check import BEHIND, _words
from app.intel.token_holders import SERVICES, _explorer, _percent, parse_holders

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
RAY, YEAR, ACTIVE, WINDOWS, TOPS, SHOWN, PARALLEL = 10 ** 27, 31_536_000, 40, 3, (1, 5, 10), 10, 6
WITHDRAW = topic("Withdraw(address,address,uint256)")
LIST, RECENT, UNREAD = "the explorer's holder list", "accounts that were active in the newest blocks", "not readable"
NOTES = (
    "The rates are what the contract pays and charges at this block, per year without compounding and without extra rewards. They change all the time. This is a fact, not a forecast and not advice.",
    "One address is not one person. A vault or another protocol can hold for many people, and one person can use many addresses.",
    "A large share means that one account's move can change the rate and what is left to withdraw. It does not say that the account will move.",
    "Only Aave V3's main pool and the Compound V3 markets on AMLPro's official list are read.")


async def _active(node, contract: str, topics: list, latest: int) -> tuple[list[str], int | None]:
    """Accounts named in the newest events, those with the largest amounts first, and the first block that was read."""
    size, start = {}, None
    for first, last in _windows(0, latest, WINDOWS):
        try:
            logs = await node.rpc("eth_getLogs", [{"address": contract, "topics": [topics], "fromBlock": hex(first), "toBlock": hex(last)}])
        except ChainError:
            break
        for log in logs if isinstance(logs, list) else []:
            base = _log_base(log, {contract}, first, last)
            words = _words("0x" + base["data"], 1) if base else None
            for t in base["topics"][1:3] if words else []:
                who = _word_address(t)
                if who and int(who, 16):
                    size[who] = max(size.get(who, 0), int(words[0], 16))
        start = first
        if len(size) >= 4 * ACTIVE:
            break
    return sorted(size, key=lambda a: -size[a])[:ACTIVE], start


async def _side(adapter, node, network: str, contract: str, question: str, total: int | None, unit: dict, block: str, latest: int, listed: str | None, topics: list, tenant_id: str) -> dict:
    """The largest accounts on one side of the market. ``listed``: the token whose holders the explorer can list."""
    out = {"total": None if total is None or unit["decimals"] is None else scaled(total, unit["decimals"]), "basis": UNREAD, "at_least": True, "from_block": None, "accounts": [], "read": 0, "unread": 0, **{f"top{n}_percent": None for n in TOPS}}
    known, complete = [], False
    if listed:
        _, page, _, _ = await _explorer(adapter, listed)
        if page:
            rows, bad = parse_holders(page["items"])
            known, complete = [r["address"] for r in rows][:50], bool(rows) and not bad
    recent, out["from_block"] = ([], None) if complete else await _active(node, contract, topics, latest)
    candidates = [a for a in dict.fromkeys(known + recent) if not is_burn(network, a) and a != contract]
    if not candidates or not total:
        return out
    gate = asyncio.Semaphore(PARALLEL)

    async def ask(a):
        async with gate:
            try:
                return await value(adapter, contract, question, a, block=block)
            except ChainError:
                return None
    held = dict(zip(candidates, await asyncio.gather(*(ask(a) for a in candidates))))
    rows = sorted(((a, v) for a, v in held.items() if v), key=lambda r: -r[1])
    out.update(basis=LIST if complete else RECENT, at_least=not complete, read=len(candidates), unread=sum(v is None for v in held.values()))
    if out["unread"]:
        out["at_least"] = True
    if sum(v for _, v in rows) > total * 1.001:  # shares above one hundred per cent would be nonsense
        return {**out, "basis": f"{UNREAD}: the balances add up to more than the total"}
    with connect() as db:
        labels = labels_for(db, network, [a for a, _ in rows[:SHOWN]], tenant_id)
    for n in TOPS:
        if len(rows) >= n or (rows and complete):
            out[f"top{n}_percent"] = _percent(sum(v for _, v in rows[:n]), total)
    out["accounts"] = [{"address": a, "amount": None if unit["decimals"] is None else scaled(v, unit["decimals"]), "percent": _percent(v, total), "labels": [x["label"] for x in labels.get(a, [])][:3], "service": any(x.get("category") in SERVICES for x in labels.get(a, []))} for a, v in rows[:SHOWN]]
    return out


async def _aave(adapter, node, network, pool, asset, unit, block, latest, tenant_id) -> dict | None:
    data = _words(await _ask(adapter, pool["address"], "getReserveData(address)", int(asset, 16), block), 11)
    supply_token, debt_token = (_word_address(data[8]), _word_address(data[10])) if data else (None, None)
    if not supply_token or not int(supply_token, 16):
        return None  # not an asset of this pool
    supplied, owed = await asyncio.gather(value(adapter, supply_token, "totalSupply()", block=block), value(adapter, debt_token, "totalSupply()", block=block))
    flags, rate = int(data[0], 16), lambda i: scaled(int(data[i], 16) * 100, 27)
    sides = await asyncio.gather(*(_side(adapter, node, network, t, "balanceOf(address)", total, unit, block, latest, t, [TRANSFER], tenant_id) for t, total in ((supply_token, supplied), (debt_token, owed))))
    return {"market": pool["label"], "address": pool["address"], "supply_rate_percent": rate(2), "borrow_rate_percent": rate(4), "used_percent": _percent(owed, supplied) if supplied and owed is not None else None,
            "state": [s for s, on in (("not active", not flags >> 56 & 1), ("frozen: no new deposits or loans", flags >> 57 & 1), ("paused", flags >> 60 & 1), ("borrowing is off", not flags >> 58 & 1)) if on], "suppliers": sides[0], "borrowers": sides[1]}


async def _comet(adapter, node, network, market, asset, unit, block, latest, tenant_id) -> dict | None:
    if await _address(adapter, market["address"], "baseToken()", None, block) != asset:
        return None
    a = market["address"]
    used, supplied, owed = await asyncio.gather(value(adapter, a, "getUtilization()", block=block), value(adapter, a, "totalSupply()", block=block), value(adapter, a, "totalBorrow()", block=block))
    if used is None:
        raise SourceUnavailable("the market gave no use")
    pays, charges, stopped = await asyncio.gather(value(adapter, a, "getSupplyRate(uint256)", used, block=block), value(adapter, a, "getBorrowRate(uint256)", used, block=block), value(adapter, a, "isWithdrawPaused()", block=block))
    rate = lambda v: None if v is None else scaled(v * YEAR * 100, 18)
    sides = await asyncio.gather(_side(adapter, node, network, a, "balanceOf(address)", supplied, unit, block, latest, a, [TRANSFER], tenant_id),
                                 _side(adapter, node, network, a, "borrowBalanceOf(address)", owed, unit, block, latest, None, [WITHDRAW], tenant_id))
    return {"market": market["label"], "address": a, "supply_rate_percent": rate(pays), "borrow_rate_percent": rate(charges), "used_percent": scaled(used * 100, 18), "state": ["withdrawals are paused"] if stopped else [], "suppliers": sides[0], "borrowers": sides[1]}


async def read(network: str, asset: str, tenant_id: str = "default", adapter=None) -> dict:
    if not smart_account.ADDRESS_RE.fullmatch(asset or ""):
        raise ValueError("Enter the address of the token")
    adapter, asset = adapter or smart_account._adapter(network), asset.lower()
    markets = [m for m in _markets() if m["network"] == network]
    if not markets:
        raise ValueError("No Aave V3 or Compound V3 market of this network is on AMLPro's official list")
    latest = await _latest(adapter)
    number, node = max(0, latest - BEHIND), _Reader(adapter)
    header, unit = await asyncio.gather(governance._header(adapter, number), token(adapter, asset))
    got = await asyncio.gather(*((_aave if m["label"].startswith("Aave") else _comet)(adapter, node, network, m, asset, unit, hex(number), number, tenant_id) for m in markets), return_exceptions=True)
    for g in got:
        if isinstance(g, BaseException) and not isinstance(g, ChainError):
            raise g
    unread = [{"market": m["label"], "reason": plain(str(g), 150)} for m, g in zip(markets, got) if isinstance(g, ChainError)]
    if len(unread) == len(markets):
        raise SourceUnavailable("No lending market could be read")
    return {"network": network, "asset": asset, "symbol": unit["symbol"], "block": number, "block_time": ts_iso(header["time"]) if header else None, "block_hash": header.get("hash") if header else None, "markets": [g for g in got if isinstance(g, dict)], "markets_read": len(markets) - len(unread), "not_read": unread,
            "notes": list(NOTES), "source": adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/{network}/lending-market/{address}")
async def lending_market(network: str = NET, address: str = ADDRESS, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: read(network, address, user.get("tenant_id", "default")))
