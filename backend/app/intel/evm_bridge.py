"""Hyperlane Mailbox message-ID evidence from EVM receipt logs.

Event signatures are public and can be emitted by arbitrary contracts. The
cross-chain correlator therefore still requires independently sourced bridge
labels for both mailbox contracts before treating a message ID as strong link
evidence.
"""
import re

DISPATCH_ID_TOPIC = "0x788dbc1b7152732178210e7f4d9d010ef016f9eafbe66786bd7169f56e0c353a"
PROCESS_ID_TOPIC = "0x1cae38cdd3d3919489272725a5ae62a4f48b2989b0dae843d3c279fee18073a9"
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
WORD_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _log_index(log):
    value = log.get("logIndex")
    if isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]+", value):
        return int(value, 16)
    if type(value) is int and value >= 0:
        return value
    return None


def decode_hyperlane_message_logs(logs, max_logs=500, max_items=100):
    logs = logs if isinstance(logs, list) else []
    events, malformed = [], 0
    scanned = min(len(logs), max_logs)
    truncated = len(logs) > max_logs

    for log in logs[:max_logs]:
        if not isinstance(log, dict) or log.get("removed"):
            continue
        topics = log.get("topics")
        if not isinstance(topics, list) or not topics or not isinstance(topics[0], str):
            continue
        topic0 = topics[0].lower()
        if topic0 not in (DISPATCH_ID_TOPIC, PROCESS_ID_TOPIC):
            continue
        contract = log.get("address")
        if not isinstance(contract, str) or not ADDRESS_RE.fullmatch(contract):
            malformed += 1
            continue
        if len(topics) != 2 or not isinstance(topics[1], str) or not WORD_RE.fullmatch(topics[1][2:] if topics[1].startswith("0x") else ""):
            malformed += 1
            continue
        if log.get("data", "0x") not in ("0x", ""):
            malformed += 1
            continue
        if len(events) >= max_items:
            truncated = True
            break
        events.append({
            "protocol": "Hyperlane",
            "event_type": "DispatchId" if topic0 == DISPATCH_ID_TOPIC else "ProcessId",
            "message_id": topics[1].lower(),
            "mailbox_contract": contract.lower(),
            "log_index": _log_index(log),
        })

    dispatch_count = sum(1 for event in events if event["event_type"] == "DispatchId")
    process_count = sum(1 for event in events if event["event_type"] == "ProcessId")
    return {
        "events": events,
        "summary": {
            "message_event_count": len(events),
            "dispatch_id_count": dispatch_count,
            "process_id_count": process_count,
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "truncated": truncated,
            "coverage_note": "Decoded Hyperlane DispatchId/ProcessId signature-compatible receipt events only. Any contract can emit matching topics; independently sourced bridge labels are required before using a message ID as cross-chain evidence.",
        },
    }
