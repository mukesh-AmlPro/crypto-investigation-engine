"""DAO governance checks for one Governor contract (roadmap S5.12.01, S5.12.05, S6.13.03). Read only, existing providers only.

ProposalCreated has the same form in OpenZeppelin Governor and in Compound GovernorAlpha and GovernorBravo. Any contract can emit
it, so the contract is also asked for its voting settings and for the present state of each proposal; one that does not answer is
"unconfirmed". Blocks that were not read are unknown, never "no proposals". Shares of the vote are only given when every block of
the voting window was read and the sums agree with the contract's own count, where it gives one.

Watch target "governance": the first check is a silent baseline, then each new proposal is one alert that names the points to check.
"""
import asyncio
import hashlib
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.auth import get_current_user
from app.chains.abi import function_selector
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.chains.evm import _abi_string
from app.chains.registry import get_adapter
from app.db import connect
from app.intel import safe_signers, sanctions, smart_account
from app.intel.contract_control import MAX_ALERTS, _latest, _log_base, _logs, _windows, topic
from app.intel.contract_forensics import _number, _word_address
from app.intel.defi import _metered_pool_history as _metered
from app.intel.timelock import NAMES, _call, _dynamic

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
PROPOSED = topic("ProposalCreated(uint256,address,address[],uint256[],string[],bytes[],uint256,uint256,string)")
CAST, CAST_PARAMS, CAST_ALPHA = (topic("VoteCast(address,uint256,uint8,uint256,string)"),
                                 topic("VoteCastWithParams(address,uint256,uint8,uint256,string,bytes)"),
                                 topic("VoteCast(address,uint256,bool,uint256)"))
STATES = ("Pending", "Active", "Canceled", "Defeated", "Succeeded", "Queued", "Expired", "Executed")
CHOICES = ("Against", "For", "Abstain")
MAX_PROPOSALS, MAX_ACTIONS, MAX_READ_ACTIONS, MAX_TEXT = 20, 20, 200, 1500
TIME_FROM = 1_500_000_000  # a voting window at or above this is in seconds (EIP-6372 timestamp clock), below it in blocks
SHORT_SECONDS = 24 * 3600
REVERTED = re.compile(r"revert|invalid opcode|out of gas|stack underflow", re.I)
NOTE = ("The points to check are facts about the calls, the voting time and the addresses. They do not say that a proposal is harmful, "
        "and a proposal without any is not shown to be safe. The description is written by the proposer and may not match the calls.")
UNCONFIRMED = "Unconfirmed: this contract does not answer like a Governor, so its events may say anything."
VOTER_NOTE = ("Voting power belongs to an address, not to a person. An exchange, custodian or delegate can vote for many people, and one "
              "person can use many addresses.")
_KINDS = (
    ("owner", "Calls a function that changes who owns or administers a contract",
     ("transferOwnership(address)", "acceptOwnership()", "renounceOwnership()", "setOwner(address)", "changeAdmin(address)", "acceptAdmin()",
      "setPendingAdmin(address)", "_setPendingAdmin(address)", "_acceptAdmin()", "changeProxyAdmin(address,address)")),
    ("upgrade", "Calls a function that replaces the code a contract runs",
     ("upgradeTo(address)", "upgradeToAndCall(address,bytes)", "upgrade(address,address)", "upgradeAndCall(address,address,bytes)",
      "setImplementation(address)", "_setImplementation(address)")),
    ("role", "Calls a function that grants a role", ("grantRole(bytes32,address)",)),
    ("funds", "Moves tokens or coin, or lets another address move tokens",
     ("transfer(address,uint256)", "transferFrom(address,address,uint256)", "safeTransferFrom(address,address,uint256)",
      "approve(address,uint256)", "increaseAllowance(address,uint256)")),
    ("mint", "Creates new tokens", ("mint(address,uint256)",)),
    ("rules", "Changes the voting rules or the timelock",
     ("setVotingPeriod(uint256)", "setVotingPeriod(uint32)", "setVotingDelay(uint256)", "setVotingDelay(uint48)", "setProposalThreshold(uint256)",
      "updateQuorumNumerator(uint256)", "updateTimelock(address)", "_setVotingPeriod(uint256)", "_setVotingDelay(uint256)",
      "_setProposalThreshold(uint256)", "updateDelay(uint256)", "setDelay(uint256)")))
