"""Who made a token or NFT collection, how old it is, and whether it looks like a known asset (roadmap S4.11). Read only.

The name and symbol are what the contract says about itself; anyone can choose them. They are compared with the short lists of assets that AMLPro recognises by
address. The age is the block in which the code appeared. The maker is worked out from that block: a contract made directly has an address that follows from its
maker's address and transaction number. What fits a copy is listed as a sign with its ordinary explanation. There is no verdict and no score.
"""
import asyncio
import re
import unicodedata

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.abi import keccak256
from app.chains.base import ChainError, now_iso, ts_iso
from app.chains.evm import _abi_string
from app.intel import governance
from app.intel.asset_registry import issuer_asset_records
from app.intel.bridge_ids import _rlp
from app.intel.contract_forensics import _number
from app.intel.governance import ADDRESS, NET, _ask, plain
from app.intel.invariants import value
from app.intel.liquidity import _Reader, first_block
from app.intel.nft_timeline import ERC721, _supports
from app.intel.poisoning import ADVERT, _fake_symbol
from app.intel.real_world_assets import ASSETS
from app.intel.staking import TOKENS

router = APIRouter(prefix="/intel", tags=["Contract evidence"])
YOUNG_DAYS, AGE_SECONDS = 30, 45  # the 30 days are documented, not calibrated
# Letters and signs that are drawn alike. Only for comparing; the text that is shown is never changed.
ALIKE = str.maketrans({"а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c", "т": "t", "у": "y", "х": "x", "ѕ": "s", "і": "l", "ј": "j", "ԁ": "d", "ԛ": "q", "ԝ": "w", "ս": "u", "օ": "o",
                       "α": "a", "β": "b", "ε": "e", "ι": "l", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u", "χ": "x", "₮": "t", "$": "s", "0": "o", "1": "l", "i": "l", "|": "l", "5": "s"})
NOTES = (
    "A name and a symbol prove nothing: any contract can use them. Only the contract address tells two tokens apart.",
    "No sign does not mean that the token is genuine or safe. AMLPro compares only with the short lists of assets that it recognises by address.",
    "The maker is the address that made the contract. It does not show which person or company stands behind it.")


def alike(text) -> str:
    """The text with look-alike letters, accents, spaces and hidden characters taken out."""
    folded = unicodedata.normalize("NFKD", str(text or "").strip().lstrip("$")).casefold().translate(ALIKE)
    return "".join(c for c in folded if c.isalnum())


def _one_apart(a: str, b: str) -> bool:
    """One letter more or less, or, in a longer word, one different letter. Short symbols differ by one letter all the time (USDT, USDC)."""
    if abs(len(a) - len(b)) > 1 or a == b or min(len(a), len(b)) < 4 or (len(a) == len(b) and len(b) < 6):
        return False
    short, long = sorted((a, b), key=len)
    i = next((i for i, (x, y) in enumerate(zip(short, long)) if x != y), len(short))
    return short[i:] == long[i + 1:] or (len(a) == len(b) and short[i + 1:] == long[i + 1:])


def known_assets() -> list[dict]:
    rows = [{"network": r["network"], "address": r["identifier"], "symbol": r["symbol"], "name": r["name"], "by": r["issuer"], "list": "listed by its issuer"} for r in issuer_asset_records()]
    rows += [{"network": "ethereum", "address": a, "symbol": v[0], "name": None, "by": v[1], "list": "AMLPro's list of staking tokens"} for a, v in TOKENS.items()]
    return rows + [{"network": "ethereum", "address": a, "symbol": v[0], "name": None, "by": v[1], "list": "AMLPro's list of real-world asset tokens"} for a, v in ASSETS.items()]


def compare(network: str, address: str, symbol: str | None, name: str | None, native: str) -> dict:
    """The recognised asset at this address, or the assets that its symbol or name resembles."""
    known = known_assets()
    here = next((k for k in known if k["network"] == network and k["address"].lower() == address), None)
    if here:
        return {"recognised": here, "similar": []}
    found = {}
    for k in known:
        for field, mine, theirs in (("symbol", symbol, k["symbol"]), ("name", name, k["name"])):
            if not mine or not theirs:
                continue
            a, b = alike(mine), alike(theirs)
            relation = "the same" if mine.strip().casefold() == theirs.casefold() else "look-alike" if a and a == b else "one letter apart" if _one_apart(a, b) else None
            if relation:
                row = found.setdefault((k["symbol"], k["by"], field), {"asset": k["symbol"], "by": k["by"], "list": k["list"], "field": field, "relation": relation, "address_here": None})
                if k["network"] == network:
                    row["address_here"] = k["address"]
    if symbol and symbol.strip().casefold() == native.casefold():
        found[native, "", "symbol"] = {"asset": native, "by": "the network itself", "list": "the network's own coin, which has no contract", "field": "symbol", "relation": "the same", "address_here": None}
    order = ("the same", "look-alike", "one letter apart")
    return {"recognised": None, "similar": sorted(found.values(), key=lambda r: (order.index(r["relation"]), r["field"] != "symbol", r["asset"]))}


def signs(similar: list[dict], symbol: str | None, name: str | None, age_days: float | None) -> list[dict]:
    rows = []
    for s in similar:
        where = f"; the recognised contract here is {s['address_here']}" if s["address_here"] else "; AMLPro has no recognised contract of it on this network"
        rows.append({"sign": f"The {s['field']} is {s['relation']} {'as' if s['relation'] == 'the same' else 'to' if s['relation'] == 'look-alike' else 'from'} {s['asset']} ({s['by']}){where}.",
                     "ordinary": "Bridged, wrapped and lending versions often keep the original's name, and unrelated projects can share a short symbol."})
    if any(_fake_symbol(t) for t in (symbol, name)):
        rows.append({"sign": "The name or symbol has hidden characters, or mixes letters of different scripts that look alike.", "ordinary": "Names in other languages, and signs such as ₮, can be ordinary."})
    if any(ADVERT.search(str(t or "")) for t in (symbol, name)):
        rows.append({"sign": "The name or symbol looks like a web address or an offer.", "ordinary": "Some projects are named after their website."})
    if age_days is not None and age_days < YOUNG_DAYS:
        rows.append({"sign": f"The contract is young: {age_days:.1f} days.", "ordinary": "Every token starts young."})
    return rows


def made_address(sender: str, nonce: int) -> str:
    """The address of a contract that an account makes with its transaction number ``nonce``."""
    number = nonce.to_bytes((nonce.bit_length() + 7) // 8, "big")
    return "0x" + keccak256(_rlp([bytes.fromhex(sender[2:]), number]))[12:].hex()


async def _maker(adapter, node, address: str, block: int) -> dict:
    """Who made the contract in that block: directly, or through another contract."""
    out = {"address": None, "tx_hash": None, "how": None, "transactions_before": None, "source": None}
    whole = await node.rpc("eth_getBlockByNumber", [hex(block), True])
    for tx in whole.get("transactions") or []:
        if isinstance(tx, dict) and not tx.get("to") and re.fullmatch(r"0x[0-9a-fA-F]{40}", str(tx.get("from"))) and _number(tx.get("nonce")) is not None:
            if made_address(tx["from"].lower(), _number(tx["nonce"])) == address:
                return {**out, "address": tx["from"].lower(), "tx_hash": tx["hash"], "how": "made it directly", "transactions_before": _number(tx["nonce"]), "source": "worked out from the block"}
    logs = await node.rpc("eth_getLogs", [{"address": address, "fromBlock": hex(block), "toBlock": hex(block)}])
    first = min((log for log in logs if isinstance(log, dict) and log.get("transactionHash")), key=lambda log: _number(log.get("logIndex")) or 0, default=None)
    tx = next((t for t in whole.get("transactions") or [] if first and isinstance(t, dict) and str(t.get("hash")).lower() == str(first["transactionHash"]).lower()), None)
    if tx:
        return {**out, "address": str(tx["from"]).lower(), "tx_hash": tx["hash"], "how": "signed the first transaction in which the contract acted, in the block of its creation; it was made through another contract",
                "transactions_before": _number(tx.get("nonce")), "source": "worked out from the block"}
    return out


async def identify(network: str, address: str, tenant_id: str = "default", adapter=None) -> dict:
    adapter, address, latest = await governance._contract(network, address, adapter)
    node, missing = _Reader(adapter), []

    async def ask(what, work):
        try:
            return await work
        except ChainError:
            missing.append(what)
            return None
    raw_name, raw_symbol, decimals, supply, collection = await asyncio.gather(ask("name", _ask(adapter, address, "name()")), ask("symbol", _ask(adapter, address, "symbol()")), ask("decimals", value(adapter, address, "decimals()")),
                                                                              ask("supply", value(adapter, address, "totalSupply()")), _supports(adapter, address, ERC721))
    said = lambda raw, limit: (plain(_abi_string(raw), limit) or None) if raw else None
    full = lambda raw: _abi_string(raw) if raw else None  # hidden characters are looked for before they are cleaned away
    name, symbol = said(raw_name, 80), said(raw_symbol, 40)
    standard = "ERC-721 collection" if collection else "ERC-20 token" if decimals is not None and supply is not None else "not known"
    age, maker = {"block": None, "time": None, "days": None}, None
    try:
        block = await first_block(node, address, latest, AGE_SECONDS)
        head, now = await governance._header(node, block), await governance._header(node, latest)
        age = {"block": block, "time": ts_iso(head["time"]) if head else None, "days": round((now["time"] - head["time"]) / 86400, 1) if head and now else None}
    except ChainError as exc:
        missing.append(f"age and maker ({plain(str(exc), 120)})")
    if age["block"]:
        try:
            maker = await asyncio.wait_for(_maker(adapter, node, address, age["block"]), 20)
        except (ChainError, asyncio.TimeoutError, AttributeError, TypeError, ValueError):
            maker = None
    if not maker or not maker["address"]:  # an explorer that already lists it
        found = await adapter.creation_evidence(address)
        if found.get("creator_address"):
            maker = {"address": found["creator_address"], "tx_hash": found.get("creation_transaction_hash"), "how": "is named as the maker by the explorer", "transactions_before": None, "source": found.get("source")}
        elif age["block"]:
            missing.append("maker")
    maker = maker if maker and maker["address"] else None
    result = compare(network, address, full(raw_symbol), full(raw_name), adapter.symbol)
    facts, loaded = governance._facts(network, [maker["address"]], tenant_id) if maker else ({}, None)
    if maker:
        maker["facts"] = facts.get(maker["address"])
    notes = list(NOTES) + ([] if standard != "ERC-721 collection" else ["AMLPro has no list of known collections, so a copy of a well-known collection is not recognised here."])
    return {"network": network, "address": address, "standard": standard, "name": name, "symbol": symbol, "decimals": decimals if standard == "ERC-20 token" else None, "created": age, "maker": maker, "sanctions_checked": loaded,
            **result, "signs": [] if result["recognised"] else signs(result["similar"], full(raw_symbol), full(raw_name), age["days"]), "not_read": missing, "notes": notes, "source": ", ".join(node.names) or adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/token-identity/{network}/{address}")
async def token_identity(network: str = NET, address: str = ADDRESS, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: identify(network, address, user.get("tenant_id", "default")))
