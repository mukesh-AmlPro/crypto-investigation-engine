"""Bounded decoders for common EVM DEX swap receipt-event shapes.

A matching event signature is evidence of a compatible event ABI, not proof
that a pool is operated by Uniswap or that its token identities are known.
Amounts remain raw integer units; no decimals, prices, or USD values inferred.
"""
import re

V2_SWAP_TOPIC = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
V3_SWAP_TOPIC = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
WORD_RE = re.compile(r"^[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


def _address(topic):
    if not isinstance(topic, str) or not topic.startswith("0x") or not WORD_RE.fullmatch(topic[2:]):
        return None
    if topic[2:26] != "0" * 24:
        return None
    return "0x" + topic[-40:].lower()


def _words(data):
    if not isinstance(data, str) or not data.startswith("0x"):
        return None
    raw = data[2:]
    if len(raw) != 5 * 64 or not re.fullmatch(r"[0-9a-fA-F]+", raw):
        return None
    return [int(raw[i:i + 64], 16) for i in range(0, len(raw), 64)]


def _index(log):
    value = log.get("logIndex")
    if isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]+", value):
        return int(value, 16)
    if isinstance(value, int) and value >= 0:
        return value
    return None


def _signed(value, bits):
    if value >= 2 ** (bits - 1):
        value -= 2 ** bits
    if not -(2 ** (bits - 1)) <= value < 2 ** (bits - 1):
        raise ValueError("signed ABI value out of range")
    return value


def decode_dex_swap_logs(logs, max_logs=500, max_items=250):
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
        if topic0 not in (V2_SWAP_TOPIC, V3_SWAP_TOPIC):
            continue
        pool = log.get("address")
        words = _words(log.get("data"))
        if not isinstance(pool, str) or not ADDRESS_RE.fullmatch(pool) or len(topics) != 3 or words is None:
            malformed += 1
            continue
        sender, recipient = _address(topics[1]), _address(topics[2])
        if not sender or not recipient:
            malformed += 1
            continue

        if topic0 == V2_SWAP_TOPIC:
            amounts = words
            row = {
                "event_type": "Swap",
                "event_shape": "Uniswap-V2-compatible",
                "pool": pool.lower(),
                "sender": sender,
                "recipient": recipient,
                "amount0_in_raw": str(amounts[0]),
                "amount1_in_raw": str(amounts[1]),
                "amount0_out_raw": str(amounts[2]),
                "amount1_out_raw": str(amounts[3]),
                "protocol_fee_field_raw": str(amounts[4]),
            }
            # The fifth ABI word is absent from the canonical V2 Swap event.
            # Reject rather than silently interpreting a non-standard 5-word payload.
            malformed += 1
            continue
        else:
            try:
                amount0 = _signed(words[0], 256)
                amount1 = _signed(words[1], 256)
                if words[2] >= 2 ** 160 or words[3] >= 2 ** 128:
                    raise ValueError("uint field out of range")
                tick = _signed(words[4], 24)
            except ValueError:
                malformed += 1
                continue
            row = {
                "event_type": "Swap",
                "event_shape": "Uniswap-V3-compatible",
                "pool": pool.lower(),
                "sender": sender,
                "recipient": recipient,
                "amount0_raw": str(amount0),
                "amount1_raw": str(amount1),
                "sqrt_price_x96_raw": str(words[2]),
                "liquidity_raw": str(words[3]),
                "tick": tick,
            }

        row["log_index"] = _index(log)
        if len(rows) >= max_items:
            truncated = True
            break
        rows.append(row)

    return {
        "swaps": rows,
        "summary": {
            "swap_event_count": len(rows),
            "v2_compatible_event_count": sum(1 for x in rows if x["event_shape"] == "Uniswap-V2-compatible"),
            "v3_compatible_event_count": sum(1 for x in rows if x["event_shape"] == "Uniswap-V3-compatible"),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "truncated": truncated,
            "coverage_note": "Only canonical Uniswap V3 Swap ABI events are decoded here. V2-compatible Swap events are recognized but excluded pending exact 4-word ABI validation. Event shape does not prove protocol identity; token addresses/decimals, prices and USD values are not inferred.",
        },
    }
