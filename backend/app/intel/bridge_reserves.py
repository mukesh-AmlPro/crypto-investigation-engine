"""What a bridge holds on Ethereum against what was minted for it on another network (roadmap S5.11.03). Read only.

The start is the token on the other network. Its Ethereum token and the contract that locks it are asked from the operator's own bridge contracts
(official_bridges.json), and the pair must be confirmed from both sides. Otherwise no difference is given.

More locked than minted is expected: a withdrawal is burned first and paid out days later, a deposit is locked first and minted minutes later.
"""
import asyncio
from decimal import Decimal

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.base import SourceUnavailable, now_iso, scaled, ts_iso
from app.intel import governance, smart_account
from app.intel.asset_registry import registry_snapshot
from app.intel.contract_control import _latest
from app.intel.contract_forensics import _word_address
from app.intel.governance import ADDRESS, NET, _ask
from app.intel.invariants import token, value
from app.intel.oracle_check import BEHIND

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
OP, OP2, ARB, ARB_ERC20, ARB_CUSTOM, POL, POL_ERC20 = (
    "OP Mainnet L1StandardBridge (proxy)", "OP Mainnet L2StandardBridge (predeploy)", "Arbitrum One L1 Gateway Router", "Arbitrum One L1 ERC20 Gateway",
    "Arbitrum One L1 Arb-Custom Gateway", "Polygon PoS RootChainManager (proxy)", "Polygon PoS ERC20Predicate (proxy)")
NETWORKS = ("optimism", "arbitrum-one", "polygon")
NOTES = (
    "A difference is a fact at two moments, not a verdict about the bridge. More locked than minted is expected while withdrawals wait (about a week on OP Mainnet and Arbitrum). "
    "Tokens can also have been burned on the other network without a withdrawal. The numbers do not show which it is.",
    "Tokens that someone sent to the lock contract by mistake also count as locked, where the bridge keeps no books per token.",
    "Not checked: whether the token can also be minted outside this bridge, and other bridges that carry the same asset.")


def _bridges() -> dict[str, str]:
    return {b["label"]: b["address"].lower() for b in registry_snapshot()["bridges"]}


async def _address(adapter, to: str, signature: str, argument: str | None = None, block: str = "latest") -> str | None:
    found = _word_address(await _ask(adapter, to, signature, None if argument is None else int(argument, 16), block))
    return found if found and int(found, 16) else None


async def _route(network: str, far, near, token_far: str, b: dict, at_far: str, at_near: str) -> dict:
    """The Ethereum token, the lock and the locked amount. ``problem`` says why the pair is not covered."""
    out = {"root": None, "lock": None, "locked": None, "how": None, "confirmed": [], "problem": None}
    if network == "optimism":
        out["root"] = await _address(far, token_far, "l1Token()", None, at_far) or await _address(far, token_far, "REMOTE_TOKEN()", None, at_far)
        bridge = await _address(far, token_far, "l2Bridge()", None, at_far) or await _address(far, token_far, "BRIDGE()", None, at_far)
        if not out["root"] or not bridge:
            return {**out, "problem": "The token does not name its Ethereum token and bridge in the standard way, so what is locked for it is not known."}
        out["lock"] = b[OP]
        if bridge != b[OP2]:
            return {**out, "problem": "The token uses another bridge than OP Mainnet's standard one, so what is locked for it is not known."}
        out["confirmed"] = ["the token names OP Mainnet's standard bridge as the one that mints it", "the bridge on Ethereum keeps books for exactly this pair"]
        out["locked"], out["how"] = await value(near, b[OP], "deposits(address,address)", out["root"], token_far, block=at_near), "the bridge's own books for this pair"
        return out
    if network == "arbitrum-one":
        out["root"] = await _address(far, token_far, "l1Address()", None, at_far)
        if not out["root"]:
            return {**out, "problem": "The token does not name its Ethereum token, so it is not a token of Arbitrum's own bridge."}
        back = _word_address(hex_word(await value(near, b[ARB], "calculateL2TokenAddress(address)", out["root"], block=at_near)))
        if back != token_far:
            return {**out, "problem": "Arbitrum's router on Ethereum names another token for this asset, so the pair is not confirmed."}
        out["lock"] = await _address(near, b[ARB], "getGateway(address)", out["root"], at_near)
        if out["lock"] not in (b[ARB_ERC20], b[ARB_CUSTOM]):
            return {**out, "problem": "This asset uses a gateway of its own, which does not hold the asset in a way that this check knows."}
        out["confirmed"] = ["the token names its Ethereum token", "Arbitrum's router on Ethereum names this token for that asset"]
        if out["lock"] == b[ARB_CUSTOM]:
            return {**out, "problem": "This asset uses Arbitrum's custom gateway. Such tokens can be minted on both sides by their maker, so locked and minted need not match."}
    else:
        out["root"] = await _address(near, b[POL], "childToRootToken(address)", token_far, at_near)
        if not out["root"]:
            return {**out, "problem": "Polygon's bridge does not list this token."}
        if await _address(near, b[POL], "rootToChildToken(address)", out["root"], at_near) != token_far:
            return {**out, "problem": "Polygon's bridge names another token for this asset, so the pair is not confirmed."}
        kind = await value(near, b[POL], "tokenToType(address)", out["root"], block=at_near)
        out["lock"] = _word_address(hex_word(await value(near, b[POL], "typeToPredicate(bytes32)", kind, block=at_near))) if kind else None
        if out["lock"] != b[POL_ERC20]:
            return {**out, "problem": "This asset is not locked in Polygon's ERC-20 contract (ETH and special tokens have their own), so what is locked is not known."}
        out["confirmed"] = ["Polygon's bridge on Ethereum lists this pair in both directions"]
    out["locked"], out["how"] = await value(near, out["root"], "balanceOf(address)", out["lock"], block=at_near), "the lock contract's balance"
    return out


