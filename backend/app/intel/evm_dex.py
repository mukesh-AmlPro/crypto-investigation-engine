"""Strict Uniswap V2/V3-style DEX swap receipt event decoding.

Amounts are raw pool-perspective deltas. No token identity, valuation, or trade
direction is inferred without token0/token1 metadata and additional evidence.
"""
import re

V2_SWAP_TOPIC = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
V3_SWAP_TOPIC = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
WORD_RE = re.compile(r"^[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


def _address_topic(value):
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


def _words(data, expected):
    if not isinstance(data, str) or not data.startswith("0x") or len(data) != 2 + expected * 64:
        return None
    raw = data[2:]
    if not all(WORD_RE.fullmatch(raw[i:i + 64]) for i in range(0, len(raw), 64)):
        return None
    return [int(raw[i:i + 64], 16) for i in range(0, len(raw), 64)]


def _signed(value):
    return value - (1 << 256) if value & (1 << 255) else value


def _canonical_int24(value):
    signed = _signed(value)
    if not -(1 << 23) <= signed < (1 << 23):
        return None
    # ABI sign extension must fill all upper 232 bits for negative int24.
    expected = (1 << 256) + signed if signed < 0 else signed
    return signed if value == expected else None


def decode_dex_swap_logs(logs, max_logs=500, max_items=500):
    logs = logs if isinstance(logs, list) else []
    swaps, malformed = [], 0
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
        if not isinstance(pool, str) or not ADDRESS_RE.fullmatch(pool) or len(topics) != 3:
            malformed += 1
            continue
        sender, recipient = _address_topic(topics[1]), _address_topic(topics[2])
        if not sender or not recipient:
            malformed += 1
            continue

        if topic0 == V2_SWAP_TOPIC:
            values = _words(log.get("data"), 4)
            if values is None:
                malformed += 1
                continue
            amount0_in, amount1_in, amount0_out, amount1_out = values
            row = {
                "protocol_family": "Uniswap V2-compatible",
                "event_type": "Swap",
                "pool": pool.lower(),
                "sender": sender,
                "recipient": recipient,
                "amount0_in_raw": str(amount0_in),
                "amount1_in_raw": str(amount1_in),
                "amount0_out_raw": str(amount0_out),
                "amount1_out_raw": str(amount1_out),
                "amount0_delta_raw": str(amount0_in - amount0_out),
                "amount1_delta_raw": str(amount1_in - amount1_out),
            }
        else:
            values = _words(log.get("data"), 5)
            if values is None:
                malformed += 1
                continue
            amount0, amount1, sqrt_price_x96, liquidity, tick_word = values
            tick = _canonical_int24(tick_word)
            if sqrt_price_x96 >= (1 << 160) or liquidity >= (1 << 128) or tick is None:
                malformed += 1
                continue
            row = {
                "protocol_family": "Uniswap V3-compatible",
                "event_type": "Swap",
                "pool": pool.lower(),
                "sender": sender,
                "recipient": recipient,
                "amount0_delta_raw": str(_signed(amount0)),
                "amount1_delta_raw": str(_signed(amount1)),
                "sqrt_price_x96": str(sqrt_price_x96),
                "liquidity_raw": str(liquidity),
                "tick": tick,
            }

        row["log_index"] = _log_index(log)
        if len(swaps) >= max_items:
            truncated = True
            break
        swaps.append(row)

    return {
        "swaps": swaps,
        "summary": {
            "swap_count": len(swaps),
            "v2_compatible_swap_count": sum(1 for row in swaps if row["protocol_family"] == "Uniswap V2-compatible"),
            "v3_compatible_swap_count": sum(1 for row in swaps if row["protocol_family"] == "Uniswap V3-compatible"),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "truncated": truncated,
            "coverage_note": "Decoded Uniswap V2-compatible and V3-compatible Swap receipt events only. Amounts are raw pool-perspective deltas; token0/token1 identity, trader direction, price, USD value, and protocol authenticity are not inferred.",
        },
    }