KIND_OF = {function_selector(s): kind for kind, _, names in _KINDS for s in names}


# ---------------------------------------------------------------- decoding
def plain(text, limit: int) -> str:
    """Untrusted chain text as plain text: no control, direction or invisible characters, cut to ``limit``."""
    text = "".join(c if c == "\n" or c.isprintable() else " " for c in str(text or "")).strip()
    return text if len(text) <= limit else text[:limit] + "…"


def _word(raw: bytes, at: int) -> int:
    if at + 32 > len(raw):
        raise ValueError("cut short")
    return int.from_bytes(raw[at:at + 32], "big")


def _action(target: str, value: int, signature: bytes, data: bytes) -> dict:
    """One call. The Compound form carries the signature as text and leaves its identifier out of the call data."""
    text = signature.decode("utf-8", "replace")
    if not text:
        call = _call(data)
    elif len(signature) <= 200:
        call = {**_call(bytes.fromhex(function_selector(text)[2:]) + data), "function": plain(text, 200)}
    else:
        call = {**_call(b""), "function": plain(text, 200), "arguments": "0x" + data.hex()[:512], "arguments_cut": len(data) > 256}
    return {"target": target, "value_wei": str(value), "kind": KIND_OF.get(call["selector"]),
            "known": call["selector"] in NAMES, "calls": bool(text or data), **call}


def decode_proposal(log, address: str, start: int, end: int) -> dict:
    """One ProposalCreated event. ValueError when it is malformed, out of range or from another contract."""
    if isinstance(log, dict) and isinstance(log.get("topics"), list):  # explorers pad the topic list with null
        log = {**log, "topics": [t for t in log["topics"] if t]}
    base = _log_base(log, {address}, start, end)
    if base is None or base["topics"][0] != PROPOSED or len(base["topics"]) > 2:
        raise ValueError("not a proposal event")
    raw = bytes.fromhex(base["data"])
    head = [_word(raw, 32 * i) for i in range(9 - len(base["topics"][1:]))]
    if len(base["topics"]) == 2:  # some Compound copies index the proposer (seen live); a small number there would be the proposal instead
        if int(base["topics"][1], 16) < 1 << 64:
            raise ValueError("not a known form")
        head.insert(1, int(base["topics"][1], 16))
    proposer = _word_address(format(head[1], "064x"))
    lists = []
    for i in range(2, 6):
        at = head[i]
        size = _word(raw, at)
        if size > (len(raw) - at - 32) // 32:
            raise ValueError("cut short")
        lists.append((at + 32, size))
    count = lists[0][1]
    if proposer is None or any(size != count for _, size in lists):
        raise ValueError("the lists do not match")
    (targets, _), (values, _), (signatures, _), (calldatas, _) = lists
    item = lambda at, i: _dynamic(raw, at + _word(raw, at + 32 * i))
    actions = []
    for i in range(min(count, MAX_READ_ACTIONS)):
        target = _word_address(raw[targets + 32 * i:targets + 32 * i + 32].hex())
        if target is None:
            raise ValueError("not an address")
        actions.append(_action(target, _word(raw, values + 32 * i), item(signatures, i), item(calldatas, i)))
    text = _dynamic(raw, head[8]).decode("utf-8", "replace")
    description = plain(text, MAX_TEXT)
    return {"proposal_id": str(head[0]), "proposer": proposer, "block": base["block"], "log_index": base["log_index"],
            "tx_hash": base["tx_hash"], "start": head[6], "end": head[7], "actions": actions, "actions_total": count,
            "description": description, "description_cut": len(description) > MAX_TEXT}