def hex_word(number: int | None) -> str:
    return "0x" + format(number or 0, "064x")


async def reconcile(network: str, address: str, far=None, near=None) -> dict:
    if network not in NETWORKS:
        raise ValueError("Enter a bridged token on OP Mainnet, Arbitrum One or Polygon. For other networks the lock contracts are not on file")
    near = near or smart_account._adapter("ethereum")
    far, address, latest = await governance._contract(network, address, far)
    far_block, near_block = max(0, latest - BEHIND), max(0, await _latest(near) - BEHIND)
    at_far, at_near = hex(far_block), hex(near_block)
    minted, route, unit, head_far, head_near = await asyncio.gather(
        value(far, address, "totalSupply()", block=at_far), _route(network, far, near, address, _bridges(), at_far, at_near), token(far, address),
        governance._header(far, far_block), governance._header(near, near_block))
    root = await token(near, route["root"]) if route["root"] else None
    if None in (head_far, head_near):
        raise SourceUnavailable("A block could not be read, so the two moments are unknown")
    problem = route["problem"]
    if not problem and minted is None:
        problem = "The token does not give its total supply."
    if not problem and route["locked"] is None:
        problem = "The locked amount could not be read."
    if not problem and (unit["decimals"] is None or unit["decimals"] != root["decimals"]):
        problem = "The two tokens do not have the same known number of decimals, so the amounts cannot be compared."
    amount = lambda raw, u: scaled(raw, u["decimals"]) if raw is not None and u and u["decimals"] is not None else None
    gap = None if problem else route["locked"] - minted
    return {"network": network, "token": unit, "ethereum_token": root, "lock": route["lock"], "lock_read_from": route["how"], "confirmed": route["confirmed"],
            "minted": amount(minted, unit), "locked": amount(route["locked"], root), "state": "NOT_COMPARED" if problem else "MORE_MINTED" if gap < 0 else "LOCKED_COVERS_MINTED", "reason": problem,
            "difference": None if gap is None else amount(gap, unit), "difference_percent": format(Decimal(gap) * 100 / minted, "+.3f") if gap is not None and minted else None,
            "minted_at": {"network": network, "block": far_block, "time": ts_iso(head_far["time"])}, "locked_at": {"network": "ethereum", "block": near_block, "time": ts_iso(head_near["time"])},
            "seconds_apart": abs(head_far["time"] - head_near["time"]), "notes": list(NOTES), "source": f"{far.source_name()}, {near.source_name()}", "retrieved_at": now_iso()}


@router.get("/{network}/bridge-reserves/{address}")
async def bridge_reserves(network: str = NET, address: str = ADDRESS, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: reconcile(network, address))
