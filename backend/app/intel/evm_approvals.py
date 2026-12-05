"""Strict decoders for EVM token approval receipt evidence.

The shared Approval and ApprovalForAll event signatures are intentionally
reported as standard-ambiguous without independent contract-interface proof.
"""
import re

APPROVAL_TOPIC = "0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925"
APPROVAL_FOR_ALL_TOPIC = "0x17307eab39ab6107e8899845ad3d59bd9653f200f220920489ca2b5937696c31"
WORD_RE = re.compile(r"^[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


def _topic_address(value):
    if not isinstance(value, str) or not value.startswith("0x") or not WORD_RE.fullmatch(value[2:]):
        return None
    if value[2:26] != "0" * 24:
        return None
    return "0x" + value[-40:].lower()


def _log_index(log):
    value = log.get("logIndex")
    if isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]+", value):
        return int(value, 16)
    if isinstance(value, int) and value >= 0:
        return value
    return None


def decode_approval_logs(logs, max_logs=500, max_items=500):
    logs = logs if isinstance(logs, list) else []
    rows, malformed = [], 0
    scanned = min(len(logs), max_logs)
    truncated = len(logs) > max_logs

    for log in logs[:max_logs]:
        if not isinstance(log, dict):
            continue
        topics = log.get("topics")
        if not isinstance(topics, list) or not topics or not isinstance(topics[0], str):
            continue
        topic0 = topics[0].lower()
        if topic0 not in (APPROVAL_TOPIC, APPROVAL_FOR_ALL_TOPIC):
            continue
        contract = log.get("address")
        if not isinstance(contract, str) or not ADDRESS_RE.fullmatch(contract):
            malformed += 1
            continue
        contract = contract.lower()
        data = log.get("data")
        if topic0 == APPROVAL_TOPIC:
            if len(topics) != 3 or not isinstance(data, str) or not data.startswith("0x") or not WORD_RE.fullmatch(data[2:]) or len(data) != 66:
                malformed += 1
                continue
            owner, spender = _topic_address(topics[1]), _topic_address(topics[2])
            if not owner or not spender:
                malformed += 1
                continue
            value = int(data, 16)
            row = {
                "event_type": "Approval",
                "standard": "ERC-20/ERC-721 (ambiguous)",
                "owner": owner,
                "operator": spender,
                "approved_value_raw": str(value),
                "state": "revoked" if value == 0 else "set",
                "interpretation": "The shared Approval event does not distinguish ERC-20 allowance from ERC-721 token approval by signature alone.",
            }
        else:
            if len(topics) != 3 or not isinstance(data, str) or not data.startswith("0x") or not WORD_RE.fullmatch(data[2:]) or len(data) != 66:
                malformed += 1
                continue
            owner, operator = _topic_address(topics[1]), _topic_address(topics[2])
            if not owner or not operator:
                malformed += 1
                continue
            approved = int(data, 16)
            if approved not in (0, 1):
                malformed += 1
                continue
            row = {
                "event_type": "ApprovalForAll",
                "standard": "ERC-721/ERC-1155 (ambiguous)",
                "owner": owner,
                "operator": operator,
                "approved": bool(approved),
                "state": "enabled" if approved else "revoked",
                "interpretation": "ApprovalForAll is shared by ERC-721 and ERC-1155; this event alone does not identify the token standard.",
            }
        row.update({"contract": contract, "log_index": _log_index(log)})
        if len(rows) >= max_items:
            truncated = True
            break
        rows.append(row)

    return {
        "approvals": rows,
        "summary": {
            "approval_event_count": sum(1 for row in rows if row["event_type"] == "Approval"),
            "approval_for_all_event_count": sum(1 for row in rows if row["event_type"] == "ApprovalForAll"),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "truncated": truncated,
            "coverage_note": "Decoded standard Approval and ApprovalForAll receipt events only. These are event records, not current allowance/operator state; later events may change the state, and shared signatures are standard-ambiguous without independent contract verification.",
        },
    }
