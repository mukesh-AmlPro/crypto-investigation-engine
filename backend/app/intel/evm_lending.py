"""Strict Aave V3-compatible lending receipt event decoder.

Event signatures are not protocol authentication: any contract can emit the
same topic. This module reports ABI-compatible event evidence only.
"""
import re
from decimal import Decimal

SUPPLY_TOPIC = "0x2b627736bca15cd5381dcf80b0bf11fd197d01a037c52b927a881a10fb73ba61"
WITHDRAW_TOPIC = "0x3115d1449a7b732c986cba18244e897a450f61e1bb8d589cd2e69e6c8924f9f7"
BORROW_TOPIC = "0xb3d084820fb1a9decffb176436bd02558d15fac9b0ddfed8c465bc7359d7dce0"
REPAY_TOPIC = "0xa534c8dbe71f871f9f3530e97a74601fea17b426cae02e1c5aee42c96c784051"
LIQUIDATION_TOPIC = "0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286"
TOPICS = {SUPPLY_TOPIC: "Supply", WITHDRAW_TOPIC: "Withdraw", BORROW_TOPIC: "Borrow",
          REPAY_TOPIC: "Repay", LIQUIDATION_TOPIC: "LiquidationCall"}
WORD_RE = re.compile(r"^[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


def _topic_address(value):
    if not isinstance(value, str) or not value.startswith("0x") or not WORD_RE.fullmatch(value[2:]):
        return None
    if value[2:26] != "0" * 24:
        return None
    return "0x" + value[-40:].lower()


def _data_words(data, count):
    if not isinstance(data, str) or not data.startswith("0x"):
        return None
    raw = data[2:]
    if len(raw) != count * 64 or not re.fullmatch(r"[0-9a-fA-F]+", raw):
        return None
    return [int(raw[i:i + 64], 16) for i in range(0, len(raw), 64)]


def _data_address(value):
    if value >= 2 ** 160:
        return None
    return "0x" + format(value, "040x")


def _log_index(log):
    value = log.get("logIndex")
    if isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]+", value):
        return int(value, 16)
    if isinstance(value, int) and value >= 0:
        return value
    return None


def decode_aave_lending_logs(logs, max_logs=500, max_items=250):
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
        event_type = TOPICS.get(topics[0].lower())
        if event_type is None:
            continue
        contract = log.get("address")
        if not isinstance(contract, str) or not ADDRESS_RE.fullmatch(contract):
            malformed += 1
            continue

        expected_words = {"Supply": 2, "Withdraw": 1, "Borrow": 4, "Repay": 2, "LiquidationCall": 4}[event_type]
        words = _data_words(log.get("data"), expected_words)
        if len(topics) != 4 or words is None:
            malformed += 1
            continue
        a1, a2, a3 = (_topic_address(topics[i]) for i in (1, 2, 3))
        if not a1 or not a2 or not a3:
            malformed += 1
            continue

        row = {"event_type": event_type, "event_shape": "Aave-V3-compatible",
               "pool_contract": contract.lower(), "log_index": _log_index(log)}
        if event_type == "Supply":
            user, amount = _data_address(words[0]), words[1]
            referral = int(topics[3], 16)
            if user is None or referral > 65535:
                malformed += 1
                continue
            row.update({"reserve_address": a1, "user": user, "on_behalf_of": a2,
                        "amount_raw": str(amount), "referral_code": referral})
        elif event_type == "Withdraw":
            amount = words[0]
            row.update({"reserve_address": a1, "user": a2, "recipient": a3, "amount_raw": str(amount)})
        elif event_type == "Borrow":
            user, amount, mode, rate = _data_address(words[0]), words[1], words[2], words[3]
            referral = int(topics[3], 16)
            if user is None or mode > 255 or referral > 65535:
                malformed += 1
                continue
            row.update({"reserve_address": a1, "user": user, "on_behalf_of": a2, "amount_raw": str(amount),
                        "interest_rate_mode": mode, "interest_rate_mode_label": {1: "stable", 2: "variable"}.get(mode, "unknown"),
                        "borrow_rate_ray_raw": str(rate), "referral_code": referral})
        elif event_type == "Repay":
            amount, use_a_tokens = words
            if use_a_tokens not in (0, 1):
                malformed += 1
                continue
            row.update({"reserve_address": a1, "user": a2, "repayer": a3,
                        "amount_raw": str(amount), "use_a_tokens": bool(use_a_tokens)})
        else:
            debt, collateral, liquidator_word, receive_a_token = words
            liquidator = _data_address(liquidator_word)
            if liquidator is None or receive_a_token not in (0, 1):
                malformed += 1
                continue
            row.update({"collateral_asset_address": a1, "debt_asset_address": a2, "user": a3,
                        "debt_to_cover_raw": str(debt), "liquidated_collateral_raw": str(collateral),
                        "liquidator": liquidator, "receive_a_token": bool(receive_a_token)})
        if len(rows) >= max_items:
            truncated = True
            break
        rows.append(row)

    return {
        "events": rows,
        "summary": {
            "lending_event_count": len(rows),
            "supply_count": sum(1 for x in rows if x["event_type"] == "Supply"),
            "withdraw_count": sum(1 for x in rows if x["event_type"] == "Withdraw"),
            "borrow_count": sum(1 for x in rows if x["event_type"] == "Borrow"),
            "repay_count": sum(1 for x in rows if x["event_type"] == "Repay"),
            "liquidation_count": sum(1 for x in rows if x["event_type"] == "LiquidationCall"),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "truncated": truncated,
            "coverage_note": "Only canonical Aave V3-compatible Supply, Withdraw, Borrow, Repay and LiquidationCall event ABI shapes are decoded. A matching signature does not authenticate the emitting contract as Aave. Amounts remain raw units; reserve decimals and USD values are not inferred.",
        },
    }



