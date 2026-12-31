"""Current holders of AccessControl roles, replayed from RoleGranted and RoleRevoked events (roadmap S4.7, S4.15.03).

Read only, existing providers. Each holder found in the events is checked once with hasRole() at the latest block. A role
holder is a capability, not proof of misuse, and an address is not an identified person. Contracts that keep roles
without these events (Ownable, custom lists) are not covered, and an incomplete event search means holders can be missing.
"""
import re

from app.chains.abi import function_selector, keccak256
from app.chains.base import ChainError
from app.chains.evm import EVMChain
from app.intel.approvals import fetch_logs

GRANTED = "0x" + keccak256(b"RoleGranted(bytes32,address,address)").hex()
REVOKED = "0x" + keccak256(b"RoleRevoked(bytes32,address,address)").hex()
HAS_ROLE = function_selector("hasRole(bytes32,address)")
ROLE_NAMES = {"0x" + "0" * 64: "DEFAULT_ADMIN_ROLE",
              **{"0x" + keccak256(n.encode()).hex(): n for n in (
                  "MINTER_ROLE", "PAUSER_ROLE", "BURNER_ROLE", "UPGRADER_ROLE", "ADMIN_ROLE", "OPERATOR_ROLE", "MANAGER_ROLE",
                  "BLACKLISTER_ROLE", "FREEZER_ROLE", "RESCUER_ROLE", "GOVERNOR_ROLE", "GUARDIAN_ROLE", "EXECUTOR_ROLE",
                  "PROPOSER_ROLE", "CANCELLER_ROLE", "TIMELOCK_ADMIN_ROLE", "MINTER_ADMIN_ROLE", "PAUSE_GUARDIAN_ROLE")}}
MAX_CONFIRM, MAX_ROLES, MAX_MEMBERS = 20, 30, 25
WINDOW = 9_999
NOTE = ("Role holders come from the contract's RoleGranted and RoleRevoked events and are checked with hasRole(). A holder can "
        "call the functions that role allows; that is a capability, not proof of misuse. Roles kept without these events are not shown.")


def _word(value) -> str | None:
    return value.lower() if isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", value) else None


def decode_role_event(log, contract: str) -> dict | None:
    if not isinstance(log, dict) or str(log.get("address") or "").lower() != contract:
        return None
    topics = log.get("topics")
    if not isinstance(topics, list) or len(topics) < 4:
        return None
    kind = {GRANTED: "granted", REVOKED: "revoked"}.get(str(topics[0]).lower())
    role, account, sender = (_word(t) for t in topics[1:4])
    block, index = log.get("blockNumber"), log.get("logIndex")
    tx = str(log.get("transactionHash") or "")
    try:
        block = int(block, 16) if isinstance(block, str) else int(block)
        index = int(index, 16) if isinstance(index, str) and index not in ("", "0x") else int(index or 0)
    except (TypeError, ValueError):
        return None
    if not kind or not role or not account or account[2:26] != "0" * 24 or not re.fullmatch(r"0x[0-9a-fA-F]{64}", tx):
        return None
    return {"kind": kind, "role": role, "account": "0x" + account[26:], "sender": ("0x" + sender[26:]) if sender else None,
            "block": block, "log_index": index, "tx_hash": tx.lower()}


async def _has_role(adapter: EVMChain, contract: str, role: str, account: str) -> bool | None:
    data = HAS_ROLE + role[2:] + account[2:].rjust(64, "0")
    try:
        result = await adapter.rpc("eth_call", [{"to": contract, "data": data}, "latest"], cache=False)
    except ChainError:
        return None
    word = _word(result)
    return None if word is None or int(word, 16) > 1 else int(word, 16) == 1


async def role_holders(adapter: EVMChain, contract: str) -> dict:
    contract = contract.lower()
    out = {"state": "unavailable", "roles": [], "notes": [], "note": NOTE}
    events, complete = [], True
    for topic in (GRANTED, REVOKED):
        try:
            logs, found = await fetch_logs(adapter, topic, address=contract, window=WINDOW)
        except ChainError as exc:
            out["notes"].append(f"Role events could not be read: {str(exc)[:160]}")
            return out
        decoded = [decode_role_event(log, contract) for log in logs]
        if None in decoded:
            complete = False
            out["notes"].append("Some role records from the provider were malformed and are not used.")
        if not found["complete"]:
            complete = False
            out["notes"].append(f"Only {found['window']} was searched for role events." if found["window"] != "full history"
                                else "The provider returned its maximum number of role events; some are missing.")
        events += [d for d in decoded if d]
    members: dict[str, dict[str, dict]] = {}
    for e in sorted(events, key=lambda e: (e["block"], e["log_index"])):
        held = members.setdefault(e["role"], {})
        if e["kind"] == "granted":
            held.setdefault(e["account"], {"address": e["account"], "granted_block": e["block"], "granted_tx": e["tx_hash"],
                                            "granted_by": e["sender"]})
        else:
            held.pop(e["account"], None)
    checks = 0
    for role, held in list(members.items())[:MAX_ROLES]:
        rows = []
        for member in list(held.values())[:MAX_MEMBERS]:
            confirmed = None
            if checks < MAX_CONFIRM:
                confirmed, checks = await _has_role(adapter, contract, role, member["address"]), checks + 1
            rows.append({**member, "has_role_now": confirmed})
        if any(r["has_role_now"] is False for r in rows):
            complete = False
        out["roles"].append({"role": role, "name": ROLE_NAMES.get(role), "holders": rows, "holders_omitted": max(0, len(held) - MAX_MEMBERS)})
    if len(members) > MAX_ROLES:
        complete = False
        out["notes"].append(f"Only {MAX_ROLES} of {len(members)} roles are shown.")
    if any(r["has_role_now"] is False for role in out["roles"] for r in role["holders"]):
        out["notes"].append("For at least one holder the events and hasRole() disagree: the event record is incomplete or the contract "
                            "changes roles without events.")
    if checks >= MAX_CONFIRM and sum(len(r["holders"]) for r in out["roles"]) > MAX_CONFIRM:
        out["notes"].append(f"Only the first {MAX_CONFIRM} holders were checked with hasRole().")
    if not events:
        out["notes"].append("No role events were found. The contract may not use AccessControl or may record roles another way.")
    out["state"] = "complete" if complete else "incomplete"
    return out
