"""Schedule, released and still locked amount of a vesting contract (roadmap S5.10.03). Read only.

Two forms are read: OpenZeppelin's VestingWallet (one wallet, any token) and Sablier Lockup (many streams, each with a number). Future amounts are
asked from the contract itself, so the shape of the curve is not guessed; where the contract cannot say, they stay unknown.
"""
import asyncio

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.chains.base import SourceUnavailable, now_iso, scaled, ts_iso
from app.chains.evm import _abi_string
from app.intel import governance
from app.intel.bridge_reserves import _address
from app.intel.governance import ADDRESS, NET, _ask
from app.intel.invariants import token, value
from app.intel.oracle_check import BEHIND, _held

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
POINTS = 6
STATUS = ("pending", "streaming", "settled (all vested, not all taken)", "cancelled", "depleted (all taken)")
NOTES = (
    "A vesting contract holds tokens until a date. That a date comes does not mean that the tokens are sold or moved.",
    "Other forms of vesting (older TokenVesting contracts, team wallets, claim contracts) are not read here.")
WALLET_NOTE = ("The total is what the wallet holds now plus what it already released, which is how the contract counts. Tokens that are sent to it later are added and partly unlocked at once. "
               "The beneficiary, or owner, can usually be changed.")
SABLIER_NOTE = "The contract says by its own name that it is Sablier. AMLPro does not check that against Sablier's list of contracts."


EPOCH = "1970-01-01T00:00:00+00:00"
ZERO_START_NOTE = ("The contract's start is 0, that is 1 January 1970, so its whole schedule lies in the past and everything it holds "
                   "counts as vested. A wallet set up this way releases at once whatever is sent to it.")


def _when(stamp: int | None) -> str | None:
    return ts_iso(stamp) if stamp and stamp < 1 << 34 else None


def _moment(stamp: int | None) -> str | None:
    """Like _when, but a time of 0 read from the contract is 1 January 1970, not unknown."""
    return EPOCH if stamp == 0 else _when(stamp)


def _view(unit: dict, **raw) -> dict:
    return {k: None if v is None or unit["decimals"] is None else scaled(v, unit["decimals"]) for k, v in raw.items()}


