"""Liquid-staking and restaking positions of one address on Ethereum (roadmap S5.10.02). Read only.

A short list of tokens is recognised by contract address, never by name. What one token stands for is asked from the token's own contracts at one
block. EigenLayer deposits are asked from its DelegationManager. A token that is not on the list is not looked for, and the answer says so.
"""
import asyncio

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.abi import function_selector, keccak256
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.intel import governance, smart_account
from app.intel.bridge_reserves import _address, hex_word
from app.intel.contract_control import _latest
from app.intel.contract_forensics import _word_address
from app.intel.governance import ADDRESS, NET, _answer, plain
from app.intel.invariants import token, value
from app.intel.oracle_check import BEHIND, _words

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
E18, MAX_STRATEGIES = 10 ** 18, 20
STAKING, RESTAKING = "liquid staking", "liquid restaking"
# symbol, protocol, kind, what one token stands for, how the rate is asked: steps through the token's own contracts, the last one gives the rate with 18 decimals
TOKENS = {
    "0xae7ab96520de3a18e5e111b5eaab095312d7fe84": ("stETH", "Lido", STAKING, "ETH", None),
    "0x7f39c581f595b53c5cb19bd0b3f8da6c935e2ca0": ("wstETH", "Lido", STAKING, "stETH", ("stEthPerToken()",)),
    "0xae78736cd615f374d3085123a210448e74fc6393": ("rETH", "Rocket Pool", STAKING, "ETH", ("getExchangeRate()",)),
    "0xbe9895146f7af43049ca1c1ae358b0541ea49704": ("cbETH", "Coinbase", STAKING, "staked ETH", ("exchangeRate()",)),
    "0xac3e018457b222d93114458476f3e3416abbe38f": ("sfrxETH", "Frax", STAKING, "frxETH", ("pricePerShare()",)),
    "0xa35b1b31ce002fbf2058d22f30f95d405200a15b": ("ETHx", "Stader", STAKING, "ETH", ("staderConfig()", "getStakePoolManager()", "getExchangeRate()")),
    "0xd5f7838f5c461feff7fe49ea5ebaf7728bb0adfa": ("mETH", "Mantle", STAKING, "ETH", ("stakingContract()", "mETHToETH(uint256)")),
    "0xf1c9acdc66974dfb6decb12aa385b9cd01190e38": ("osETH", "StakeWise", STAKING, "ETH", ()),
    "0x35fa164735182de50811e8e2e824cfb9b6118ac2": ("eETH", "ether.fi", RESTAKING, "ETH", None),
    "0xcd5fe23c85820f7b72d0926fc9b05b43e359b7ee": ("weETH", "ether.fi", RESTAKING, "eETH", ("getRate()",)),
    "0xa1290d69c65a6fe4df752f95823fae25cb99e5a7": ("rsETH", "Kelp DAO", RESTAKING, "ETH", ("lrtConfig()", "getContract(bytes32)", "rsETHPrice()")),
    "0xbf5495efe5db9ce00f80364c8b423567e58d2110": ("ezETH", "Renzo", RESTAKING, "ETH", ())}
ARGUMENT = {"mETHToETH(uint256)": E18, "getContract(bytes32)": "0x" + keccak256(b"LRT_ORACLE").hex()}
DELEGATION = "0x39053d51b77dc0d36036fc1fcc8cb819df8ef37a"  # EigenLayer DelegationManager; it names its StrategyManager and EigenPodManager itself
NOTES = (
    "The rate is what the protocol's own contract says one token stands for. It is not a market price, and not a promise that this amount can be taken out now.",
    "Only the tokens on AMLPro's list, on Ethereum, are looked for. Other staking tokens, other networks, positions inside lending markets or pools, validators run directly and waiting withdrawals are not shown.",
    "Restaked assets can be cut (slashed) by more than one protocol. Whether that happened is only seen here as far as the rate or the shares show it.",
    "The address holds the token. Who the holder is, or holds it for, is not known.")


async def _rate(adapter, address: str, steps, block: str) -> int | None:
    at = address
    for step in steps:
        args = (ARGUMENT[step],) if step in ARGUMENT else ()
        got = await value(adapter, at, step, *args, block=block)
        if got is None or step == steps[-1]:
            return got or None
        at = _word_address(hex_word(got))
        if not at or not int(at, 16):
            return None
    return None


