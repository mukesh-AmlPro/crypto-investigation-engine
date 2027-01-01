"""Supply, largest holders and concentration of an ERC-20 or ERC-721 contract (roadmap S4.11, S4.11.02).

Supply comes from the node, the holder list from Blockscout (no paid holder endpoint). Only the first page of
holders is read. What cannot be established is "unknown"; nothing here is a clearance.
"""
import re
from decimal import ROUND_DOWN, Decimal, localcontext

from app.chains.base import ChainError, now_iso, scaled
from app.chains.evm import EVM_ADDRESS_RE, EVMChain, _abi_string
from app.db import connect
from app.intel.burn_addresses import is_burn
from app.intel.contract_forensics import control_evidence
from app.intel.contract_signals import source_confidence
from app.intel.labels import labels_for
from app.intel.nft_timeline import ERC721, ERC1155, _call, _supports

TOTAL_SUPPLY, DECIMALS, SYMBOL, NAME = "0x18160ddd", "0x313ce567", "0x95d89b41", "0x06fdde03"
# Label categories of services that hold for many people, or hold coins for a protocol.
SERVICES = {"exchange", "custodian", "bridge", "defi", "mixer", "gambling", "merchant"}
TOPS, SHOWN = (1, 5, 10), 10
HOLDER_LIMITS = ("Supply is read at the latest block; the holder list is the explorer's index and may lag. One address is not "
                 "one person: a person can use many addresses, and an exchange, pool or other contract holds for many "
                 "people. Services are recognised only where AMLPro has an approved label.")


def _uint(value) -> int | None:
    """A whole number as the explorer sends it (decimal text or integer)."""
    text = str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
    return int(text) if re.fullmatch(r"[0-9]{1,78}", text) else None


async def _text(adapter: EVMChain, contract: str, selector: str) -> str | None:
    try:
        value = _abi_string(await adapter.rpc("eth_call", [{"to": contract, "data": selector}, "latest"]))
    except (ChainError, ValueError, TypeError, AttributeError):
        return None
    return value[:80] if value else None


async def _explorer(adapter: EVMChain, contract: str) -> tuple[dict, dict | None, str | None, str | None]:
    """(token record, holder page, source name, why not). Only Blockscout; the same base URLs and key as history.
    When no source gives a holder list, why not names what each source answered, so a refusal by one operator
    (for example bot protection on the public server) does not hide what the keyed server said."""
    reasons: list[str] = []
    token_only = {}
    for kind, base in adapter.history_candidates():
        if kind != "blockscout":
            continue
        pro = "api.blockscout.com" in base
        source = "Blockscout PRO API" if pro else "Blockscout"
        params = {"apikey": adapter.blockscout_key} if pro else None
        try:
            token = await adapter.request("GET", f"{base}/tokens/{contract}", params=params, not_found_ok=True,
                                          source=source, attempts=2)
            if not isinstance(token, dict):
                reasons.append(f"{source} returned no token record for this contract.")
                continue
            token_only = token
            page = await adapter.request("GET", f"{base}/tokens/{contract}/holders", params=params, not_found_ok=True,
                                         source=source, attempts=2)
        except ChainError as exc:
            reasons.append(f"{source}: {str(exc)[:200]}")
            continue
        if isinstance(page, dict) and isinstance(page.get("items"), list):
            return token, page, source, None
        reasons.append(f"{source} returned no holder list for this contract.")
    return token_only, None, None, " ".join(reasons) if reasons else "No Blockscout source is configured for this network."


def parse_holders(items: list) -> tuple[list[dict], int]:
    """(holders, largest first, number of unusable or repeated records)."""
    rows, bad = {}, 0
    for item in items:
        who = item.get("address") if isinstance(item, dict) else None
        address = str(who.get("hash") or "").lower() if isinstance(who, dict) else ""
        value = _uint(item.get("value")) if isinstance(item, dict) else None
        if not EVM_ADDRESS_RE.fullmatch(address) or value is None or address in rows:
            bad += 1
            continue
        flag = who.get("is_contract")
        rows[address] = {"address": address, "raw": value, "is_contract": flag if isinstance(flag, bool) else None}
    return sorted(rows.values(), key=lambda r: -r["raw"]), bad


def _percent(part: int, whole: int) -> str:
    with localcontext() as ctx:
        ctx.prec = 100
        return str((Decimal(part) * 100 / Decimal(whole)).quantize(Decimal("0.01"), rounding=ROUND_DOWN))


def _shares(rows: list[dict], whole: int | None, more: bool, problem: str | None) -> dict:
    """Share of the top 1, 5 and 10 of `rows` in `whole`. A top N is unknown when the list may be missing members."""
    out = {"status": "unknown", "note": problem, **{f"top{n}": None for n in TOPS}}
    if problem:
        return out
    for n in TOPS:
        if len(rows) >= n or (rows and not more):
            out[f"top{n}"] = _percent(sum(r["raw"] for r in rows[:n]), whole)
    if any(out[f"top{n}"] is not None for n in TOPS):
        out["status"] = "available"
    else:
        out["note"] = "Too few holders were listed to work this out."
    return out