def decode_vote(log, address: str, start: int, end: int) -> dict:
    """One vote. ``split`` holds the weight per choice. ValueError when the record is malformed."""
    if isinstance(log, dict) and isinstance(log.get("topics"), list):
        log = {**log, "topics": [t for t in log["topics"] if t]}
    base = _log_base(log, {address}, start, end)
    if base is None or base["topics"][0] not in (CAST, CAST_PARAMS, CAST_ALPHA):
        raise ValueError("not a vote event")
    raw = b"".join(bytes.fromhex(t[2:]) for t in base["topics"][1:]) + bytes.fromhex(base["data"])
    voter = _word_address(raw[:32].hex())
    support, weight = _word(raw, 64), _word(raw, 96)
    if voter is None or support > 255:
        raise ValueError("malformed vote")
    split = {CHOICES[support] if support < 3 else f"Choice {support}": weight}
    if base["topics"][0] == CAST_PARAMS:
        skip = 32 * (len(base["topics"]) - 1)  # offsets count from the start of the data, not of the topics
        params = _dynamic(raw, skip + _word(raw, 160))
        parts = [int.from_bytes(params[i:i + 16], "big") for i in (0, 16, 32)] if len(params) == 48 else []
        if parts and sum(parts) == weight:  # fractional voting: one voter splits the weight (against, for, abstain)
            split = {name: part for name, part in zip(CHOICES, parts) if part}
    return {"voter": voter, "proposal_id": str(_word(raw, 32)), "weight": weight, "split": split, "key": (base["block"], base["log_index"])}


# ---------------------------------------------------------------- asking the contract
async def _ask(adapter, contract: str, signature: str, argument: int | None = None, block: str = "latest") -> str | None:
    """The answer, or None when the contract has none. ChainError when the node could not be asked."""
    return await _answer(adapter, contract, function_selector(signature) + ("" if argument is None else format(argument, "064x")), block)


async def _answer(adapter, contract: str, data: str, block: str = "latest") -> str | None:
    try:
        value = await adapter.rpc("eth_call", [{"to": contract, "data": data}, block], cache=False)
    except ChainError as exc:
        if REVERTED.search(str(exc)):
            return None
        raise
    return value if isinstance(value, str) and re.fullmatch(r"0x(?:[0-9a-fA-F]{64})+", value) else None


async def _ask_all(adapter, contract: str, questions) -> tuple[list, list[str]]:
    """Answers in order (None: no answer) and the names of the questions that could not be asked."""
    got = await asyncio.gather(*(_ask(adapter, contract, *q) for q in questions), return_exceptions=True)
    for g in got:
        if isinstance(g, BaseException) and not isinstance(g, ChainError):
            raise g
    return [None if isinstance(g, ChainError) else g for g in got], [q[0] for q, g in zip(questions, got) if isinstance(g, ChainError)]


async def _confirmed(adapter, address: str) -> bool | None:
    """True when the contract answers with its voting period and delay, None when it could not be asked."""
    got, failed = await _ask_all(adapter, address, (("votingPeriod()",), ("votingDelay()",)))
    return None if failed else all(g is not None and len(g) == 66 for g in got)


async def governor(adapter, address: str) -> dict:
    """What the contract says about itself. A missing answer is None; ``not_read`` names questions the node did not pass on."""
    names = ("votingPeriod()", "votingDelay()", "proposalThreshold()", "quorumVotes()", "timelock()", "token()", "comp()", "uni()", "name()",
             "COUNTING_MODE()")
    got, failed = await _ask_all(adapter, address, [(n,) for n in names])
    period, delay, threshold, quorum, timelock, *tokens, name, mode = got
    number = lambda v: str(int(v, 16)) if v and len(v) == 66 else None
    token = next((a for a in map(_word_address, tokens) if a and int(a, 16)), None)
    symbol, decimals = await adapter._token_meta(token) if token else (None, None)
    controller = _word_address(timelock)
    return {"confirmed": None if {"votingPeriod()", "votingDelay()"} & set(failed) else number(period) is not None and number(delay) is not None,
            "name": plain(_abi_string(name), 80) if name else None, "voting_period": number(period), "voting_delay": number(delay),
            "proposal_threshold": number(threshold), "quorum_votes": number(quorum), "counting_mode": plain(_abi_string(mode), 80) if mode else None,
            "timelock": controller if controller and int(controller, 16) else None, "token": token, "token_symbol": plain(symbol, 20) or None,
            "token_decimals": decimals if decimals is not None and decimals <= 36 else None, "not_read": failed}


async def _header(adapter, block: int) -> dict | None:
    """Block number, time and, on Arbitrum, the Ethereum block number that its contracts see."""
    try:
        data = await adapter.rpc("eth_getBlockByNumber", [hex(block), False])
        stamp, l1 = _number(data["timestamp"]), _number(data["l1BlockNumber"]) if data.get("l1BlockNumber") else None
    except (ChainError, AttributeError, KeyError, TypeError):
        return None
    return {"block": block, "time": stamp, "l1": l1, "hash": data.get("hash")} if stamp else None