def _format_asset_amount(raw_value, decimals):
    value = Decimal(raw_value).scaleb(-decimals)
    return "0" if value == 0 else format(value.normalize(), "f")


async def enrich_lending_events(events, rpc, block_tag, max_assets=5):
    """Resolve reserve decimals at the transaction block, preserving raw units."""
    rows = events if isinstance(events, list) else []
    assets = []
    for row in rows:
        for key in ("reserve_address", "collateral_asset_address", "debt_asset_address"):
            address = row.get(key)
            if address and address not in assets:
                assets.append(address)
    selected = assets[:max_assets]
    decimals_by_asset = {}

    async def get_decimals(address):
        value = await rpc("eth_call", [{"to": address, "data": "0x313ce567"}, block_tag], cache=True)
        if not isinstance(value, str) or not value.startswith("0x") or len(value) != 66 or not WORD_RE.fullmatch(value[2:]):
            return None
        decimals = int(value, 16)
        return decimals if decimals <= 255 else None

    for asset in selected:
        try:
            decimals_by_asset[asset] = await get_decimals(asset)
        except Exception:
            decimals_by_asset[asset] = None

    for row in rows:
        reserve = row.get("reserve_address")
        if reserve:
            if reserve not in decimals_by_asset:
                row["asset_metadata_status"] = "not_inspected_limit"
            else:
                decimals = decimals_by_asset[reserve]
                row["reserve_decimals"] = decimals
                row["asset_metadata_status"] = "available" if decimals is not None else "unavailable"
                if decimals is not None and row.get("amount_raw") is not None:
                    row["amount_normalized"] = _format_asset_amount(row["amount_raw"], decimals)
        else:
            collateral = row.get("collateral_asset_address")
            debt = row.get("debt_asset_address")
            if collateral not in decimals_by_asset or debt not in decimals_by_asset:
                row["asset_metadata_status"] = "not_inspected_limit"
            else:
                collateral_decimals = decimals_by_asset[collateral]
                debt_decimals = decimals_by_asset[debt]
                row["collateral_decimals"] = collateral_decimals
                row["debt_decimals"] = debt_decimals
                row["asset_metadata_status"] = (
                    "available" if collateral_decimals is not None and debt_decimals is not None
                    else "partial" if collateral_decimals is not None or debt_decimals is not None
                    else "unavailable"
                )
                if debt_decimals is not None:
                    row["debt_to_cover_normalized"] = _format_asset_amount(row["debt_to_cover_raw"], debt_decimals)
                if collateral_decimals is not None:
                    row["liquidated_collateral_normalized"] = _format_asset_amount(
                        row["liquidated_collateral_raw"], collateral_decimals
                    )

    available = sum(1 for row in rows if row.get("asset_metadata_status") == "available")
    partial = sum(1 for row in rows if row.get("asset_metadata_status") == "partial")
    return {
        "inspected_asset_count": len(selected),
        "available_event_count": available,
        "partial_event_count": partial,
        "unavailable_event_count": sum(1 for row in rows if row.get("asset_metadata_status") == "unavailable"),
        "metadata_truncated": len(assets) > max_assets,
        "block_tag": block_tag,
        "max_assets": max_assets,
        "coverage_note": "Reserve token decimals were queried at the transaction block where archive RPC state is available. Raw amounts remain authoritative; normalized amounts are displayed only with valid decimals. No symbols, prices, health factor or USD values are inferred.",
    }
