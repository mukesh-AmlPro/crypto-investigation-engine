"""What an EVM address held at a past block or day (roadmap S4.14). Read only.

Most free nodes keep only recent states. Each amount is asked from the network's public nodes in order until one gives the old state; when none does, it is
"not readable", never zero. Read are the network's own coin, the issuer-listed USDC and USDT, and one token that the person names.
"""
import asyncio
import time
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.intel import governance, smart_account
from app.intel.asset_registry import issuer_asset_records
from app.intel.contract_control import _latest
from app.intel.governance import ADDRESS, NET, plain
from app.intel.invariants import token as about_token
from app.intel.liquidity import _Reader
from app.intel.oracle_check import _words

router = APIRouter(prefix="/intel", tags=["Wallet intelligence"])
SECONDS, MAX_STEPS = 40, 40
NOTES = (
    "A balance is what the address held on the chain at the end of that block. It is not what a person owned.",
    "Other tokens are not looked for. An amount that no free node could give is \"not readable\". That is not zero.",
    "No price is given for the past day. Value then and now is on the transaction page.")


async def block_at(node, when: int, latest: int) -> dict:
    """The last block at or before a moment. Guesses by the average block time, then halves."""
    async def head(n):
        got = await governance._header(node, n)
        if got is None:
            raise SourceUnavailable("a block could not be read, so the day could not be found")
        return got
    low, high = await head(1), await head(latest)
    if when >= high["time"]:
        return high
    if when < low["time"]:
        raise ValueError("The network did not exist yet at that time")
    for step in range(MAX_STEPS):
        gap = high["block"] - low["block"]
        if gap <= 1:
            return low
        guess = low["block"] + gap * (when - low["time"]) // max(1, high["time"] - low["time"]) if step % 2 == 0 else low["block"] + gap // 2
        found = await head(min(high["block"] - 1, max(low["block"] + 1, guess)))
        low, high = (found, high) if found["time"] <= when else (low, found)
    raise SourceUnavailable("the block of that day could not be found in time")


async def read(network: str, address: str, block: int | None = None, day: date | None = None, token: str | None = None, adapter=None) -> dict:
    if not smart_account.ADDRESS_RE.fullmatch(address or ""):
        raise ValueError("Enter an EVM address")
    if (block is None) == (day is None):
        raise ValueError("Enter a block or a day, not both")
    adapter, address, deadline = adapter or smart_account._adapter(network), address.lower(), time.monotonic() + SECONDS
    node, latest = _Reader(adapter), await _latest(adapter)
    if day is not None:
        end = datetime.combine(day + timedelta(days=1), datetime.min.time(), timezone.utc)
        if day > datetime.now(timezone.utc).date():
            raise ValueError("That day is in the future")
        try:
            header = await asyncio.wait_for(block_at(node, int(end.timestamp()) - 1, latest), SECONDS)
        except asyncio.TimeoutError as exc:
            raise SourceUnavailable("The block of that day could not be found in time") from exc
        block = header["block"]
    elif block > latest:
        raise ValueError(f"The newest block is {latest}")
    else:
        header = await governance._header(node, block)
    at = hex(block)

    async def one(name, contract, decimals, symbol):
        row = {"asset": symbol, "contract": contract, "listed": name, "amount": None, "state": "not readable", "reason": None}
        try:
            left = max(1, deadline - time.monotonic())
            if contract is None:
                raw = int(await asyncio.wait_for(node.rpc("eth_getBalance", [address, at]), left), 16)
            else:
                answer = await asyncio.wait_for(node.rpc("eth_call", [{"to": contract, "data": "0x70a08231" + address[2:].rjust(64, "0")}, at]), left)
                words = _words(answer, 1)
                if not words:  # no answer: the token did not exist yet, or it is not a token
                    gone = await asyncio.wait_for(node.rpc("eth_getCode", [contract, at]), max(1, deadline - time.monotonic())) == "0x"
                    return {**row, "state": "no contract yet", "reason": "the token contract did not exist at that block"} if gone else {**row, "reason": "the contract gave no balance"}
                raw = int(words[0], 16)
        except (ChainError, asyncio.TimeoutError, ValueError, TypeError) as exc:
            return {**row, "reason": plain(str(exc), 150) or "the time limit was reached"}
        if decimals is None:
            return {**row, "reason": f"the token does not give its number of decimals; the raw amount is {raw}"}
        return {**row, "amount": scaled(raw, decimals), "state": "read"}
    wanted = [("own coin", None, 18, adapter.symbol)] + [("listed by its issuer", r["identifier"].lower(), 6, r["symbol"]) for r in issuer_asset_records() if r["network"] == network and r["symbol"] in ("USDC", "USDT")]
    if token and token.lower() not in {w[1] for w in wanted}:
        unit = await about_token(adapter, token.lower())
        wanted.append(("named by you", token.lower(), unit["decimals"], unit["symbol"] or "unnamed token"))
    rows = [await one(*w) for w in wanted]  # one after the other: the free nodes with old states are few
    reading = {"network": network, "address": address, "block": block, "block_time": ts_iso(header["time"]) if header else None, "block_hash": header.get("hash") if header else None, "asked_day": day.isoformat() if day else None, "latest_block": latest, "balances": rows,
            "unread": sum(r["state"] == "not readable" for r in rows), "notes": list(NOTES), "source": ", ".join(node.names) or adapter.source_name(), "retrieved_at": now_iso()}
    return {**reading, "reading_sha256": governance.reading_sha256(reading)}


@router.get("/historical-balance/{network}/{address}")
async def historical_balance(network: str = NET, address: str = ADDRESS, block: int | None = Query(None, ge=1, lt=1 << 53), day: date | None = Query(None),
                             token: str | None = Query(None, pattern=r"^0x[0-9a-fA-F]{40}$"), user=Depends(get_current_user)):
    return await governance._metered(user, lambda: read(network, address, block, day, token))
