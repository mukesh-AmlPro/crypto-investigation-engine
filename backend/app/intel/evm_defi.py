"""Bounded decoders for common EVM DEX swap receipt-event shapes.

A matching event signature is evidence of a compatible event ABI, not proof
that a pool is operated by Uniswap or that its token identities are known.
Amounts remain raw integer units; no decimals, prices, or USD values inferred.
"""
import re
from decimal import Decimal

V2_SWAP_TOPIC = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
V3_SWAP_TOPIC = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
V4_SWAP_TOPIC = "0x40e9cecb9f5f1f1c5b9c97dec2917b7ee92e57ba5563708daca94dd84ad7112f"
BALANCER_V2_SWAP_TOPIC = "0x2170c741c41531aec20e7c107c24eecfdd15e69c9bb0a8dd37b1840b9e0b207b"
WORD_RE = re.compile(r"^[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


def _address(topic):
    if not isinstance(topic, str) or not topic.startswith("0x") or not WORD_RE.fullmatch(topic[2:]):
        return None
    if topic[2:26] != "0" * 24:
        return None
    return "0x" + topic[-40:].lower()


def _words(data, count):
    if not isinstance(data, str) or not data.startswith("0x"):
        return None
    raw = data[2:]
    if len(raw) != count * 64 or not re.fullmatch(r"[0-9a-fA-F]+", raw):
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
    # ABI encodes signed integers as 256-bit sign-extended words, even for int24.
    if value >= 2 ** 255:
        value -= 2 ** 256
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
        if topic0 not in (V2_SWAP_TOPIC, V3_SWAP_TOPIC, V4_SWAP_TOPIC, BALANCER_V2_SWAP_TOPIC):
            continue
        pool = log.get("address")
        if topic0 == BALANCER_V2_SWAP_TOPIC:
            words = _words(log.get("data"), 2)
            pool_id = topics[1].lower() if len(topics) == 4 and isinstance(topics[1], str) and topics[1].startswith("0x") and WORD_RE.fullmatch(topics[1][2:]) else None
            token_in, token_out = (_address(topics[2]), _address(topics[3])) if len(topics) == 4 else (None, None)
            if not isinstance(pool, str) or not ADDRESS_RE.fullmatch(pool) or not pool_id or not token_in or not token_out or words is None:
                malformed += 1
                continue
            row = {
                "event_type": "Swap",
                "event_shape": "Balancer-V2-compatible",
                "pool": pool.lower(),
                "pool_id": pool_id,
                "sender": None,
                "recipient": None,
                "token0_address": token_in,
                "token1_address": token_out,
                "token0_is_native": token_in == "0x0000000000000000000000000000000000000000",
                "token1_is_native": token_out == "0x0000000000000000000000000000000000000000",
                "amount0_raw": str(words[0]),
                "amount1_raw": str(words[1]),
            }
            row["log_index"] = _index(log)
            row["tx_hash"] = log.get("transactionHash")
            row["block_number"] = int(log["blockNumber"], 16) if isinstance(log.get("blockNumber"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log["blockNumber"]) else None
            if len(rows) >= max_items:
                truncated = True
                break
            rows.append(row)
            continue
        word_count = 4 if topic0 == V2_SWAP_TOPIC else (5 if topic0 == V3_SWAP_TOPIC else 6)
        words = _words(log.get("data"), word_count)
        if not isinstance(pool, str) or not ADDRESS_RE.fullmatch(pool) or len(topics) != 3 or words is None:
            malformed += 1
            continue

        if topic0 == V4_SWAP_TOPIC:
            # Uniswap V4 emits poolId and sender as indexed fields. It has no
            # recipient in this event; do not invent one from transaction calldata.
            sender = _address(topics[2])
            pool_id = topics[1].lower() if isinstance(topics[1], str) and topics[1].startswith("0x") and WORD_RE.fullmatch(topics[1][2:]) else None
            if not sender or not pool_id:
                malformed += 1
                continue
            try:
                amount0 = _signed(words[0], 128)
                amount1 = _signed(words[1], 128)
                if words[2] >= 2 ** 160 or words[3] >= 2 ** 128 or words[5] >= 2 ** 24:
                    raise ValueError("uint field out of range")
                tick = _signed(words[4], 24)
            except ValueError:
                malformed += 1
                continue
            row = {
                "event_type": "Swap",
                "event_shape": "Uniswap-V4-compatible",
                "pool_manager": pool.lower(),
                "pool_id": pool_id,
                "sender": sender,
                "recipient": None,
                "amount0_raw": str(amount0),
                "amount1_raw": str(amount1),
                "sqrt_price_x96_raw": str(words[2]),
                "liquidity_raw": str(words[3]),
                "tick": tick,
                "fee_raw": str(words[5]),
            }
        else:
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
            }
        elif topic0 == V3_SWAP_TOPIC:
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
        row["tx_hash"] = log.get("transactionHash")
        row["block_number"] = int(log["blockNumber"], 16) if isinstance(log.get("blockNumber"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log["blockNumber"]) else None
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
            "v4_compatible_event_count": sum(1 for x in rows if x["event_shape"] == "Uniswap-V4-compatible"),
            "balancer_v2_compatible_event_count": sum(1 for x in rows if x["event_shape"] == "Balancer-V2-compatible"),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "truncated": truncated,
            "coverage_note": "Canonical Uniswap V2, V3, V4 and Balancer V2 Swap ABI event shapes are decoded. V4 and Balancer V2 events do not expose a recipient; AMLPro leaves sender/recipient unknown when absent. Event shape does not prove protocol identity. Token addresses are used only when emitted or resolved from supported pool metadata; token decimals are optional and no prices or USD values are inferred.",
        },
    }