async def _held(adapter, holder: str, address: str, block: str) -> dict | None:
    """One recognised token, or None when the holder has none of it."""
    symbol, protocol, kind, unit, steps = TOKENS[address]
    raw = await value(adapter, address, "balanceOf(address)", holder, block=block)
    if raw is None:
        raise SourceUnavailable("the token gave no balance")
    if not raw:
        return None
    out = {"address": address, "symbol": symbol, "protocol": protocol, "kind": kind, "amount": scaled(raw, 18), "represents": None, "unit": unit, "rate": None, "rate_source": None, "note": None}
    if steps is None:
        return {**out, "rate": "1", "represents": scaled(raw, 18), "rate_source": "the balance itself is counted in " + unit + " and changes with rewards and losses"}
    try:
        rate = await _rate(adapter, address, steps, block)
    except ChainError:
        return {**out, "note": "The exchange rate could not be read just now, so what this stands for is unknown."}
    if rate is None:
        return {**out, "note": "The token's own contract does not give an exchange rate, so what this stands for is unknown."}
    return {**out, "rate": scaled(rate, 18), "represents": scaled(raw * rate // E18, 18), "rate_source": " → ".join(steps)}


async def _eigen(adapter, holder: str, block: str) -> dict:
    """Shares deposited in EigenLayer and the operator they are delegated to."""
    manager, pods, operator = await asyncio.gather(*(_address(adapter, DELEGATION, n, a, block) for n, a in (
        ("strategyManager()", None), ("eigenPodManager()", None), ("delegatedTo(address)", holder))))
    if not manager:
        raise SourceUnavailable("EigenLayer's contract did not name its StrategyManager")
    raw = await _answer(adapter, manager, function_selector("getDeposits(address)") + holder[2:].rjust(64, "0"), block)
    words = _words(raw, (len(raw) - 2) // 64) if raw else None
    if not words or int(words[0], 16) != 64:
        raise SourceUnavailable("EigenLayer's list of deposits could not be read")
    count = int(words[2], 16)
    strategies, shares = [_word_address(w) for w in words[3:3 + count]], [int(w, 16) for w in words[4 + count:4 + 2 * count]]
    if len(shares) != count or None in strategies:
        raise SourceUnavailable("EigenLayer's list of deposits could not be read")

    async def one(strategy, amount):
        row = {"strategy": strategy, "shares": str(amount), "token": None, "amount": None}
        try:
            under, worth = await _address(adapter, strategy, "underlyingToken()", None, block), await value(adapter, strategy, "sharesToUnderlyingView(uint256)", amount, block=block)
            unit = await token(adapter, under) if under else None
            return {**row, "token": unit, "amount": scaled(worth, unit["decimals"]) if unit and worth is not None and unit["decimals"] is not None else None}
        except ChainError:
            return row
    pod = await value(adapter, pods, "podOwnerDepositShares(address)", holder, block=block) if pods else None
    return {"operator": operator, "deposits": await asyncio.gather(*(one(s, n) for s, n in list(zip(strategies, shares))[:MAX_STRATEGIES])), "omitted": max(0, count - MAX_STRATEGIES),
            "native_eth": None if pod is None or pod >> 255 else scaled(pod, 18), "note": "Deposited shares. After a slashing the amount that can be taken out can be lower."}


async def exposure(network: str, address: str, adapter=None) -> dict:
    if network != "ethereum":
        raise ValueError("The recognised staking tokens are on Ethereum. Choose Ethereum")
    if not smart_account.ADDRESS_RE.fullmatch(address or ""):
        raise ValueError("Enter an EVM address")
    adapter, address = adapter or smart_account._adapter(network), address.lower()
    number = max(0, await _latest(adapter) - BEHIND)
    block, gate = hex(number), asyncio.Semaphore(6)

    async def ask(contract):
        async with gate:
            return await _held(adapter, address, contract, block)
    found = await asyncio.gather(*(ask(t) for t in TOKENS), _eigen(adapter, address, block), return_exceptions=True)
    for f in found:
        if isinstance(f, BaseException) and not isinstance(f, ChainError):
            raise f
    *held, eigen = found
    unread = [TOKENS[t][0] for t, h in zip(TOKENS, held) if isinstance(h, ChainError)]
    if len(unread) == len(TOKENS):
        raise SourceUnavailable("No staking token could be read, so the holdings are unknown")
    header = await governance._header(adapter, number)
    notes = [f"Not read just now, so unknown: {', '.join(unread)}."] if unread else []
    if isinstance(eigen, ChainError):
        notes.append(f"EigenLayer deposits are unknown: {plain(str(eigen), 150)}.")
    return {"network": network, "address": address, "block": number, "block_time": ts_iso(header["time"]) if header else None, "block_hash": header.get("hash") if header else None, "holdings": [h for h in held if isinstance(h, dict)],
            "looked_for": [{"symbol": v[0], "protocol": v[1], "address": k} for k, v in TOKENS.items()], "not_read": unread, "eigenlayer": None if isinstance(eigen, ChainError) else eigen,
            "notes": notes + list(NOTES), "source": adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/{network}/staking/{address}")
async def staking_exposure(network: str = NET, address: str = ADDRESS, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: exposure(network, address))
