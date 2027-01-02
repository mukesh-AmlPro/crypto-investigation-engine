"""A few stated rules that a contract must keep, checked at one block (roadmap S5.11.04). Read only.

A rule is only used when the contract answers like that form. Each result carries the rule's text, the values and the block. "Holds" is about
this rule at this block and nothing else. A value that could not be read gives "could not be read", never "holds".
"""
from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.abi import function_selector
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.intel import governance
from app.intel.contract_forensics import _word_address
from app.intel.defi import _official_pool_manager as _official
from app.intel.governance import ADDRESS, NET, _answer, _ask, plain
from app.intel.oracle_check import BEHIND, _held, _signed, _words

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
HOLDS, BROKEN, UNREAD = "holds", "does not hold", "could not be read"
FORMS = ("ERC-4626 vault", "Uniswap V2 pair", "wrapped coin", "Compound V3 market", "wstETH")
NOTES = (
    "A rule that holds says nothing about other risks. A rule that does not hold is a fact to look into; it does not show the cause.",
    "Only these forms have rules here: " + ", ".join(FORMS) + ". For any other contract the answer is \"no rule fits\", not \"in order\".")


async def value(adapter, to: str, signature: str, *args, block: str = "latest") -> int | None:
    """One whole number, None when the contract has no such answer. ChainError when the node could not be asked."""
    data = function_selector(signature) + "".join(a[2:].rjust(64, "0") if isinstance(a, str) else format(a, "064x") for a in args)
    got = _words(await _answer(adapter, to, data, block), 1)
    return int(got[0], 16) if got else None


async def token(adapter, address: str) -> dict:
    symbol, decimals = await adapter._token_meta(address)
    return {"address": address, "symbol": plain(symbol, 20) or None, "decimals": decimals if decimals is not None and 0 <= decimals <= 36 else None}


def _line(name: str, raw: int | None, unit: dict) -> dict:
    """An amount in the token's unit. Without known decimals the raw number is shown and called raw."""
    known = unit["decimals"] is not None
    return {"name": name, "amount": None if raw is None else scaled(raw, unit["decimals"]) if known else str(raw), "unit": (unit["symbol"] or "unnamed token") + ("" if known else " (raw units)")}


def _result(form: str, rule: str, values: list[dict], ok: bool | None, note: str | None = None) -> dict:
    return {"form": form, "rule": rule, "values": values, "result": UNREAD if ok is None or any(v["amount"] is None for v in values) else HOLDS if ok else BROKEN, "note": note}


# ---------------------------------------------------------------- the forms: each returns its rules, or None when the contract is not of that form
async def _vault(adapter, network, address, block):
    asset = _word_address(await _ask(adapter, address, "asset()", None, block))
    if not asset or not int(asset, 16):
        return None
    total, shares = await value(adapter, address, "totalAssets()", block=block), await value(adapter, address, "totalSupply()", block=block)
    if total is None or shares is None:
        return None
    unit, worth = await token(adapter, asset), await value(adapter, address, "convertToAssets(uint256)", shares, block=block)
    return [_result(FORMS[0], "What all shares can be exchanged for is not more than the assets that the vault reports.",
                    [_line("all shares, in assets", worth, unit), _line("reported assets", total, unit)], None if worth is None else worth <= total,
                    "Both values come from the vault itself. Whether the reported assets exist is not shown by this rule.")]


async def _pair(adapter, network, address, block):
    reserves = _words(await _ask(adapter, address, "getReserves()", None, block), 3)
    tokens = [_word_address(await _ask(adapter, address, n, None, block)) for n in ("token0()", "token1()")] if reserves else [None]
    if None in tokens:
        return None
    out = []
    for word, t in zip(reserves, tokens):
        unit, held, noted = await token(adapter, t), await _held(adapter, t, address, block), int(word, 16)
        out.append(_result(FORMS[1], f"The pair holds at least the {unit['symbol'] or 'token'} reserve that it uses for its price.",
                           [_line("reserve in the pair's books", noted, unit), _line("held by the pair", held, unit)], None if held is None else held >= noted))
    return out


async def _wrapped(adapter, network, address, block):
    manager = _official(network, "Uniswap V3 NonfungiblePositionManager")
    if not manager or _word_address(await _ask(adapter, manager["address"], "WETH9()", None, block)) != address:
        return None
    unit = {"symbol": adapter.symbol, "decimals": 18}
    supply, held = await value(adapter, address, "totalSupply()", block=block), await adapter.rpc("eth_getBalance", [address, block], cache=False)
    held = int(held, 16) if isinstance(held, str) and held.startswith("0x") and len(held) > 2 else None
    return [_result(FORMS[2], f"The contract holds at least 1 {adapter.symbol} for every wrapped one.", [_line("wrapped in total", supply, unit), _line(f"{adapter.symbol} held", held, unit)],
                    None if None in (supply, held) else held >= supply, "The original WETH9 contract reports its own balance as the total, so there this rule cannot fail.")]


async def _comet(adapter, network, address, block):
    base = _word_address(await _ask(adapter, address, "baseToken()", None, block))
    if not base or await value(adapter, address, "numAssets()", block=block) is None:
        return None
    raw, unit = _words(await _ask(adapter, address, "getReserves()", None, block), 1), await token(adapter, base)
    left = _signed(raw[0]) if raw else None
    return [_result(FORMS[3], "The market's own reserves are not below zero (what it holds and is owed covers what it owes its lenders).", [_line("reserves", left, unit)],
                    None if left is None else left >= 0, "The market counts every loan as money that comes back. Whether borrowers can repay is not shown by this rule.")]


async def _wsteth(adapter, network, address, block):
    steth = _word_address(await _ask(adapter, address, "stETH()", None, block))
    supply = await value(adapter, address, "totalSupply()", block=block) if steth else None
    if supply is None:
        return None
    unit, owed = await token(adapter, steth), await value(adapter, address, "getStETHByWstETH(uint256)", supply, block=block)
    if owed is None:
        return None
    held = await _held(adapter, steth, address, block)
    return [_result(FORMS[4], "The contract holds at least the stETH that all its tokens can be exchanged for.", [_line("owed for all tokens", owed, unit), _line("held", held, unit)],
                    None if held is None else held >= owed)]


async def check(network: str, address: str, adapter=None) -> dict:
    adapter, address, latest = await governance._contract(network, address, adapter)
    number, rules, unknown = max(0, latest - BEHIND), [], []
    for form, read in zip(FORMS, (_vault, _pair, _wrapped, _comet, _wsteth)):
        try:
            rules += await read(adapter, network, address, hex(number)) or []
        except ChainError:
            unknown.append(form)
    if not rules and len(unknown) == len(FORMS):
        raise SourceUnavailable("The contract could not be read, so no rule was checked")
    header = await governance._header(adapter, number)
    notes = [f"Whether the contract is one of these forms could not be read: {', '.join(unknown)}. Their rules are unknown."] if unknown else []
    reading = {"network": network, "address": address, "block": number, "block_time": ts_iso(header["time"]) if header else None, "block_hash": header.get("hash") if header else None, "rules": rules, "forms_not_read": unknown,
            "results": {r: sum(x["result"] == r for x in rules) for r in (HOLDS, BROKEN, UNREAD)}, "notes": notes + list(NOTES), "source": adapter.source_name(), "retrieved_at": now_iso()}
    return {**reading, "reading_sha256": governance.reading_sha256(reading)}


@router.get("/{network}/invariants/{address}")
async def protocol_invariants(network: str = NET, address: str = ADDRESS, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: check(network, address))