def _format_normalized(raw_value, decimals):
    value = Decimal(raw_value).scaleb(-decimals)
    return "0" if value == 0 else format(value.normalize(), "f")


async def enrich_dex_swaps(swaps, rpc, block_tag, max_pools=5):
    """Resolve pool token0/token1 and token decimals at the transaction block.

    Metadata is optional and bounded. No symbol, price, or USD valuation is
    fetched. Any unsupported or malformed call leaves the raw event evidence.
    """
    rows = swaps if isinstance(swaps, list) else []
    pools = list(dict.fromkeys(row.get("pool") for row in rows
                               if row.get("pool") and row.get("event_shape") not in ("Uniswap-V4-compatible", "Balancer-V2-compatible")))
    selected = pools[:max_pools]
    metadata = {}
    decimals_cache = {}

    async def eth_call(address, selector):
        value = await rpc("eth_call", [{"to": address, "data": selector}, block_tag], cache=True)
        if not isinstance(value, str) or not value.startswith("0x") or len(value) != 66 or not WORD_RE.fullmatch(value[2:]):
            return None
        return int(value, 16)

    for pool in selected:
        entry = {"token0_address": None, "token1_address": None, "token0_decimals": None,
                 "token1_decimals": None, "status": "unavailable"}
        try:
            token0_word = await eth_call(pool, "0x0dfe1681")
            token1_word = await eth_call(pool, "0xd21220a7")
            if token0_word is None or token1_word is None or token0_word >= 2 ** 160 or token1_word >= 2 ** 160:
                metadata[pool] = entry
                continue
            token0 = "0x" + format(token0_word, "040x")
            token1 = "0x" + format(token1_word, "040x")
            entry["token0_address"], entry["token1_address"] = token0, token1
            for token in (token0, token1):
                if token not in decimals_cache:
                    try:
                        value = await eth_call(token, "0x313ce567")
                        decimals_cache[token] = value if value is not None and value <= 255 else None
                    except Exception:
                        decimals_cache[token] = None
            entry["token0_decimals"] = decimals_cache[token0]
            entry["token1_decimals"] = decimals_cache[token1]
            entry["status"] = "available" if entry["token0_decimals"] is not None and entry["token1_decimals"] is not None else "partial"
        except Exception:
            pass
        metadata[pool] = entry

    for row in rows:
        if row.get("event_shape") == "Uniswap-V4-compatible":
            row["token_metadata_status"] = "not_applicable_singleton_pool_manager"
            continue
        if row.get("event_shape") == "Balancer-V2-compatible":
            row["token_metadata_status"] = "event_contains_token_addresses_no_pool_getters"
            continue
        entry = metadata.get(row.get("pool"))
        if entry is None:
            row["token_metadata_status"] = "not_inspected_limit"
            continue
        row.update(entry)
        row["token_metadata_status"] = entry["status"]
        d0, d1 = entry["token0_decimals"], entry["token1_decimals"]
        if d0 is not None and d1 is not None:
            if "amount0_raw" in row and "amount1_raw" in row:
                row["amount0_normalized"] = _format_normalized(row["amount0_raw"], d0)
                row["amount1_normalized"] = _format_normalized(row["amount1_raw"], d1)
            elif all(k in row for k in ("amount0_in_raw", "amount1_in_raw", "amount0_out_raw", "amount1_out_raw")):
                row["amount0_in_normalized"] = _format_normalized(row["amount0_in_raw"], d0)
                row["amount1_in_normalized"] = _format_normalized(row["amount1_in_raw"], d1)
                row["amount0_out_normalized"] = _format_normalized(row["amount0_out_raw"], d0)
                row["amount1_out_normalized"] = _format_normalized(row["amount1_out_raw"], d1)

    available = sum(1 for item in metadata.values() if item["status"] == "available")
    partial = sum(1 for item in metadata.values() if item["status"] == "partial")
    return {
        "inspected_pool_count": len(selected),
        "available_pool_count": available,
        "partial_pool_count": partial,
        "unavailable_pool_count": len(selected) - available - partial,
        "metadata_truncated": len(pools) > max_pools,
        "block_tag": block_tag,
        "max_pools": max_pools,
        "v4_singleton_event_count": sum(1 for row in rows if row.get("event_shape") == "Uniswap-V4-compatible"),
        "coverage_note": "V2/V3 pool token addresses and ERC-20 decimals were queried at the transaction block where supported. Balancer V2 emits tokenIn/tokenOut directly from the Vault event; no Vault pool getters or token decimals are queried. V4 singleton PoolManager events expose an opaque pool ID; currency resolution is not implemented in this decoder. Metadata is optional and may be unavailable for non-standard pools or non-archive RPC providers. Normalized amounts are shown only when both token decimals are valid; raw amounts remain authoritative. No token symbols, prices or USD values are inferred.",
    }


