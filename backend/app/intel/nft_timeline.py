"""Owner timeline of one ERC-721 token from its Transfer events and, for batch-minted collections, EIP-2309
ConsecutiveTransfer range events (roadmap S4.11.04). Read only, existing providers."""
import re
from collections import Counter
from datetime import datetime, timedelta

from app.chains.base import ChainError, now_iso, ts_iso
from app.chains.evm import EVM_ADDRESS_RE, EVMChain
from app.intel.approvals import fetch_logs
from app.intel.burn_addresses import is_burn
from app.intel.contract_forensics import RPC_LOG_WINDOW, ZERO, _number, _word_address

TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"  # Transfer(address,address,uint256)
# EIP-2309 ConsecutiveTransfer(uint256 indexed fromTokenId, uint256 toTokenId, address indexed fromAddress, address indexed toAddress):
# one event for a range of token IDs, used by batch-minting collections (for example OpenZeppelin ERC721Consecutive).
CONSECUTIVE = "0xdeaa91b6123d068f5821d0fb0678463d1a8a6079fe8af5de3ce5e896dcf9133d"
OWNER_OF, SUPPORTS = "0x6352211e", "0x01ffc9a7"
ERC721, ERC1155 = "80ac58cd", "d9b67a26"
MAX_SHOWN = 200
SHORT_TRIP = timedelta(days=7)
MAX_EXAMPLES, MAX_CODE_CHECKS = 5, 8
# Wash-trading indicators (roadmap S4.11.05, S4.11.03): what the owner timeline alone can show.
PATTERNS = (
    ("returns", "The token went back to an earlier owner",
     "Moving between a person's own wallets, a loan repaid, staking ended or a listing cancelled at a marketplace also do this."),
    ("repeated_pair", "Three or more moves between the same two addresses",
     "Own wallets, or repeated use of one lending, staking or escrow contract, also do this."),
    ("short_round_trip", "Out and back to the same wallet within 7 days",
     "A short loan, staking, a cancelled marketplace escrow or a move between own wallets also does this."),
)
PATTERN_LIMITS = ("Indicators only, not proof of wash trading. Prices and payments are not read, so a transfer may not be a "
                  "sale, and buying and selling between wallets of one owner cannot be told apart from real trades. Only "
                  "this one token was checked, not the collection.")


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


def decode_consecutive(log, contract: str, token_id: int):
    """A ConsecutiveTransfer whose ID range holds this token as an event; "other" for another range; None when malformed."""
    if not isinstance(log, dict) or str(log.get("address") or "").lower() != contract:
        return None
    topics, data = log.get("topics"), str(log.get("data") or "")
    if not isinstance(topics, list) or len(topics) < 4 or not all(isinstance(t, str) for t in topics[:4]) \
            or topics[0].lower() != CONSECUTIVE or not re.fullmatch(r"0x[0-9a-fA-F]{64}", topics[1]) \
            or not re.fullmatch(r"0x[0-9a-fA-F]{64}", data):
        return None
    first, last = int(topics[1], 16), int(data, 16)
    if last < first:
        return None
    if not first <= token_id <= last:
        return "other"
    sender, to = _word_address(topics[2]), _word_address(topics[3])
    block, tx = _number(log.get("blockNumber")), str(log.get("transactionHash") or "")
    if sender is None or to is None or block is None or not re.fullmatch(r"0x[0-9a-fA-F]{64}", tx):
        return None
    stamp = _number(log.get("timeStamp")) if log.get("timeStamp") else None
    try:
        when = ts_iso(stamp) if stamp else None
    except (ValueError, OverflowError, OSError):
        when = None
    return {"from": sender, "to": to, "block": block, "log_index": _number(log.get("logIndex")) or 0, "tx_hash": tx.lower(),
            "timestamp": when, "batch": {"event": "ConsecutiveTransfer (EIP-2309)", "first_token_id": str(first), "last_token_id": str(last)}}


def _kind(network: str, row: dict) -> str:
    if row["from"] == ZERO:
        return "mint"
    return "burn" if is_burn(network, row["to"]) else "transfer"


def _when(event: dict) -> datetime | None:
    return datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")) if event.get("timestamp") else None


