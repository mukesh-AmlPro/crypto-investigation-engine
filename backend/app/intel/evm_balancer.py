"""Strict Balancer V2 Vault liquidity and asset-manager receipt evidence.

PoolBalanceChanged rows represent token deltas emitted by the Vault. Positive
deltas are deposits into the pool and negative deltas are withdrawals. They do
not establish LP share balances or beneficial ownership.
"""
import re

POOL_BALANCE_CHANGED_TOPIC = "0xe5ce249087ce04f05a957192435400fd97868dba0e6a4b4c049abf8af80dae78"
POOL_BALANCE_MANAGED_TOPIC = "0x6edcaf6241105b4c94c2efdbf3a6b12458eb3d07be3a0e81d24b13c44045fe7a"
WORD_RE = re.compile(r"^[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
ZERO_ADDRESS = "0x" + "0" * 40


def _address_topic(value):
    if not isinstance(value, str) or not value.startswith("0x") or not WORD_RE.fullmatch(value[2:]):
        return None
    if value[2:26] != "0" * 24:
        return None
    return "0x" + value[-40:].lower()


def _index(log):
    value = log.get("logIndex")
    if isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]+", value):
        return int(value, 16)
    if isinstance(value, int) and value >= 0:
        return value
    return None


def _signed(value):
    return value - (1 << 256) if value & (1 << 255) else value


def _decode_dynamic_array(payload, offset, kind, max_items, min_offset=96):
    if offset < min_offset or offset % 32 or offset + 32 > len(payload):
        return None
    count = int.from_bytes(payload[offset:offset + 32], "big")
    end = offset + 32 + count * 32
    if end > len(payload):
        return None
    kept = min(count, max_items)
    values = []
    for i in range(kept):
        word = int.from_bytes(payload[offset + 32 + i * 32:offset + 64 + i * 32], "big")
        if kind == "address":
            if word >= 1 << 160:
                return None
            values.append("0x" + format(word, "040x"))
        elif kind == "signed":
            values.append(_signed(word))
        else:
            values.append(word)
    return {"count": count, "end": end, "values": values}