def reading_sha256(reading: dict) -> str:
    """A fingerprint of a state reading: the same block gives the same one on another day (S4.14). When and from whom it was read is left out."""
    kept = {k: v for k, v in reading.items() if k not in ("retrieved_at", "source", "latest_block", "notes", "asked_day")}
    return hashlib.sha256(json.dumps(kept, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def _unit(start: int, header: dict | None) -> str | None:
    """What the voting window is counted in: "time", "block", "l1" (Ethereum blocks on Arbitrum), or None when that is not known."""
    if start >= TIME_FROM:
        return "time"
    if header is None:
        return None
    return "l1" if header["l1"] and abs(start - header["l1"]) < abs(start - header["block"]) else "block"


async def _pace(adapter, latest: int) -> dict:
    """Seconds per unit, measured over the last 5,000 blocks. Empty for units that could not be measured."""
    new, old = await asyncio.gather(_header(adapter, latest), _header(adapter, max(0, latest - 5000)))
    out = {"time": 1}
    for unit in ("block", "l1"):
        if new and old and None not in (new[unit], old[unit]) and new[unit] > old[unit] and new["time"] > old["time"]:
            out[unit] = (new["time"] - old["time"]) / (new[unit] - old[unit])
    return out


def _facts(network: str, addresses, tenant_id: str) -> tuple[dict, bool]:
    """Labels and sanctions per address, and whether a sanctions list is loaded at all."""
    with connect() as db:
        loaded = sanctions.dataset_available(db)
    return {a: smart_account.delegate_facts(network, a, tenant_id) for a in addresses}, loaded


def _state_name(code: int | None) -> str:
    """Some DAOs add states of their own (Nouns answers 10, seen live); their meaning is not in the contract's answer."""
    return "unknown" if code is None else STATES[code] if code < len(STATES) else f"the contract's own state {code}" if code < 256 else "unknown"


def indicators(proposal: dict, seconds: float | None, warning: list[str]) -> list[dict]:
    """Facts worth a look, each with the numbers of the calls it is about. Not a verdict."""
    calls = list(enumerate(proposal["actions"], 1))
    out = []
    for kind, text, _ in _KINDS:
        hit = [i for i, a in calls if a["kind"] == kind or (kind == "funds" and a["value_wei"] != "0")]
        if hit:
            out.append({"id": kind, "text": text, "actions": hit})
    unknown = [i for i, a in calls if a["calls"] and not a["known"]]
    if unknown:
        out.append({"id": "unknown_function", "text": "Calls a function that is not on AMLPro's short list, so what it does was not checked",
                    "actions": unknown})
    if seconds is not None and 0 <= seconds < SHORT_SECONDS:
        out.append({"id": "short_voting", "text": f"Very short voting period: about {round(seconds / 3600, 1):g} hours. AMLPro marks less than "
                    f"{SHORT_SECONDS // 3600} hours", "actions": []})
    return out + [{"id": "proposer", "text": "Proposer: " + reason, "actions": []} for reason in warning]


async def _describe(adapter, network: str, address: str, found: list[dict], latest: int, tenant_id: str) -> list[dict]:
    """State, voting time, proposer facts and points to check for decoded proposals."""
    pace, (states, failed), headers = await asyncio.gather(
        _pace(adapter, latest), _ask_all(adapter, address, [("state(uint256)", int(p["proposal_id"])) for p in found]),
        asyncio.gather(*(_header(adapter, p["block"]) for p in found)))
    facts, loaded = _facts(network, {p["proposer"] for p in found}, tenant_id)
    out = []
    for p, state, header in zip(found, states, headers):
        code = int(state, 16) if state and len(state) == 66 else None
        unit, length = _unit(p["start"], header), p["end"] - p["start"]
        seconds = length * pace[unit] if unit in pace and 0 <= length < 1 << 40 else None
        known = facts[p["proposer"]]
        missing = [text for text, absent in (
            ("the length of the voting period", seconds is None), ("the proposer against a sanctions list (none is loaded)", not loaded),
            (f"calls {MAX_READ_ACTIONS + 1} to {p['actions_total']}", p["actions_total"] > MAX_READ_ACTIONS)) if absent]
        when = lambda value: ts_iso(value) if unit == "time" and value < 1 << 34 else None
        out.append({**p, "start": str(p["start"]), "end": str(p["end"]), "actions": p["actions"][:MAX_ACTIONS],
                    "state_now": _state_name(code),
                    "voting_unit": {"time": "time", "block": "block", "l1": "Ethereum block"}.get(unit),
                    "starts_at": when(p["start"]), "ends_at": when(p["end"]), "voting_seconds": None if seconds is None else round(seconds),
                    "timestamp": ts_iso(header["time"]) if header else None, "proposer_facts": known,
                    "indicators": indicators(p, seconds, known["warning"]), "not_checked": missing})
    return out


def _collect(logs, decode, address: str, start: int, end: int) -> tuple[list, int]:
    good, bad = [], 0
    for log in logs:
        try:
            good.append(decode(log, address, start, end))
        except (ValueError, TypeError, OverflowError):
            bad += 1
    return good, bad


async def _contract(network: str, address: str, adapter) -> tuple:
    if not smart_account.ADDRESS_RE.fullmatch(address or ""):
        raise ValueError("Enter an EVM contract address")
    adapter, address = adapter or smart_account._adapter(network), address.lower()
    latest = await _latest(adapter)
    if smart_account.parse_code(await adapter.rpc("eth_getCode", [address, "latest"], cache=False))[0] != "contract":
        raise ValueError("There is no contract at this address on this network")
    return adapter, address, latest


# ---------------------------------------------------------------- proposals
async def proposals(network: str, address: str, tenant_id: str = "default", before: int | None = None, adapter=None) -> dict:
    """The newest proposals up to block ``before`` (the newest block when not given)."""
    adapter, address, latest = await _contract(network, address, adapter)
    top = latest if before is None else min(before, latest)
    about, read = await asyncio.gather(governor(adapter, address), safe_signers._read(adapter, address, 0, top, (PROPOSED,)))
    start, logs = read["from"], read["logs"]
    if start is None:
        raise SourceUnavailable(f"The proposal events could not be read, so the proposals are unknown. {read['error'] or ''}".strip())
    if start == 0 and "JSON-RPC" not in read["source"]:  # an explorer can be behind the chain: read the newest blocks from the node too
        first, last = next(_windows(0, top, 1))
        try:
            logs = logs + await _logs(adapter, address, [PROPOSED], first, last)
        except (ChainError, ValueError) as exc:
            raise SourceUnavailable("The newest blocks could not be read, so new proposals could be missing.") from exc
    logs = [log for log in logs if (_number(log.get("blockNumber")) or 0) <= top] if start == 0 else logs
    decoded, bad = _collect(logs, decode_proposal, address, start, top)
    found = sorted({(p["block"], p["log_index"]): p for p in decoded}.values(), key=lambda p: (p["block"], p["log_index"]), reverse=True)
    shown = found[:MAX_PROPOSALS]
    notes = [] if about["confirmed"] else [UNCONFIRMED if about["confirmed"] is False else
                                          "Unconfirmed: the contract's voting settings could not be read just now."]
    if start:
        notes.append(f"Blocks 0-{start - 1} were not read. Whether there are proposals there is unknown."
                     + (f" Reason: {plain(read['error'], 200)}." if read["error"] else ""))
    if bad:
        notes.append(f"{bad} proposal event(s) could not be decoded and are not shown.")
    if len(found) > len(shown):
        notes.append(f"{len(found) - len(shown)} older proposals in these blocks are not shown. Read older blocks to see them.")
    return {"network": network, "address": address, "governor": about, "proposals":
            await _describe(adapter, network, address, shown, latest, tenant_id) if shown else [], "found": len(found), "unreadable": bad,
            "read": {"from_block": start, "to_block": top}, "latest_block": latest,
            "unread": [{"from_block": 0, "to_block": start - 1, "status": "unknown"}] if start else [],
            "older_before": shown[-1]["block"] if len(found) > len(shown) else start - 1 if start else None,
            "notes": notes + [NOTE], "source": read["source"], "retrieved_at": now_iso()}


# ---------------------------------------------------------------- votes
async def _block_at(adapter, wanted: int, unit: str, low: int, high: int) -> tuple[int, int]:
    """Blocks just before and after the moment ``wanted``, by halving. Both ends stay safe when a header cannot be read."""
    while high - low > 500:
        middle = await _header(adapter, (low + high) // 2)
        if middle is None or middle[unit] is None:
            break
        low, high = (middle["block"], high) if middle[unit] < wanted else (low, middle["block"])
    return low, high


async def _tally(adapter, address: str, proposal: dict, end: int, block: str) -> dict | None:
    """The contract's own count: OpenZeppelin proposalVotes, or the Compound proposals record."""
    number = int(proposal["proposal_id"])
    (oz, compound), _ = await _ask_all(adapter, address, (("proposalVotes(uint256)", number, block), ("proposals(uint256)", number, block)))
    words = lambda v: [int(v[i:i + 64], 16) for i in range(2, len(v), 64)] if v else []
    if len(words(oz)) == 3:
        return dict(zip(CHOICES, words(oz)))
    w = words(compound)
    if len(w) in (9, 10) and w[0] == number and w[3] == proposal["start"] and w[4] in (proposal["end"], end):
        return {"Against": w[6], "For": w[5], **({"Abstain": w[7]} if len(w) == 10 else {})}
    return None


async def votes(network: str, address: str, proposal_id: str, block: int, tenant_id: str = "default", adapter=None) -> dict:
    """Votes on the proposal that was created in ``block``, and how concentrated they are."""
    adapter, address, latest = await _contract(network, address, adapter)
    if block > latest:
        raise ValueError("That block does not exist yet")
    made, _ = _collect(await _logs(adapter, address, [PROPOSED], block, block), decode_proposal, address, block, block)
    proposal = next((p for p in made if p["proposal_id"] == str(int(proposal_id))), None)
    if proposal is None:
        raise ValueError("This proposal was not created in that block")
    number, start, end = int(proposal_id), proposal["start"], proposal["end"]
    about, header, now, (answers, _) = await asyncio.gather(
        governor(adapter, address), _header(adapter, block), _header(adapter, latest),
        _ask_all(adapter, address, (("state(uint256)", number), ("proposalDeadline(uint256)", number), ("quorum(uint256)", start),
                                     ("quorumVotes(uint256)", number))))
    state, deadline, quorum, own_quorum = (int(a, 16) if a and len(a) == 66 else None for a in answers)
    quorum = own_quorum if quorum is None else quorum  # Nouns gives a quorum per proposal
    end = max(end, deadline or 0)  # a late quorum can extend the vote
    unit = _unit(start, header)
    clock = now[unit] if now and unit else None
    is_open = state in (0, 1, None) and (clock is None or clock <= end)
    first, last = block, latest
    if unit == "block":
        first, last = max(block, min(start, latest)), max(block, min(end, latest))
    elif unit and clock is not None:
        first = (await _block_at(adapter, start, unit, block, latest))[0]
        last = latest if is_open else (await _block_at(adapter, end + 1, unit, first, latest))[1]
    begun = not (clock is not None and clock <= start)
    read = await safe_signers._read(adapter, address, first, last, (CAST, CAST_PARAMS, CAST_ALPHA)) if begun else \
        {"logs": [], "from": first, "source": adapter.source_name(), "error": None}
    if read["from"] is None:
        raise SourceUnavailable(f"The votes could not be read, so they are unknown. {read['error'] or ''}".strip())
    since = max(read["from"], first)
    logs = [log for log in read["logs"] if first <= (_number(log.get("blockNumber")) or 0) <= last] if read["from"] < first else read["logs"]
    decoded, bad = _collect(logs, decode_vote, address, since, last)
    cast = list({v["key"]: v for v in decoded if v["proposal_id"] == proposal["proposal_id"]}.values())
    choices, voters = {}, {}
    for v in cast:
        voters[v["voter"]] = voters.get(v["voter"], 0) + v["weight"]
        for name, weight in v["split"].items():
            row = choices.setdefault(name, {"votes": 0, "voters": set()})
            row["votes"] += weight
            row["voters"].add(v["voter"])
    total = sum(voters.values())
    tally = await _tally(adapter, address, proposal, end, hex(latest))
    agrees = None if tally is None else all((choices.get(n) or {"votes": 0})["votes"] == tally.get(n, 0) for n in {*choices, *tally})
    status = "not_started" if not begun else "partial" if since > first or bad else "mismatch" if agrees is False else \
        "so_far" if is_open else "complete"
    whole = status in ("so_far", "complete") and total > 0
    ranked = sorted(voters.items(), key=lambda kv: (-kv[1], kv[0]))
    percent = lambda part: (part * 20000 + total) // (2 * total) / 100 if whole else None
    decimals = about["token_decimals"]
    amount = lambda raw: None if raw is None else scaled(raw, decimals) if decimals is not None else str(raw)
    facts, loaded = _facts(network, [a for a, _ in ranked[:10]], tenant_id)
    text = {"not_started": "Voting has not started, so there are no votes yet.",
            "partial": f"Incomplete: only blocks {since}-{last} of {first}-{last} were read"
                       + (f", and {bad} vote record(s) could not be decoded" if bad else "")
                       + ". The votes and voters below are only those that were read. No shares are given, because the rest is unknown.",
            "mismatch": "The votes that were read do not add up to the contract's own count, so some are missing or counted in another way. "
                        "No shares are given.",
            "so_far": f"Voting is open. These are the votes up to block {last}; the shares can still change.",
            "complete": f"All blocks of the voting window ({first}-{last}) were read."}[status]
    notes = ([] if about["confirmed"] else [UNCONFIRMED if about["confirmed"] is False else "Unconfirmed: the voting settings could not be read."]) + [text]
    if read["error"] and status == "partial":
        notes.append(f"Reason: {plain(read['error'], 200)}.")
    if whole:
        notes.append("The sums agree with the contract's own count." if agrees else "The contract gave no count to compare the sums with.")
    if not loaded and ranked:
        notes.append("No sanctions list is loaded, so the voters were not checked against one.")
    return {"network": network, "address": address, "proposal_id": proposal["proposal_id"], "status": status, "confirmed": about["confirmed"],
            "state_now": _state_name(state),
            "read": {"from_block": since, "to_block": last} if begun else None, "window": {"from_block": first, "to_block": last},
            "unread": [{"from_block": first, "to_block": since - 1, "status": "unknown"}] if since > first else [],
            "voters": len(voters), "votes_read": amount(total), "unreadable": bad,
            "choices": [{"choice": n, "votes": amount(c["votes"]), "voters": len(c["voters"]), "share": percent(c["votes"])}
                        for n, c in sorted(choices.items(), key=lambda kv: -kv[1]["votes"])],
            "contract_count": {n: amount(v) for n, v in tally.items()} if tally else None,
            "top_share": {str(n): percent(sum(v for _, v in ranked[:n])) for n in (1, 5, 10)} if whole else None,
            "top_voters": [{"address": a, "votes": amount(v), "share": percent(v), "facts": facts[a]} for a, v in ranked[:10]],
            "indicators": [{"id": "voter", "text": f"Voter number {i} by votes{' read' if not whole else ''}: {reason}", "address": a}
                           for i, (a, _) in enumerate(ranked[:10], 1) for reason in facts[a]["warning"]],
            "quorum": amount(quorum if quorum is not None else _number(about["quorum_votes"]) if about["quorum_votes"] else None),
            "counting_mode": about["counting_mode"], "token_symbol": about["token_symbol"], "token_decimals": decimals,
            "notes": notes + [VOTER_NOTE], "source": read["source"], "retrieved_at": now_iso()}


# ---------------------------------------------------------------- watch target
async def check(watch, state: dict) -> tuple[dict, list[tuple]]:
    """The governance watch target: (new state, alerts). A failed read raises, so the stored state is kept."""
    adapter, address = get_adapter(watch["network"]), watch["address"].lower()
    latest = await _latest(adapter)
    kind = smart_account.parse_code(await adapter.rpc("eth_getCode", [address, hex(latest)], cache=False))[0]
    if kind == "unknown" or (kind != "contract" and "block" in state):
        raise ValueError("The contract code could not be read; the earlier reading is kept")
    if kind != "contract":
        return {"note": "Not applicable: this address is a wallet, not a contract. No governance alerts are raised."}, []
    if "block" in state and latest <= state["block"]:
        return state, []
    answer = await _confirmed(adapter, address)
    confirmed = state.get("confirmed") if answer is None else answer
    label = None if confirmed else UNCONFIRMED if confirmed is False else "Unconfirmed: the voting settings could not be read."
    if "block" not in state:
        return {"block": latest, "confirmed": confirmed, "note": label}, []

    first = state["block"] + 1
    read = await safe_signers._read(adapter, address, first, latest, (PROPOSED,), explorer=False)
    if read["from"] is None:
        raise ValueError(read["error"] or "The proposal events could not be read")
    decoded, bad = _collect(read["logs"], decode_proposal, address, read["from"], latest)
    found = sorted({(p["block"], p["log_index"]): p for p in decoded}.values(), key=lambda p: (p["block"], p["log_index"]))
    gaps = [text for text, there in (
        (f"Blocks {first}-{read['from'] - 1} were not read, so proposals there are unknown.", read["from"] > first),
        (f"{bad} proposal event(s) in blocks {read['from']}-{latest} could not be decoded.", bad),
        (f"{len(found) - MAX_ALERTS} older proposals in blocks {read['from']}-{latest} have no alert of their own.", len(found) > MAX_ALERTS)) if there]
    coverage = "Incomplete. " + " ".join(gaps) if gaps else f"Blocks {first}-{latest} were read."
    gap = " ".join(gaps) or state.get("gap")  # kept, so that a later complete check does not hide it
    alerts = []
    shown = found[-MAX_ALERTS:]
    for p in await _describe(adapter, watch["network"], address, shown, latest, watch["tenant_id"]) if shown else []:
        points = [i["text"] for i in p["indicators"]]
        details = {k: p[k] for k in ("proposal_id", "proposer", "block", "tx_hash", "timestamp", "state_now", "voting_unit", "start", "end", "starts_at",
                                     "ends_at", "not_checked")}
        details.update(points_to_check=points, confirmed=confirmed, calls=[{k: a[k] for k in ("target", "function", "selector", "value_wei")}
                                                                          for a in p["actions"][:10]], calls_total=p["actions_total"],
                       proposer_description=plain(p["description"], 500), log_coverage=coverage, note=(label + " " if label else "") + NOTE)
        title = "New governance proposal" + (f": {len(points)} point{'s' if len(points) > 1 else ''} to check" if points else "")
        alerts.append(("governance_proposal_flagged" if points else "governance_proposal", title + ("" if confirmed else " (unconfirmed contract)"),
                       details, f"governance:{p['proposal_id']}" + ("" if confirmed else f":{p['tx_hash']}")))  # an unconfirmed contract can repeat a number (seen live)
    return {"block": latest, "confirmed": confirmed, "gap": gap, "note": " ".join(filter(None, (label, gap))) or None}, alerts


# ---------------------------------------------------------------- routes
NET, ADDRESS = Path(pattern=r"^[a-z0-9-]{2,40}$"), Path(pattern=r"^0x[0-9a-fA-F]{40}$")


@router.get("/{network}/governor/{address}")
async def governor_proposals(network: str = NET, address: str = ADDRESS, before: int | None = Query(None, ge=0, lt=1 << 53),
                             user=Depends(get_current_user)):
    return await _metered(user, lambda: proposals(network, address, user.get("tenant_id", "default"), before))


@router.get("/{network}/timelock/{address}/pending")
async def timelock_pending(network: str = NET, address: str = ADDRESS, user=Depends(get_current_user)):
    """S5.12.04: every operation of one timelock that waits to be carried out."""
    from app.intel import timelock
    return await _metered(user, lambda: timelock.pending(network, address))


@router.get("/{network}/governor/{address}/proposal/{proposal_id}/votes")
async def governor_votes(network: str = NET, address: str = ADDRESS, proposal_id: str = Path(pattern=r"^[0-9]{1,78}$"),
                         block: int = Query(ge=0, lt=1 << 53), user=Depends(get_current_user)):
    if int(proposal_id) >= 1 << 256:
        raise HTTPException(status_code=422, detail="Enter a proposal number")
    return await _metered(user, lambda: votes(network, address, proposal_id, block, user.get("tenant_id", "default")))