def wash_indicators(network: str, events: list[dict], complete: bool) -> dict:
    """found / not_found / unknown per pattern. not_found needs the complete history."""
    hits: dict[str, list] = {key: [] for key, _, _ in PATTERNS}
    owners, left, pairs, received, untimed = set(), {}, {}, Counter(), False
    for event in events:
        sender, to = event["from"], event["to"]
        moved = sender != to and sender != ZERO and not is_burn(network, to)
        if moved:
            pairs.setdefault(frozenset((sender, to)), []).append(event)
            if to in owners:
                hits["returns"].append(event)
                if to in left:
                    start, end = _when(left[to]), _when(event)
                    if start is None or end is None:
                        untimed = True
                    elif end - start <= SHORT_TRIP:
                        hits["short_round_trip"].append(event)
            left[sender] = event
            owners.add(sender)
        if to != sender and not is_burn(network, to):
            owners.add(to)
            received[to] += 1
    hits["repeated_pair"] = [moves[-1] for moves in pairs.values() if len(moves) >= 3]
    rows = []
    for key, label, ordinary in PATTERNS:
        unknown = not complete or (key == "short_round_trip" and untimed)
        rows.append({"indicator": key, "label": label, "ordinary_explanations": ordinary,
                     "status": "found" if hits[key] else "unknown" if unknown else "not_found", "count": len(hits[key]),
                     "examples": [{k: e[k] for k in ("from", "to", "block", "timestamp", "tx_hash")}
                                  for e in hits[key][-MAX_EXAMPLES:]]})
    return {"rows": rows, "transfers": sum(len(moves) for moves in pairs.values()), "owners_seen": len(owners),
            "received_more_than_once": sum(1 for n in received.values() if n > 1), "history_complete": complete,
            "note": PATTERN_LIMITS}


async def _contracts_among(adapter: EVMChain, addresses: list[str]) -> dict:
    """True = contract, False = no contract code (a delegated wallet, EIP-7702, counts as a wallet), None = not read."""
    out = {}
    for address in addresses[:MAX_CODE_CHECKS]:
        try:
            code = str(await adapter.rpc("eth_getCode", [address, "latest"]) or "")
        except ChainError:
            code = ""
        out[address] = None if not code else not (code in ("0x", "0x0") or code.lower().startswith("0xef0100"))
    return out


async def timeline(network: str, contract: str, token_id: str, adapter: EVMChain) -> dict:
    contract = adapter.validate(contract).lower()
    if not re.fullmatch(r"[0-9]{1,78}", token_id or "") or int(token_id) >= 2 ** 256:
        raise ValueError("Token ID must be a whole number")
    token_topic = "0x" + format(int(token_id), "064x")
    out = {"network": network, "contract": contract, "token_id": str(int(token_id)), "retrieved_at": now_iso(),
           "standard": "unknown", "state": "unavailable", "events": [], "events_omitted": 0,
           "owner": {"status": "unknown", "address": None, "note": None}, "notes": [], "patterns": None}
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
        out["patterns"] = wash_indicators(network, [], False)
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
    if not events or events[0]["from"] != ZERO:
        # S4.11.04: a batch-minted token has no Transfer of its own for the mint; read the range events instead.
        try:
            batch_logs, batch_found = await fetch_logs(adapter, CONSECUTIVE, address=contract, window=RPC_LOG_WINDOW)
        except ChainError as exc:
            batch_logs, batch_found = [], None
            problems.append(f"Batch mint events (EIP-2309) could not be read: {str(exc)[:160]}")
        batch = [decode_consecutive(log, contract, int(token_id)) for log in batch_logs]
        if None in batch:
            problems.append("Some batch mint records from the provider were malformed and are not shown.")
        for event in (b for b in batch if isinstance(b, dict)):
            rows.setdefault((event["tx_hash"], event["log_index"]), event)
        events = sorted(rows.values(), key=lambda e: (e["block"], e["log_index"]))
        if batch_found and not batch_found["complete"] and not (events and events[0]["from"] == ZERO):
            problems.append(f"Batch mint events: only {batch_found['window']} was searched." if batch_found["window"] != "full history"
                            else "Batch mint events: the provider returned its maximum number; some are missing.")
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
               events_omitted=max(0, len(events) - MAX_SHOWN), source=found["source"], window=found["window"],
               patterns=wash_indicators(network, events, not problems))
    examples = [a for row in out["patterns"]["rows"] for e in row["examples"] for a in (e["from"], e["to"])]
    out["patterns"]["contracts"] = await _contracts_among(adapter, list(dict.fromkeys(examples)))
    out["notes"] += problems
    out["notes"].append("A transfer is not necessarily a sale, and an address is not an identified person. Marketplaces "
                        "and lending contracts can hold a token for someone else.")
    return out
