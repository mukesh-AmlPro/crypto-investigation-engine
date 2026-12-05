"""Strict ERC-4626-compatible vault deposit/withdraw receipt event decoder.

A matching event ABI is evidence, not proof that the emitting contract is a
verified ERC-4626 vault. Asset and share quantities remain separate raw units.
"""
import re
from decimal import Decimal

DEPOSIT_TOPIC = "0xdcbc1c05240f31ff3ad067ef1ee35ce4997762752e3a095284754544f4c709d7"
WITHDRAW_TOPIC = "0xfbde797d201c681b91056529119e0b02407c7bb96a4a2c75c01fc9667232c8db"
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


def decode_erc4626_vault_logs(logs, max_logs=500, max_items=250):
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
        if topic0 not in (DEPOSIT_TOPIC, WITHDRAW_TOPIC):
            continue
        contract = log.get("address")
        data = log.get("data")
        if not isinstance(contract, str) or not ADDRESS_RE.fullmatch(contract):
            malformed += 1
            continue
        if not isinstance(data, str) or not data.startswith("0x") or len(data) != 130 or not WORD_RE.fullmatch(data[2:66]) or not WORD_RE.fullmatch(data[66:130]):
            malformed += 1
            continue
        assets_raw, shares_raw = int(data[2:66], 16), int(data[66:130], 16)

        if topic0 == DEPOSIT_TOPIC:
            if len(topics) != 3:
                malformed += 1
                continue
            sender, owner = _topic_address(topics[1]), _topic_address(topics[2])
            if not sender or not owner:
                malformed += 1
                continue
            row = {
                "event_type": "Deposit",
                "flow_type": "deposit",
                "sender": sender,
                "owner": owner,
                "receiver": owner,
                "from_address": sender,
                "to_address": owner,
            }
        else:
            if len(topics) != 4:
                malformed += 1
                continue
            sender, receiver, owner = (_topic_address(topics[i]) for i in (1, 2, 3))
            if not sender or not receiver or not owner:
                malformed += 1
                continue
            row = {
                "event_type": "Withdraw",
                "flow_type": "withdraw",
                "sender": sender,
                "receiver": receiver,
                "owner": owner,
                "from_address": owner,
                "to_address": receiver,
            }

        row.update({
            "event_shape": "ERC-4626-compatible",
            "vault_contract": contract.lower(),
            "assets_raw": str(assets_raw),
            "shares_raw": str(shares_raw),
            "log_index": _log_index(log),
            "tx_hash": log.get("transactionHash"),
            "block_number": int(log["blockNumber"], 16)
                if isinstance(log.get("blockNumber"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log["blockNumber"]) else None,
            "interpretation": "Standard ERC-4626-compatible event shape; contract identity is not verified and asset/share raw units are not interchangeable.",
        })
        if len(rows) >= max_items:
            truncated = True
            break
        rows.append(row)

    return {
        "events": rows,
        "summary": {
            "deposit_count": sum(1 for row in rows if row["flow_type"] == "deposit"),
            "withdraw_count": sum(1 for row in rows if row["flow_type"] == "withdraw"),
            "event_count": len(rows),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "truncated": truncated,
            "coverage_note": "Decoded canonical ERC-4626 Deposit and Withdraw event ABI shapes only. This does not verify vault identity, underlying asset metadata, share decimals, current holdings, yield, or value; raw assets and shares remain separate quantities.",
        },
    }



def _format_normalized(raw_value, decimals):
    value = Decimal(raw_value).scaleb(-decimals)
    return "0" if value == 0 else format(value.normalize(), "f")


async def enrich_erc4626_vault_events(events, rpc, block_tag, max_vaults=5):
    """Resolve vault asset/share decimals at the transaction block, bounded by unique vault count."""
    rows = events if isinstance(events, list) else []
    vaults = list(dict.fromkeys(row.get("vault_contract") for row in rows if row.get("vault_contract")))
    selected = vaults[:max_vaults]
    metadata, decimals_cache = {}, {}

    async def eth_call(address, selector):
        value = await rpc("eth_call", [{"to": address, "data": selector}, block_tag], cache=True)
        if not isinstance(value, str) or not value.startswith("0x") or len(value) != 66 or not WORD_RE.fullmatch(value[2:]):
            return None
        return int(value, 16)

    async def token_decimals(token):
        if token not in decimals_cache:
            try:
                value = await eth_call(token, "0x313ce567")
                decimals_cache[token] = value if value is not None and value <= 255 else None
            except Exception:
                decimals_cache[token] = None
        return decimals_cache[token]

    for vault in selected:
        entry = {"asset_address": None, "asset_decimals": None, "share_decimals": None, "status": "unavailable"}
        try:
            asset_word = await eth_call(vault, "0x38d52e0f")
            if asset_word is not None and 0 < asset_word < 2 ** 160:
                asset_address = "0x" + format(asset_word, "040x")
                entry["asset_address"] = asset_address
                entry["asset_decimals"] = await token_decimals(asset_address)
                entry["share_decimals"] = await token_decimals(vault)
            if entry["asset_decimals"] is not None and entry["share_decimals"] is not None:
                entry["status"] = "available"
            elif entry["asset_address"] or entry["share_decimals"] is not None:
                entry["status"] = "partial"
        except Exception:
            pass
        metadata[vault] = entry

    for row in rows:
        if not isinstance(row, dict):
            continue
        entry = metadata.get(row.get("vault_contract"))
        if entry is None:
            row.update({
                "asset_address": None, "asset_decimals": None, "share_decimals": None,
                "assets_normalized": None, "shares_normalized": None,
                "metadata_status": "not_inspected_limit",
            })
            continue
        row.update({
            "asset_address": entry["asset_address"],
            "asset_decimals": entry["asset_decimals"],
            "share_decimals": entry["share_decimals"],
            "assets_normalized": _format_normalized(row["assets_raw"], entry["asset_decimals"]) if entry["asset_decimals"] is not None else None,
            "shares_normalized": _format_normalized(row["shares_raw"], entry["share_decimals"]) if entry["share_decimals"] is not None else None,
            "metadata_status": entry["status"],
        })

    available = sum(1 for item in metadata.values() if item["status"] == "available")
    partial = sum(1 for item in metadata.values() if item["status"] == "partial")
    unavailable = sum(1 for item in metadata.values() if item["status"] == "unavailable")
    return {
        "inspected_vault_count": len(selected),
        "available_vault_count": available,
        "partial_vault_count": partial,
        "unavailable_vault_count": unavailable,
        "metadata_truncated": len(vaults) > max_vaults,
        "block_tag": block_tag,
        "max_vaults": max_vaults,
        "coverage_note": "Vault asset() and asset/share decimals were queried at the transaction block. Raw asset and share amounts are always retained; normalization is shown only when the corresponding decimals were returned and validated.",
    }
