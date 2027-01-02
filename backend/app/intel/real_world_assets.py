"""Tokens that stand for real-world assets, and what their issuer can do with them (roadmap S5.10.01). Read only.

A short list on Ethereum, recognised by address. Controls are read from the deployed code: which known functions it has, and their answers now. A function in the
code shows a power, not that it was used. For contracts that keep their functions elsewhere the controls stay unknown.
"""
import asyncio

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.chains.abi import function_selector
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.intel import governance, mev_proxy, smart_account
from app.intel.bridge_reserves import _address
from app.intel.contract_control import _latest
from app.intel.contract_forensics import KNOWN_SELECTORS, scan_bytecode
from app.intel.governance import NET
from app.intel.invariants import value
from app.intel.oracle_check import BEHIND

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
# address -> symbol, issuer as its own name says, what it stands for, question about one holder: (function, what a yes means)
ASSETS = {
    "0x7712c34205737192402172409a8f7ccef8aa2aec": ("BUIDL", "BlackRock, through Securitize", "a US dollar money market fund", None),
    "0x96f6ef951840721adbf46ac996b59e0235cb985c": ("USDY", "Ondo", "a note backed by US Treasuries and bank deposits", ("isBlocked(address)", "blocked")),
    "0x1b19c19393e2d034d8ff31ff34c81252fcbbee92": ("OUSG", "Ondo", "a fund of short US government bonds", None),
    "0x43415eb6ff9db7e26a15b704e7a3edce97d31c4e": ("USTB", "Superstate", "a fund of short US government securities", ("isAllowed(address)", "allowed")),
    "0x136471a34f6ef19fe571effc1ca711fdb8e49f2b": ("USYC", "Hashnote (Circle)", "a money market fund", None),
    "0xdd50c053c096cb04a3e3362e2b622529ec5f2e8a": ("TBILL", "OpenEden", "a vault of US Treasury bills", None),
    "0x45804880de22913dafe09f4980848ece6ecbaf78": ("PAXG", "Paxos", "one troy ounce of gold", ("isFrozen(address)", "frozen")),
    "0x68749665ff8d2d112fa859aa293f07a622782f38": ("XAUt", "Tether", "one troy ounce of gold", ("isBlocked(address)", "blocked"))}
POWERS = {"pause": "Stop all transfers", "blacklist": "Freeze or block single holders", "mint": "Create new tokens", "upgrade": "Replace the code", "roles": "Hand control to another address"}
MORE = {function_selector(s): (kind, s) for kind, names in {
    "blacklist": ("addToBlockedList(address)", "removeFromBlockedList(address)", "blocklist()", "setBlocklist(address)"),
    "allow": ("allowlist()", "allowList()", "isAllowed(address)", "kycRequirementGroup()", "sanctionsList()"),
    "seize": ("destroyBlockedFunds(address)", "wipeFrozenAddress(address)", "adminBurn(address,uint256)")}.items() for s in names}
NOTES = (
    "What a token stands for is the issuer's promise. AMLPro does not check whether the assets behind it exist.",
    "A power is listed when the deployed code has a function that AMLPro knows. It does not show that it was used. A power that is not listed can still exist under another name.",
    "Many of these tokens may only be held by approved people. Holding one does not show who the holder is.",
    "The list is short and only covers Ethereum. A token that is not on it is not thereby something else.")


async def controls(adapter, network: str, address: str) -> dict:
    """{power: known functions in the code}. ``state`` is unknown when the code does not hold the contract's functions."""
    proxy = await mev_proxy.detect_proxy(network, address, adapter)
    if proxy["is_proxy"] and not proxy["implementation"]:
        return {"state": "unknown", "reason": "the code behind the proxy could not be read", "powers": {}, "upgradable": None}
    code = await adapter.rpc("eth_getCode", [proxy["implementation"] or address, "latest"], cache=False)
    pushed, powers = scan_bytecode(code)[0], {}
    if len(pushed) < 10:
        return {"state": "unknown", "reason": "this contract keeps its functions in other contracts that this check cannot follow", "powers": {}, "upgradable": None}
    for s in sorted(pushed):
        for table in (KNOWN_SELECTORS, MORE):
            if s in table:
                powers.setdefault(table[s][0], []).append(table[s][1])
    return {"state": "read", "reason": None, "powers": {k: sorted(set(v)) for k, v in powers.items()}, "upgradable": bool(proxy["is_proxy"])}


async def _asset(adapter, network: str, address: str, wallet: str | None, block: str) -> dict:
    symbol, issuer, stands_for, question = ASSETS[address]
    out = {"address": address, "symbol": symbol, "issuer": issuer, "stands_for": stands_for, "supply": None, "paused": None, "owner": None, "controls": None, "held": None, "holder_status": None, "not_read": []}

    async def ask(name, work):
        try:
            return await work
        except ChainError:
            out["not_read"].append(name)
            return None
    (seen, decimals), supply, paused, owner, power = await asyncio.gather(adapter._token_meta(address), ask("supply", value(adapter, address, "totalSupply()", block=block)), ask("paused", value(adapter, address, "paused()", block=block)),
                                                                          ask("owner", _address(adapter, address, "owner()", None, block)), ask("controls", controls(adapter, network, address)))
    if seen is not None and seen != symbol:
        out["not_read"].append(f"the contract calls itself {str(seen)[:20]} now, not {symbol}")
    known = decimals is not None and 0 <= decimals <= 36
    out.update(supply=scaled(supply, decimals) if supply is not None and known else None, paused=None if paused is None else bool(paused), owner=owner, controls=power)
    if wallet:
        held = await ask("holding", value(adapter, address, "balanceOf(address)", wallet, block=block))
        out["held"] = scaled(held, decimals) if held is not None and known else None
        if question:
            answer = await ask("holder status", value(adapter, address, question[0], wallet, block=block))
            out["holder_status"] = None if answer is None else {"question": question[1], "answer": bool(answer), "read_from": question[0]}
    return out


async def read(network: str, wallet: str | None = None, adapter=None) -> dict:
    if network != "ethereum":
        raise ValueError("The recognised tokens are on Ethereum. Choose Ethereum")
    if wallet and not smart_account.ADDRESS_RE.fullmatch(wallet):
        raise ValueError("Enter an EVM address")
    adapter, wallet, gate = adapter or smart_account._adapter(network), wallet and wallet.lower(), asyncio.Semaphore(4)
    number = max(0, await _latest(adapter) - BEHIND)

    async def one(a):
        async with gate:
            return await _asset(adapter, network, a, wallet, hex(number))
    rows = await asyncio.gather(*(one(a) for a in ASSETS))
    if all(r["supply"] is None and r["controls"] is None for r in rows):
        raise SourceUnavailable("No token could be read, so everything is unknown")
    header = await governance._header(adapter, number)
    return {"network": network, "wallet": wallet, "block": number, "block_time": ts_iso(header["time"]) if header else None, "block_hash": header.get("hash") if header else None, "assets": rows, "powers": {**POWERS, "allow": "Only approved holders", "seize": "Destroy tokens"},
            "notes": list(NOTES), "source": adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/{network}/real-world-assets")
async def real_world_assets(network: str = NET, wallet: str | None = Query(None, pattern=r"^0x[0-9a-fA-F]{40}$"), user=Depends(get_current_user)):
    return await governance._metered(user, lambda: read(network, wallet))