V4_MODIFY_LIQUIDITY_TOPIC = "0xf208f4912782fd25c7f114ca3723a2d5dd6f3bcc3ac8db5af63baa85f711d5ec"


def decode_v4_liquidity_logs(logs, max_logs=500, max_items=250):
    """Decode Uniswap V4 PoolManager ModifyLiquidity receipt events only.

    liquidityDelta is a liquidity-unit delta, not a token amount or USD value.
    The event's sender is not assumed to be the beneficial position owner.
    """
    logs = logs if isinstance(logs, list) else []
    rows, malformed = [], 0
    scanned = 0
    truncated = len(logs) > max_logs

    for log in logs[:max_logs]:
        scanned += 1
        if not isinstance(log, dict):
            continue
        topics = log.get("topics")
        if not isinstance(topics, list) or not topics or not isinstance(topics[0], str):
            continue
        if topics[0].lower() != V4_MODIFY_LIQUIDITY_TOPIC:
            continue
        manager = log.get("address")
        words = _words(log.get("data"), 4)
        if not isinstance(manager, str) or not ADDRESS_RE.fullmatch(manager) or len(topics) != 3 or words is None:
            malformed += 1
            continue
        pool_id = topics[1].lower() if isinstance(topics[1], str) and topics[1].startswith("0x") and WORD_RE.fullmatch(topics[1][2:]) else None
        sender = _address(topics[2])
        if not pool_id or not sender:
            malformed += 1
            continue
        try:
            tick_lower = _signed(words[0], 24)
            tick_upper = _signed(words[1], 24)
            liquidity_delta = _signed(words[2], 256)
            if tick_lower >= tick_upper:
                raise ValueError("tick range must be increasing")
        except ValueError:
            malformed += 1
            continue
        salt = "0x" + format(words[3], "064x")
        if len(rows) >= max_items:
            truncated = True
            break
        rows.append({
            "event_type": "ModifyLiquidity",
            "event_shape": "Uniswap-V4-compatible",
            "pool_manager": manager.lower(),
            "pool_id": pool_id,
            "sender": sender,
            "tick_lower": tick_lower,
            "tick_upper": tick_upper,
            "liquidity_delta_raw": str(liquidity_delta),
            "liquidity_action": "added" if liquidity_delta > 0 else ("removed" if liquidity_delta < 0 else "zero_delta"),
            "salt": salt,
            "log_index": _index(log),
            "tx_hash": log.get("transactionHash"),
            "block_number": int(log["blockNumber"], 16) if isinstance(log.get("blockNumber"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log["blockNumber"]) else None,
        })

    return {
        "liquidity_events": rows,
        "summary": {
            "modify_liquidity_event_count": len(rows),
            "liquidity_added_count": sum(1 for row in rows if row["liquidity_action"] == "added"),
            "liquidity_removed_count": sum(1 for row in rows if row["liquidity_action"] == "removed"),
            "zero_delta_count": sum(1 for row in rows if row["liquidity_action"] == "zero_delta"),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "truncated": truncated,
            "coverage_note": "Only Uniswap V4-compatible PoolManager ModifyLiquidity events are decoded. The sender is not necessarily the beneficial position owner; liquidityDelta is not a token amount, current position balance, or valuation. Pool IDs remain opaque.",
        },
    }


V4_INITIALIZE_TOPIC = "0xdd466e674ea557f56295e2d0218a125ea4b4f0f6f3307b95f85e6110838d6438"


def decode_v4_pool_initializations(logs, max_logs=500, max_items=250):
    """Decode Uniswap V4 PoolManager Initialize events.

    Currency addresses, fee, tick spacing and hook address are emitted by the
    event. A zero currency address denotes native currency, not an ERC-20.
    """
    logs = logs if isinstance(logs, list) else []
    rows, malformed = [], 0
    scanned = 0
    truncated = len(logs) > max_logs

    for log in logs[:max_logs]:
        scanned += 1
        if not isinstance(log, dict):
            continue
        topics = log.get("topics")
        if not isinstance(topics, list) or not topics or not isinstance(topics[0], str):
            continue
        if topics[0].lower() != V4_INITIALIZE_TOPIC:
            continue
        manager = log.get("address")
        words = _words(log.get("data"), 5)
        if not isinstance(manager, str) or not ADDRESS_RE.fullmatch(manager) or len(topics) != 4 or words is None:
            malformed += 1
            continue
        pool_id = topics[1].lower() if isinstance(topics[1], str) and topics[1].startswith("0x") and WORD_RE.fullmatch(topics[1][2:]) else None
        currency0, currency1 = _address(topics[2]), _address(topics[3])
        hooks = _address("0x" + format(words[2], "064x"))
        if not pool_id or not currency0 or not currency1 or not hooks:
            malformed += 1
            continue
        try:
            fee = words[0]
            tick_spacing = _signed(words[1], 24)
            sqrt_price_x96 = words[3]
            tick = _signed(words[4], 24)
            if fee >= 2 ** 24 or not 1 <= tick_spacing <= 32767 or not 0 < sqrt_price_x96 < 2 ** 160:
                raise ValueError("pool initialization ABI value out of range")
            if not -887272 <= tick <= 887272:
                raise ValueError("initial tick out of range")
            if int(currency0[2:], 16) >= int(currency1[2:], 16):
                raise ValueError("V4 currencies must be sorted")
        except ValueError:
            malformed += 1
            continue
        if len(rows) >= max_items:
            truncated = True
            break
        rows.append({
            "event_type": "Initialize",
            "event_shape": "Uniswap-V4-compatible",
            "pool_manager": manager.lower(),
            "pool_id": pool_id,
            "currency0": currency0,
            "currency1": currency1,
            "fee_raw": str(fee),
            "tick_spacing": tick_spacing,
            "hooks": hooks,
            "sqrt_price_x96_raw": str(sqrt_price_x96),
            "tick": tick,
            "log_index": _index(log),
            "tx_hash": log.get("transactionHash"),
            "block_number": int(log["blockNumber"], 16) if isinstance(log.get("blockNumber"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log["blockNumber"]) else None,
        })

    return {
        "pool_initializations": rows,
        "summary": {
            "pool_initialization_count": len(rows),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "truncated": truncated,
            "coverage_note": "Only Uniswap V4-compatible PoolManager Initialize events are decoded. Currency addresses and hook address are event evidence; zero currency denotes native currency. Pool ID remains opaque; fee, initial sqrt price and tick are not a live quote or current pool state.",
        },
    }


def attach_v4_pool_initializations(swaps, pool_initializations, resolution_status="same_receipt_initialize_event"):
    """Attach currencies only when this same receipt contains the pool Initialize event."""
    rows = swaps if isinstance(swaps, list) else []
    initializations = pool_initializations if isinstance(pool_initializations, list) else []
    by_pool_id = {
        item.get("pool_id"): item for item in initializations
        if isinstance(item, dict) and isinstance(item.get("pool_id"), str)
    }
    linked = 0
    zero = "0x0000000000000000000000000000000000000000"
    for row in rows:
        if not isinstance(row, dict) or row.get("event_shape") != "Uniswap-V4-compatible":
            continue
        initialization = by_pool_id.get(row.get("pool_id"))
        if not initialization:
            continue
        currency0, currency1 = initialization.get("currency0"), initialization.get("currency1")
        if not isinstance(currency0, str) or not isinstance(currency1, str):
            continue
        row["currency0"] = currency0
        row["currency1"] = currency1
        row["token0_address"] = currency0
        row["token1_address"] = currency1
        row["token0_is_native"] = currency0.lower() == zero
        row["token1_is_native"] = currency1.lower() == zero
        row["currency_resolution_status"] = resolution_status
        linked += 1
    return linked


BALANCER_V2_POOL_BALANCE_CHANGED_TOPIC = "0xe5ce249087ce04f05a957192435400fd97868dba0e6a4b4c049abf8af80dae78"


def _decode_three_dynamic_arrays(data):
    if not isinstance(data, str) or not data.startswith("0x"):
        return None
    raw = data[2:]
    if len(raw) % 64 or not re.fullmatch(r"[0-9a-fA-F]*", raw):
        return None
    data_bytes = len(raw) // 2
    if data_bytes < 96:
        return None
    head = [int(raw[i * 64:(i + 1) * 64], 16) for i in range(3)]
    ranges, arrays = [], []
    for offset in head:
        if offset < 96 or offset % 32 or offset + 32 > data_bytes:
            return None
        length = int(raw[offset * 2:(offset + 32) * 2], 16)
        end = offset + 32 + length * 32
        if end > data_bytes:
            return None
        ranges.append((offset, end))
        start_word = (offset + 32) // 32
        arrays.append([
            int(raw[(start_word + i) * 64:(start_word + i + 1) * 64], 16)
            for i in range(length)
        ])
    ordered = sorted(ranges)
    if any(ordered[i][1] > ordered[i + 1][0] for i in range(len(ordered) - 1)):
        return None
    if len({len(values) for values in arrays}) != 1:
        return None
    return arrays


def decode_balancer_v2_pool_balance_changed_logs(logs, max_logs=500, max_items=500, max_items_per_event=100):
    """Decode Balancer V2 Vault PoolBalanceChanged dynamic-array event evidence."""
    logs = logs if isinstance(logs, list) else []
    rows, malformed, event_count = [], 0, 0
    scanned = 0
    truncated = len(logs) > max_logs
    zero = "0x0000000000000000000000000000000000000000"

    for log in logs[:max_logs]:
        scanned += 1
        if not isinstance(log, dict):
            continue
        topics = log.get("topics")
        if not isinstance(topics, list) or not topics or not isinstance(topics[0], str):
            continue
        if topics[0].lower() != BALANCER_V2_POOL_BALANCE_CHANGED_TOPIC:
            continue
        vault = log.get("address")
        pool_id = topics[1].lower() if len(topics) == 3 and isinstance(topics[1], str) and topics[1].startswith("0x") and WORD_RE.fullmatch(topics[1][2:]) else None
        liquidity_provider = _address(topics[2]) if len(topics) == 3 else None
        arrays = _decode_three_dynamic_arrays(log.get("data"))
        if not isinstance(vault, str) or not ADDRESS_RE.fullmatch(vault) or not pool_id or not liquidity_provider or arrays is None:
            malformed += 1
            continue
        token_words, delta_words, fee_words = arrays
        if any(value >= 2 ** 160 for value in token_words):
            malformed += 1
            continue
        event_count += 1
        count = len(token_words)
        emit_count = min(count, max_items_per_event)
        if count > max_items_per_event:
            truncated = True
        for index in range(emit_count):
            if len(rows) >= max_items:
                truncated = True
                break
            token = "0x" + format(token_words[index], "040x")
            delta = _signed(delta_words[index], 256)
            rows.append({
                "event_type": "PoolBalanceChanged",
                "event_shape": "Balancer-V2-compatible",
                "vault": vault.lower(),
                "pool_id": pool_id,
                "liquidity_provider": liquidity_provider,
                "token_address": token,
                "token_is_native": token == zero,
                "delta_raw": str(delta),
                "protocol_fee_raw": str(fee_words[index]),
                "delta_direction": "positive_delta" if delta > 0 else ("negative_delta" if delta < 0 else "zero_delta"),
                "vault_flow": "into_vault" if delta > 0 else ("out_of_vault" if delta < 0 else "no_delta"),
                "token_index": index,
                "log_index": _index(log),
                "tx_hash": log.get("transactionHash"),
                "block_number": int(log["blockNumber"], 16) if isinstance(log.get("blockNumber"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log["blockNumber"]) else None,
            })
        if len(rows) >= max_items:
            truncated = truncated or count > emit_count
            break

    return {
        "liquidity_events": rows,
        "summary": {
            "pool_balance_changed_event_count": event_count,
            "decoded_token_delta_count": len(rows),
            "positive_delta_count": sum(1 for row in rows if row["delta_direction"] == "positive_delta"),
            "negative_delta_count": sum(1 for row in rows if row["delta_direction"] == "negative_delta"),
            "zero_delta_count": sum(1 for row in rows if row["delta_direction"] == "zero_delta"),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "per_event_item_limit": max_items_per_event,
            "truncated": truncated,
            "coverage_note": "Balancer V2 Vault PoolBalanceChanged events expose the liquidityProvider, token addresses, signed Vault balance deltas and protocol fee amounts. Positive deltas are tokens moving into the Vault; negative deltas move out. The liquidityProvider field is not proof of beneficial ownership; amounts are raw token units, not valuation.",
        },
    }