async def _wallet(adapter, address: str, coin: str | None, block: str, now: int) -> dict | None:
    start, duration = await value(adapter, address, "start()", block=block), await value(adapter, address, "duration()", block=block)
    if start is None or duration is None:
        return None
    unit = await token(adapter, coin) if coin else {"address": None, "symbol": adapter.symbol, "decimals": 18}
    vested_at = (lambda t: value(adapter, address, "vestedAmount(address,uint64)", coin, t, block=block)) if coin else lambda t: value(adapter, address, "vestedAmount(uint64)", t, block=block)
    released, vested = await (value(adapter, address, "released(address)", coin, block=block) if coin else value(adapter, address, "released()", block=block)), await vested_at(now)
    if released is None or vested is None:
        return None
    held = await _held(adapter, coin, address, block) if coin else int(await adapter.rpc("eth_getBalance", [address, block], cache=False), 16)
    total, end = None if held is None else held + released, start + duration
    first = max(now, start)
    moments = sorted({first + (end - first) * i // POINTS for i in range(1, POINTS + 1)}) if end > now and end < 1 << 34 else []
    later = await asyncio.gather(*(vested_at(t) for t in moments), return_exceptions=True)
    owner = await _address(adapter, address, "owner()", None, block) or await _address(adapter, address, "beneficiary()", None, block)
    return {"form": "OpenZeppelin VestingWallet", "token": unit, "recipient": owner, "sender": None, "start": _moment(start), "cliff": _when(await value(adapter, address, "cliff()", block=block)), "end": _moment(end),
            "status": "not started" if now < start else "ended" if now >= end else "running", "cancelable": None,
            "amounts": _view(unit, total=total, vested=vested, released=released, ready=max(0, vested - released), locked=None if total is None else max(0, total - vested)),
            "later": [{"time": _when(t), "vested": None if isinstance(v, BaseException) or v is None or unit["decimals"] is None else scaled(v, unit["decimals"])} for t, v in zip(moments, later)],
            "form_notes": [WALLET_NOTE] + ([ZERO_START_NOTE] if start == 0 else []) +
                          ([] if total else ["The wallet holds and released none of this token. It may hold another one: enter that token's address."])}


async def _stream(adapter, address: str, stream: int | None, block: str) -> dict | None:
    name = await _ask(adapter, address, "symbol()", None, block)
    following = await value(adapter, address, "nextStreamId()", block=block)
    if following is None or not (_abi_string(name) or "").startswith("SAB-"):
        return None
    if stream is None or not 0 < stream < following:
        raise ValueError(f"This is a Sablier contract with streams 1 to {following - 1}. Enter the number of a stream")
    ask = lambda n: value(adapter, address, n + "(uint256)", stream, block=block)
    asset = await _address(adapter, address, "getUnderlyingToken(uint256)", hex(stream), block) or await _address(adapter, address, "getAsset(uint256)", hex(stream), block)
    total, vested, taken, back, start, cliff, end, status, cancelable = await asyncio.gather(*map(ask, (
        "getDepositedAmount", "streamedAmountOf", "getWithdrawnAmount", "getRefundedAmount", "getStartTime", "getCliffTime", "getEndTime", "statusOf", "isCancelable")))
    if not asset or None in (total, vested, end):
        raise SourceUnavailable("The stream could not be read, so its schedule is unknown")
    unit, recipient = await token(adapter, asset), await _address(adapter, address, "ownerOf(uint256)", hex(stream), block)
    locked = None if back is None else max(0, total - vested - back)
    return {"form": "Sablier Lockup", "stream": stream, "token": unit, "recipient": recipient, "sender": await _address(adapter, address, "getSender(uint256)", hex(stream), block), "start": _when(start),
            "cliff": _when(cliff), "end": _when(end), "status": STATUS[status] if status is not None and status < len(STATUS) else "unknown", "cancelable": None if cancelable is None else bool(cancelable),
            "amounts": _view(unit, total=total, vested=vested, released=taken, ready=None if taken is None else max(0, vested - taken), locked=locked, returned=back), "later": [],
            "form_notes": [SABLIER_NOTE, "The contract gives the vested amount for now only, so the amounts between now and the end are not shown."]
            + (["The sender can cancel this stream. What is still locked then goes back to the sender."] if cancelable else [])}


async def schedule(network: str, address: str, coin: str | None = None, stream: int | None = None, adapter=None) -> dict:
    adapter, address, latest = await governance._contract(network, address, adapter)
    number = max(0, latest - BEHIND)
    header, block = await governance._header(adapter, number), hex(number)
    if header is None:
        raise SourceUnavailable("The block could not be read, so what is unlocked by now is unknown")
    found = await _stream(adapter, address, stream, block) or await _wallet(adapter, address, coin and coin.lower(), block, header["time"])
    if found is None:
        raise ValueError("This contract does not answer like an OpenZeppelin VestingWallet or a Sablier Lockup contract")
    notes = found.pop("form_notes")
    if found["token"]["decimals"] is None:
        notes.insert(0, "The token does not give its number of decimals, so the amounts are unknown.")
    return {"network": network, "address": address, "block": number, "block_time": ts_iso(header["time"]), **found, "notes": notes + list(NOTES), "source": adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/{network}/vesting/{address}")
async def vesting_schedule(network: str = NET, address: str = ADDRESS, token: str | None = Query(None, pattern=r"^0x[0-9a-fA-F]{40}$"), stream: int | None = Query(None, ge=1, lt=1 << 53),
                           user=Depends(get_current_user)):
    return await governance._metered(user, lambda: schedule(network, address, token, stream))
