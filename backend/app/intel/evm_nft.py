"""Strict decoders for ERC-721 and ERC-1155 receipt transfer evidence.

Receipt events are contract-emitted evidence, not a complete ownership ledger.
"""
import re

TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ERC1155_SINGLE_TOPIC = "0xc3d58168c5ae7397731d063d5bbf3d657854427343f4c083240f7aacaa2d0f62"
ERC1155_BATCH_TOPIC = "0x4a39dc06d4c0dbc64b70af90fd698a233a518aa5d07e595d983b8c0526c8f7fb"
WORD_RE = re.compile(r"^[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
ZERO_ADDRESS = "0x" + "0" * 40


def _word(value):
    return int(value, 16)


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


def _batch_arrays(data, max_items):
    if not isinstance(data, str) or not data.startswith("0x") or len(data) % 2:
        return None
    raw = data[2:]
    if not raw or len(raw) % 64:
        return None
    try:
        payload = bytes.fromhex(raw)
    except ValueError:
        return None
    if len(payload) < 64:
        return None

    def read_array(offset):
        if offset < 64 or offset % 32 or offset + 32 > len(payload):
            return None
        count = int.from_bytes(payload[offset:offset + 32], "big")
        if offset + 32 + count * 32 > len(payload):
            return None
        kept = min(count, max_items)
        values = [int.from_bytes(payload[offset + 32 + i * 32:offset + 64 + i * 32], "big")
                  for i in range(kept)]
        return values, count > max_items, count

    ids_offset = int.from_bytes(payload[:32], "big")
    values_offset = int.from_bytes(payload[32:64], "big")
    ids_result = read_array(ids_offset)
    values_result = read_array(values_offset)
    if ids_result is None or values_result is None:
        return None
    ids, ids_truncated, ids_count = ids_result
    values, values_truncated, values_count = values_result
    if ids_count != values_count or ids_truncated != values_truncated:
        return None
    return ids, values, ids_truncated


def decode_nft_logs(logs, max_logs=500, max_batch_items=100, max_items=500):
    """Decode bounded ERC-721 and ERC-1155 transfer receipt events."""
    logs = logs if isinstance(logs, list) else []
    rows = []
    malformed = 0
    scanned = min(len(logs), max_logs)
    truncated = len(logs) > max_logs
    batch_truncated = False

    for log in logs[:max_logs]:
        if not isinstance(log, dict):
            continue
        topics = log.get("topics")
        if not isinstance(topics, list) or not topics or not isinstance(topics[0], str):
            continue
        topic0 = topics[0].lower()
        contract = log.get("address")
        if not isinstance(contract, str) or not ADDRESS_RE.fullmatch(contract):
            if topic0 in (TRANSFER_TOPIC, ERC1155_SINGLE_TOPIC, ERC1155_BATCH_TOPIC):
                malformed += 1
            continue
        contract = contract.lower()
        decoded = []

        if topic0 == TRANSFER_TOPIC:
            # Three topics is the standard ERC-20 shape; this decoder leaves it to token-flow.
            if len(topics) == 3:
                continue
            if len(topics) != 4 or log.get("data", "0x") not in ("0x", ""):
                malformed += 1
                continue
            sender, recipient = _topic_address(topics[1]), _topic_address(topics[2])
            token_word = topics[3]
            if not sender or not recipient or not isinstance(token_word, str) or not token_word.startswith("0x") or not WORD_RE.fullmatch(token_word[2:]):
                malformed += 1
                continue
            decoded.append({
                "token_standard": "ERC-721", "event_type": "Transfer",
                "from_address": sender, "to_address": recipient,
                "token_id": str(_word(token_word[2:])), "quantity_raw": "1",
                "operator": None,
            })

        elif topic0 == ERC1155_SINGLE_TOPIC:
            if len(topics) != 4 or not isinstance(log.get("data"), str):
                malformed += 1
                continue
            operator, sender, recipient = (_topic_address(topics[i]) for i in (1, 2, 3))
            data = log["data"]
            if (not operator or not sender or not recipient or not isinstance(data, str)
                    or not data.startswith("0x") or not WORD_RE.fullmatch(data[2:66])
                    or not WORD_RE.fullmatch(data[66:130]) or len(data) != 130):
                malformed += 1
                continue
            decoded.append({
                "token_standard": "ERC-1155", "event_type": "TransferSingle",
                "from_address": sender, "to_address": recipient, "operator": operator,
                "token_id": str(_word(data[2:66])), "quantity_raw": str(_word(data[66:130])),
            })

        elif topic0 == ERC1155_BATCH_TOPIC:
            if len(topics) != 4:
                malformed += 1
                continue
            operator, sender, recipient = (_topic_address(topics[i]) for i in (1, 2, 3))
            arrays = _batch_arrays(log.get("data"), max_batch_items)
            if not operator or not sender or not recipient or arrays is None:
                malformed += 1
                continue
            ids, quantities, was_batch_truncated = arrays
            batch_truncated = batch_truncated or was_batch_truncated
            decoded.extend({
                "token_standard": "ERC-1155", "event_type": "TransferBatch",
                "from_address": sender, "to_address": recipient, "operator": operator,
                "token_id": str(token_id), "quantity_raw": str(quantity), "batch_index": i,
            } for i, (token_id, quantity) in enumerate(zip(ids, quantities)))

        else:
            continue

        for item in decoded:
            if len(rows) >= max_items:
                truncated = True
                break
            block_number = log.get("blockNumber")
            if isinstance(block_number, str) and re.fullmatch(r"0x[0-9a-fA-F]+", block_number):
                block_number = int(block_number, 16)
            else:
                block_number = None
            item.update({
                "contract": contract,
                "log_index": _log_index(log),
                "tx_hash": log.get("transactionHash"),
                "block_number": block_number,
                "asset_type": "NFT" if item["token_standard"] == "ERC-721" else "MULTI_TOKEN",
            })
            rows.append(item)
        if len(rows) >= max_items:
            truncated = True
            break

    counts = {
        "erc721_transfer_count": sum(1 for row in rows if row["token_standard"] == "ERC-721"),
        "erc1155_transfer_count": sum(1 for row in rows if row["token_standard"] == "ERC-1155"),
        "unique_contract_count": len({row["contract"] for row in rows}),
        "malformed_event_count": malformed,
        "scanned_log_count": scanned,
        "log_limit": max_logs,
        "item_limit": max_items,
        "truncated": truncated or batch_truncated,
        "batch_item_limit": max_batch_items,
        "coverage_note": "Decoded standard ERC-721 Transfer and ERC-1155 TransferSingle/TransferBatch receipt events only. This is not a complete historical ownership or balance ledger; non-standard events and unscanned logs may be absent.",
    }
    return {"transfers": rows, "summary": counts}
