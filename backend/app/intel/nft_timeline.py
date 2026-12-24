"""Owner timeline of one ERC-721 token from its Transfer events (roadmap S4.11.04). Read only, existing providers."""
import re

from app.chains.base import ChainError, now_iso, ts_iso
from app.chains.evm import EVM_ADDRESS_RE, EVMChain
from app.intel.approvals import fetch_logs
from app.intel.burn_addresses import is_burn
from app.intel.contract_forensics import RPC_LOG_WINDOW, ZERO, _number, _word_address

TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"  # Transfer(address,address,uint256)
OWNER_OF, SUPPORTS = "0x6352211e", "0x01ffc9a7"
ERC721, ERC1155 = "80ac58cd", "d9b67a26"
MAX_SHOWN = 200


async def _call(adapter: EVMChain, contract: str, data: str) -> str | None:
    try:
        result = await adapter.rpc("eth_call", [{"to": contract, "data": data}, "latest"], cache=False)
    except ChainError:
        return None
    return result if isinstance(result, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", result) else None


async def _supports(adapter: EVMChain, contract: str, interface: str) -> bool | None:
    word = await _call(adapter, contract, SUPPORTS + interface.ljust(64, "0"))
    return None if word is None else int(word, 16) == 1


def decode_transfer(log, contract: str, token_topic: str) -> dict | None:
    """One ERC-721 Transfer of this token, or None when the record is malformed or about something else."""
    if not isinstance(log, dict) or str(log.get("address") or "").lower() != contract:
        return None
    topics = log.get("topics")
    if not isinstance(topics, list) or len(topics) < 4 or not all(isinstance(t, str) for t in topics[:4]) \
            or topics[0].lower() != TRANSFER or topics[3].lower() != token_topic:
        return None
    sender, to = _word_address(topics[1]), _word_address(topics[2])
    block, tx = _number(log.get("blockNumber")), str(log.get("transactionHash") or "")
    if sender is None or to is None or block is None or not re.fullmatch(r"0x[0-9a-fA-F]{64}", tx):
        return None
    stamp = _number(log.get("timeStamp")) if log.get("timeStamp") else None
    try:
        when = ts_iso(stamp) if stamp else None
    except (ValueError, OverflowError, OSError):
        when = None
    return {"from": sender, "to": to, "block": block, "log_index": _number(log.get("logIndex")) or 0,
            "tx_hash": tx.lower(), "timestamp": when}


def _kind(network: str, row: dict) -> str:
    if row["from"] == ZERO:
        return "mint"
    return "burn" if is_burn(network, row["to"]) else "transfer"


async def timeline(network: str, contract: str, token_id: str, adapter: EVMChain) -> dict:
    contract = adapter.validate(contract).lower()
    if not re.fullmatch(r"[0-9]{1,78}", token_id or "") or int(token_id) >= 2 ** 256:
        raise ValueError("Token ID must be a whole number")
    token_topic = "0x" + format(int(token_id), "064x")
    out = {"network": network, "contract": contract, "token_id": str(int(token_id)), "retrieved_at": now_iso(),
           "standard": "unknown", "state": "unavailable", "events": [], "events_omitted": 0,
           "owner": {"status": "unknown", "address": None, "note": None}, "notes": []}
    if await adapter.rpc("eth_getCode", [contract, "latest"]) in (None, "", "0x", "0x0"):
        out["notes"].append("No contract code was returned for this address, so there is no timeline to read.")
        return out
    if await _supports(adapter, contract, ERC1155):
        out.update(standard="ERC-1155", state="not_applicable")
        out["notes"].append("This is an ERC-1155 contract. Several wallets can hold the same token ID, so there is no "
                            "single owner and no owner timeline.")
        return out
    if await _supports(adapter, contract, ERC721):
        out["standard"] = "ERC-721"
    else:
        out["notes"].append("The contract did not confirm it is ERC-721. Only ERC-721 style Transfer events are read.")
    word = await _call(adapter, contract, OWNER_OF + token_topic[2:])
    owner = _word_address(word) if word else None
    if owner and owner != ZERO:
        out["owner"] = {"status": "available", "address": owner, "burn": is_burn(network, owner),
                        "note": "ownerOf() at the latest block." + (" This is a burn address." if is_burn(network, owner) else "")}
    else:
        out["owner"]["note"] = "ownerOf() gave no owner. A burned or never-minted token does this, and so can a failed read."
    try:
        logs, found = await fetch_logs(adapter, TRANSFER, address=contract, window=RPC_LOG_WINDOW,
                                       extra_topics={3: token_topic})
    except ChainError as exc:
        out["notes"].append(f"Transfer events could not be read: {str(exc)[:200]}")
        return out
    decoded = [decode_transfer(log, contract, token_topic) for log in logs]
    rows = {(d["tx_hash"], d["log_index"]): d for d in decoded if d}
    events = sorted(rows.values(), key=lambda e: (e["block"], e["log_index"]))
    problems = []
    if not found["complete"]:
        problems.append(f"Only {found['window']} was searched." if found["window"] != "full history"
                        else "The provider returned its maximum number of events; some are missing.")
    if None in decoded:
        problems.append("Some records from the provider were malformed and are not shown.")
    if not events:
        problems.append("The token has an owner, so its transfers are older than what was searched, or the contract records them in "
                        "another way." if out["owner"]["status"] == "available" else
                        "No Transfer event for this token was returned. It may not exist, or the contract records transfers in another way.")
    else:
        if events[0]["from"] != ZERO:
            problems.append("The first event shown is not the mint, so earlier owners are missing.")
        if any(a["to"] != b["from"] for a, b in zip(events, events[1:])):
            problems.append("There is a gap: one transfer does not start where the one before it ended.")
        last = events[-1]["to"]
        if out["owner"]["status"] == "available":
            if owner != last:
                problems.append("The last event does not match the current owner.")
        elif not is_burn(network, last):
            problems.append("The current owner could not be confirmed against the events.")
    events = [{**e, "kind": _kind(network, e)} for e in events]
    out.update(state="incomplete" if problems else "complete", events=events[-MAX_SHOWN:],
               events_omitted=max(0, len(events) - MAX_SHOWN), source=found["source"], window=found["window"])
    out["notes"] += problems
    out["notes"].append("A transfer is not necessarily a sale, and an address is not an identified person. Marketplaces "
                        "and lending contracts can hold a token for someone else.")
    return out