def decode_balancer_v2_liquidity_logs(logs, max_logs=500, max_items=250, max_tokens_per_event=100):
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
        if topic0 not in (POOL_BALANCE_CHANGED_TOPIC, POOL_BALANCE_MANAGED_TOPIC):
            continue

        vault = log.get("address")
        if not isinstance(vault, str) or not ADDRESS_RE.fullmatch(vault):
            malformed += 1
            continue
        vault = vault.lower()

        if topic0 == POOL_BALANCE_MANAGED_TOPIC:
            if len(topics) != 4:
                malformed += 1
                continue
            pool_id = topics[1].lower() if isinstance(topics[1], str) and topics[1].startswith("0x") and WORD_RE.fullmatch(topics[1][2:]) else None
            manager, token = _address_topic(topics[2]), _address_topic(topics[3])
            data = log.get("data")
            if not pool_id or not manager or not token or not isinstance(data, str) or not data.startswith("0x") or len(data) != 130 or not WORD_RE.fullmatch(data[2:66]) or not WORD_RE.fullmatch(data[66:130]):
                malformed += 1
                continue
            cash_delta = _signed(int(data[2:66], 16))
            managed_delta = _signed(int(data[66:130], 16))
            if len(rows) >= max_items:
                truncated = True
                break
            rows.append({
                "event_type": "PoolBalanceManaged",
                "event_shape": "Balancer-V2-compatible",
                "vault": vault,
                "pool_id": pool_id,
                "asset_manager": manager,
                "token_address": token,
                "cash_delta_raw": str(cash_delta),
                "managed_delta_raw": str(managed_delta),
                "log_index": _index(log),
                "tx_hash": log.get("transactionHash"),
                "block_number": int(log["blockNumber"], 16) if isinstance(log.get("blockNumber"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log["blockNumber"]) else None,
            })
            continue

        if len(topics) != 3:
            malformed += 1
            continue
        pool_id = topics[1].lower() if isinstance(topics[1], str) and topics[1].startswith("0x") and WORD_RE.fullmatch(topics[1][2:]) else None
        provider = _address_topic(topics[2])
        data = log.get("data")
        if not pool_id or not provider or not isinstance(data, str) or not data.startswith("0x") or len(data) % 2:
            malformed += 1
            continue
        try:
            payload = bytes.fromhex(data[2:])
        except ValueError:
            malformed += 1
            continue
        if len(payload) < 96 or len(payload) > 32768:
            malformed += 1
            continue
        offsets = [int.from_bytes(payload[i:i + 32], "big") for i in (0, 32, 64)]
        tokens = _decode_dynamic_array(payload, offsets[0], "address", max_tokens_per_event)
        deltas = _decode_dynamic_array(payload, offsets[1], "signed", max_tokens_per_event)
        fees = _decode_dynamic_array(payload, offsets[2], "uint", max_tokens_per_event)
        ranges = [(offsets[0], tokens["end"]) if tokens else (0, 0),
                  (offsets[1], deltas["end"]) if deltas else (0, 0),
                  (offsets[2], fees["end"]) if fees else (0, 0)]
        ordered_ranges = sorted(ranges)
        overlap = any(ordered_ranges[i][1] > ordered_ranges[i + 1][0] for i in range(2))
        if (tokens is None or deltas is None or fees is None
                or tokens["count"] != deltas["count"] or tokens["count"] != fees["count"]
                or len(set(offsets)) != 3 or overlap):
            malformed += 1
            continue
        if tokens["count"] > max_tokens_per_event:
            truncated = True
        for token, delta, fee in zip(tokens["values"], deltas["values"], fees["values"]):
            if len(rows) >= max_items:
                truncated = True
                break
            rows.append({
                "event_type": "PoolBalanceChanged",
                "event_shape": "Balancer-V2-compatible",
                "vault": vault,
                "pool_id": pool_id,
                "liquidity_provider": provider,
                "token_address": token,
                "delta_raw": str(delta),
                "protocol_fee_raw": str(fee),
                "liquidity_action": "deposit" if delta > 0 else ("withdrawal" if delta < 0 else "no_delta"),
                "log_index": _index(log),
                "tx_hash": log.get("transactionHash"),
                "block_number": int(log["blockNumber"], 16) if isinstance(log.get("blockNumber"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log["blockNumber"]) else None,
            })
        if len(rows) >= max_items and tokens["count"] > len(tokens["values"]):
            truncated = True
            break

    return {
        "events": rows,
        "summary": {
            "pool_balance_changed_event_count": len({row["log_index"] for row in rows if row["event_type"] == "PoolBalanceChanged" and row["log_index"] is not None}),
            "pool_balance_changed_row_count": sum(1 for row in rows if row["event_type"] == "PoolBalanceChanged"),
            "pool_balance_managed_event_count": sum(1 for row in rows if row["event_type"] == "PoolBalanceManaged"),
            "deposit_row_count": sum(1 for row in rows if row.get("liquidity_action") == "deposit"),
            "withdrawal_row_count": sum(1 for row in rows if row.get("liquidity_action") == "withdrawal"),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "max_tokens_per_event": max_tokens_per_event,
            "truncated": truncated,
            "coverage_note": "Decoded Balancer V2 Vault PoolBalanceChanged and PoolBalanceManaged receipt events. Positive PoolBalanceChanged deltas are deposits and negative deltas are withdrawals. These events do not prove LP share balances or beneficial ownership; PoolBalanceManaged records asset-manager cash/managed balance changes, not user deposits. Raw units are retained and no valuation is inferred.",
        },
    }



POOL_REGISTERED_TOPIC = "0x3c13bc30b8e878c53fd2a36b679409c073afd75950be43d8858768e956fbc20e"
TOKENS_REGISTERED_TOPIC = "0xf5847d3f2197b16cdcd2098ec95d0905cd1abdaf415f07bb7cef2bba8ac5dec4"
TOKENS_DEREGISTERED_TOPIC = "0x7dcdc6d02ef40c7c1a7046a011b058bd7f988fa14e20a66344f9d4e60657d610"


def decode_balancer_v2_registry_logs(logs, max_logs=500, max_items=250, max_tokens_per_event=100):
    """Decode Balancer V2 Vault PoolRegistered and token registry events."""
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
        if topic0 not in (POOL_REGISTERED_TOPIC, TOKENS_REGISTERED_TOPIC, TOKENS_DEREGISTERED_TOPIC):
            continue
        vault = log.get("address")
        if not isinstance(vault, str) or not ADDRESS_RE.fullmatch(vault):
            malformed += 1
            continue
        if len(topics) < 2 or not isinstance(topics[1], str) or not topics[1].startswith("0x") or not WORD_RE.fullmatch(topics[1][2:]):
            malformed += 1
            continue
        pool_id = topics[1].lower()
        data = log.get("data")
        if not isinstance(data, str) or not data.startswith("0x") or len(data) % 2:
            malformed += 1
            continue
        try:
            payload = bytes.fromhex(data[2:])
        except ValueError:
            malformed += 1
            continue
        if len(payload) > 32768:
            malformed += 1
            continue

        if topic0 == POOL_REGISTERED_TOPIC:
            pool_address = _address_topic(topics[2]) if len(topics) == 3 else None
            if pool_address is None or len(payload) != 32:
                malformed += 1
                continue
            specialization = int.from_bytes(payload, "big")
            if specialization not in (0, 1, 2):
                malformed += 1
                continue
            row = {
                "event_type": "PoolRegistered",
                "vault": vault.lower(),
                "pool_id": pool_id,
                "pool_address": pool_address,
                "specialization": specialization,
            }
        elif topic0 == TOKENS_REGISTERED_TOPIC:
            if len(topics) != 2 or len(payload) < 64:
                malformed += 1
                continue
            offsets = [int.from_bytes(payload[0:32], "big"), int.from_bytes(payload[32:64], "big")]
            tokens = _decode_dynamic_array(payload, offsets[0], "address", max_tokens_per_event, min_offset=64)
            managers = _decode_dynamic_array(payload, offsets[1], "address", max_tokens_per_event, min_offset=64)
            ranges = [(offsets[0], tokens["end"]) if tokens else (0, 0),
                      (offsets[1], managers["end"]) if managers else (0, 0)]
            ordered = sorted(ranges)
            overlap = ordered[0][1] > ordered[1][0]
            if (tokens is None or managers is None or tokens["count"] != managers["count"]
                    or offsets[0] == offsets[1] or overlap):
                malformed += 1
                continue
            if tokens["count"] > max_tokens_per_event:
                truncated = True
            row = {
                "event_type": "TokensRegistered",
                "vault": vault.lower(),
                "pool_id": pool_id,
                "tokens": tokens["values"],
                "asset_managers": managers["values"],
                "token_count": tokens["count"],
            }
        else:
            if len(topics) != 2 or len(payload) < 32:
                malformed += 1
                continue
            offset = int.from_bytes(payload[0:32], "big")
            tokens = _decode_dynamic_array(payload, offset, "address", max_tokens_per_event, min_offset=32)
            if tokens is None:
                malformed += 1
                continue
            if tokens["count"] > max_tokens_per_event:
                truncated = True
            row = {
                "event_type": "TokensDeregistered",
                "vault": vault.lower(),
                "pool_id": pool_id,
                "tokens": tokens["values"],
                "token_count": tokens["count"],
            }

        row.update({
            "event_shape": "Balancer-V2-compatible",
            "log_index": _index(log),
            "tx_hash": log.get("transactionHash"),
            "block_number": int(log["blockNumber"], 16) if isinstance(log.get("blockNumber"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log["blockNumber"]) else None,
        })
        if len(rows) >= max_items:
            truncated = True
            break
        rows.append(row)

    return {
        "events": rows,
        "summary": {
            "pool_registered_count": sum(1 for row in rows if row["event_type"] == "PoolRegistered"),
            "tokens_registered_count": sum(1 for row in rows if row["event_type"] == "TokensRegistered"),
            "tokens_deregistered_count": sum(1 for row in rows if row["event_type"] == "TokensDeregistered"),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "max_tokens_per_event": max_tokens_per_event,
            "truncated": truncated,
            "coverage_note": "Decoded Balancer V2 Vault PoolRegistered, TokensRegistered and TokensDeregistered event layouts. Pool address and token registry are event evidence; event shape does not authenticate the Vault or pool. Token lists are bounded and may be truncated.",
        },
    }