def concentration(rows: list[dict], supply: int | None, more: bool, bad: int) -> dict:
    """Twice: every listed holder against the supply, then without burn addresses and labelled services."""
    listed = sum(r["raw"] for r in rows)
    problem = None
    if not rows:
        problem = "No holder balances are available."
    elif supply is None:
        problem = "Total supply is unknown."
    elif supply == 0:
        problem = "Total supply is zero, so there are no shares."
    elif bad:
        problem = "Some holder records were malformed or repeated, so shares would be unreliable."
    elif listed > supply:
        problem = ("The listed balances are larger than the total supply. The explorer and the node disagree, or the token "
                   "changes balances by itself.")
    kept = [r for r in rows if not (r["burn"] or r["service"])]
    removed = listed - sum(r["raw"] for r in kept)
    rest = None if supply is None else supply - removed
    without_problem = problem or (None if rest > 0 else "Nothing is left after taking out burn addresses and services.")
    return {"all": _shares(rows, supply, more, problem), "without_burn_and_services": _shares(kept, rest, more, without_problem),
            "excluded_holders": len(rows) - len(kept),
            "method": "Second figure: listed burn addresses and labelled services are removed from the holders and their "
                      "balances from the supply."}


async def holders(network: str, contract: str, adapter: EVMChain, tenant_id: str = "default") -> dict:
    contract = adapter.validate(contract).lower()
    out = {"network": network, "address": contract, "retrieved_at": now_iso(), "standard": "unknown", "state": "unknown",
           "token": None, "holders": None, "concentration": None, "collection": None, "notes": []}
    code = await adapter.rpc("eth_getCode", [contract, "latest"])
    if code in (None, "", "0x", "0x0"):
        out["notes"].append("No contract code was returned for this address, so supply and holders are unknown.")
        return out
    explorer, page, source, reason = await _explorer(adapter, contract)
    kind = str(explorer.get("type") or "")
    decimals = None
    word = await _call(adapter, contract, DECIMALS)
    if word and int(word, 16) <= 77:
        decimals = int(word, 16)
    if kind == "ERC-1155" or await _supports(adapter, contract, ERC1155):
        out.update(standard="ERC-1155", state="not_applicable")
        out["notes"].append("This is an ERC-1155 contract. Holders are per token ID, so these figures do not apply.")
        return out
    if await _supports(adapter, contract, ERC721) or kind == "ERC-721":
        out["standard"], decimals = "ERC-721", 0
    elif kind == "ERC-20" or decimals is not None:
        out["standard"] = "ERC-20"
        decimals = decimals if decimals is not None else _uint(explorer.get("decimals"))
        decimals = decimals if decimals is None or decimals <= 77 else None

    def amount(raw):
        if raw is None or decimals is None:
            return None
        with localcontext() as ctx:
            ctx.prec = 100
            return scaled(raw, decimals)

    word = await _call(adapter, contract, TOTAL_SUPPLY)
    supply, supply_source = (int(word, 16), "node (totalSupply)") if word else (_uint(explorer.get("total_supply")), None)
    if supply is not None and supply_source is None:
        supply_source = "explorer (the node gave no totalSupply)"
    out["token"] = {"name": await _text(adapter, contract, NAME), "symbol": await _text(adapter, contract, SYMBOL),
                    "decimals": decimals, "total_supply": amount(supply),
                    "total_supply_raw": None if supply is None else str(supply), "supply_source": supply_source}

    rows, bad, more = [], 0, False
    if page is not None:
        rows, bad = parse_holders(page["items"])
        more = bool(page.get("next_page_params"))
    with connect() as db:
        labels = labels_for(db, network, [r["address"] for r in rows], tenant_id)
    for r in rows:
        r["burn"] = is_burn(network, r["address"])
        found = next((x for x in labels.get(r["address"], []) if x.get("category") in SERVICES), None)
        r["service"] = {k: found.get(k) for k in ("label", "category", "classification", "source")} if found else None
    count = explorer.get("holders_count")
    count = _uint(count if count is not None else explorer.get("holders"))
    listed = bool(rows)
    note = reason if page is None else None if listed else \
        "The explorer listed no usable holder. It may not have indexed this token, so holders are unknown."
    if bad:
        note = f"{bad} holder record(s) were malformed or repeated and are not shown." + (f" {note}" if note else "")
    out["holders"] = {
        "status": "available" if listed else "unknown", "count": count, "listed": len(rows), "more": more, "source": source,
        "note": note,
        "top": [{"address": r["address"], "amount": amount(r["raw"]), "amount_raw": str(r["raw"]),
                 "share": _percent(r["raw"], supply) if supply and r["raw"] <= supply else None,
                 "is_contract": r["is_contract"], "burn": r["burn"], "service": r["service"]} for r in rows[:SHOWN]]}
    out["concentration"] = concentration(rows, supply, more, bad)
    out["state"] = "available" if out["concentration"]["all"]["status"] == "available" else "unknown"

    if out["standard"] == "ERC-721":  # S4.11.02: the collection profile adds controls and how strong that evidence is
        try:
            found = await control_evidence(network, contract, adapter)
            out["collection"] = {
                "controls": [{k: c[k] for k in ("control", "label", "status")} for c in found["controls"]],
                "source_confidence": source_confidence(found["targets"], found["proxy_known"])}
        except ChainError as exc:
            out["notes"].append(f"Contract controls could not be read, so they are unknown. {str(exc)[:200]}")
    out["notes"].append(HOLDER_LIMITS)
    return out
