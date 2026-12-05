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
AAVE_TOPICS = {SUPPLY_TOPIC: "Supply", WITHDRAW_TOPIC: "Withdraw", BORROW_TOPIC: "Borrow",
               REPAY_TOPIC: "Repay", LIQUIDATION_TOPIC: "LiquidationCall"}
COMPOUND_TOPICS = {
    "0xd1cf3d156d5f8f0d50f6c122ed609cec09d35c9b9fb3fff6ea0959134dae424e": "CompoundSupply",
    "0x9b1bfa7fa9ee420a16e124f794c35ac9f90472acc99140eb2f6447c714cad8eb": "CompoundWithdraw",
    "0xfa56f7b24f17183d81894d3ac2ee654e3c26388d17a28dbd9549b8114304e1f4": "CompoundSupplyCollateral",
    "0xd6d480d5b3068db003533b170d67561494d72e3bf9fa40a266471351ebba9e16": "CompoundWithdrawCollateral",
    "0x1547a878dc89ad3c367b6338b4be6a65a5dd74fb77ae044da1e8747ef1f4f62f": "CompoundAbsorbDebt",
    "0x9850ab1af75177e4a9201c65a2cf7976d5d28e40ef63494b44366f86b2f9412e": "CompoundAbsorbCollateral",
}
TOPICS = {**AAVE_TOPICS, **COMPOUND_TOPICS}
COMPOUND_BASE_TOKEN_SELECTOR = "0xc55dae63"  # keccak256("baseToken()")[:4]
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
    """Decode Aave V3 and Compound V3-compatible receipt event ABI shapes."""
    logs = logs if isinstance(logs, list) else []
    rows, malformed = [], 0
    scanned = min(len(logs), max_logs)
    truncated = len(logs) > max_logs

    aave_word_counts = {"Supply": 2, "Withdraw": 1, "Borrow": 4, "Repay": 2, "LiquidationCall": 4}
    compound_word_counts = {
        "CompoundSupply": 1, "CompoundWithdraw": 1,
        "CompoundSupplyCollateral": 1, "CompoundWithdrawCollateral": 1,
        "CompoundAbsorbDebt": 2, "CompoundAbsorbCollateral": 2,
    }
    compound_topic_counts = {
        "CompoundSupply": 3, "CompoundWithdraw": 3,
        "CompoundSupplyCollateral": 4, "CompoundWithdrawCollateral": 4,
        "CompoundAbsorbDebt": 3, "CompoundAbsorbCollateral": 4,
    }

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

        is_compound = event_type in COMPOUND_TOPICS.values()
        expected_words = (compound_word_counts if is_compound else aave_word_counts)[event_type]
        expected_topics = compound_topic_counts[event_type] if is_compound else 4
        words = _data_words(log.get("data"), expected_words)
        if len(topics) != expected_topics or words is None:
            malformed += 1
            continue
        indexed = [_topic_address(topics[i]) for i in range(1, expected_topics)]
        if any(address is None for address in indexed):
            malformed += 1
            continue

        row = {
            "event_type": event_type,
            "event_shape": "Compound-V3-compatible" if is_compound else "Aave-V3-compatible",
            "pool_contract": contract.lower(),
            "log_index": _log_index(log),
            "tx_hash": log.get("transactionHash"),
            "block_number": int(log["blockNumber"], 16) if isinstance(log.get("blockNumber"), str) and re.fullmatch(r"0x[0-9a-fA-F]+", log["blockNumber"]) else None,
        }
        if is_compound:
            if event_type in ("CompoundSupply", "CompoundWithdraw"):
                row.update({
                    "from_address": indexed[0], "to_address": indexed[1],
                    "amount_raw": str(words[0]),
                    "asset_metadata_status": "not_emitted_by_event",
                })
            elif event_type in ("CompoundSupplyCollateral", "CompoundWithdrawCollateral"):
                row.update({
                    "from_address": indexed[0], "to_address": indexed[1], "asset_address": indexed[2],
                    "amount_raw": str(words[0]),
                })
            elif event_type == "CompoundAbsorbDebt":
                row.update({
                    "absorber": indexed[0], "borrower": indexed[1],
                    "base_paid_out_raw": str(words[0]), "reported_value_raw": str(words[1]),
                    "asset_metadata_status": "not_emitted_by_event",
                })
            else:
                row.update({
                    "absorber": indexed[0], "borrower": indexed[1], "asset_address": indexed[2],
                    "collateral_absorbed_raw": str(words[0]), "reported_value_raw": str(words[1]),
                })
        elif event_type == "Supply":
            user, amount = _data_address(words[0]), words[1]
            referral = int(topics[3], 16)
            if user is None or referral > 65535:
                malformed += 1
                continue
            row.update({"reserve_address": indexed[0], "user": user, "on_behalf_of": indexed[1],
                        "amount_raw": str(amount), "referral_code": referral})
        elif event_type == "Withdraw":
            amount = words[0]
            row.update({"reserve_address": indexed[0], "user": indexed[1], "recipient": indexed[2], "amount_raw": str(amount)})
        elif event_type == "Borrow":
            user, amount, mode, rate = _data_address(words[0]), words[1], words[2], words[3]
            referral = int(topics[3], 16)
            if user is None or mode > 255 or referral > 65535:
                malformed += 1
                continue
            row.update({"reserve_address": indexed[0], "user": user, "on_behalf_of": indexed[1], "amount_raw": str(amount),
                        "interest_rate_mode": mode, "interest_rate_mode_label": {1: "stable", 2: "variable"}.get(mode, "unknown"),
                        "borrow_rate_ray_raw": str(rate), "referral_code": referral})
        elif event_type == "Repay":
            amount, use_a_tokens = words
            if use_a_tokens not in (0, 1):
                malformed += 1
                continue
            row.update({"reserve_address": indexed[0], "user": indexed[1], "repayer": indexed[2],
                        "amount_raw": str(amount), "use_a_tokens": bool(use_a_tokens)})
        else:
            debt, collateral, liquidator_word, receive_a_token = words
            liquidator = _data_address(liquidator_word)
            if liquidator is None or receive_a_token not in (0, 1):
                malformed += 1
                continue
            row.update({"collateral_asset_address": indexed[0], "debt_asset_address": indexed[1], "user": indexed[2],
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
            "compound_event_count": sum(1 for x in rows if x["event_shape"] == "Compound-V3-compatible"),
            "compound_supply_count": sum(1 for x in rows if x["event_type"] == "CompoundSupply"),
            "compound_withdraw_count": sum(1 for x in rows if x["event_type"] == "CompoundWithdraw"),
            "compound_supply_collateral_count": sum(1 for x in rows if x["event_type"] == "CompoundSupplyCollateral"),
            "compound_withdraw_collateral_count": sum(1 for x in rows if x["event_type"] == "CompoundWithdrawCollateral"),
            "compound_absorb_debt_count": sum(1 for x in rows if x["event_type"] == "CompoundAbsorbDebt"),
            "compound_absorb_collateral_count": sum(1 for x in rows if x["event_type"] == "CompoundAbsorbCollateral"),
            "malformed_event_count": malformed,
            "scanned_log_count": scanned,
            "log_limit": max_logs,
            "item_limit": max_items,
            "truncated": truncated,
            "coverage_note": "Only canonical Aave V3 and Compound V3-compatible lending event ABI shapes are decoded. A matching signature does not authenticate the emitting contract as Aave or Compound. Amounts remain raw units; event-reported value fields are preserved as raw values and are not interpreted as USD.",
        },
    }


def _format_asset_amount(raw_value, decimals):
    value = Decimal(raw_value).scaleb(-decimals)
    return "0" if value == 0 else format(value.normalize(), "f")


async def enrich_lending_events(events, rpc, block_tag, max_assets=5):
    """Resolve reserve decimals at the transaction block, preserving raw units."""
    rows = events if isinstance(events, list) else []
    base_rows = [row for row in rows if row.get("event_type") in (
        "CompoundSupply", "CompoundWithdraw", "CompoundAbsorbDebt"
    )]
    base_pools = list(dict.fromkeys(row.get("pool_contract") for row in base_rows if row.get("pool_contract")))
    base_token_by_pool = {}

    async def call_word(address, selector):
        value = await rpc("eth_call", [{"to": address, "data": selector}, block_tag], cache=True)
        if not isinstance(value, str) or not value.startswith("0x") or len(value) != 66 or not WORD_RE.fullmatch(value[2:]):
            return None
        return int(value, 16)

    for pool in base_pools[:max_assets]:
        try:
            base_word = await call_word(pool, COMPOUND_BASE_TOKEN_SELECTOR)
            base_token_by_pool[pool] = (
                "0x" + format(base_word, "040x")
                if base_word is not None and 0 < base_word < 2 ** 160 else None
            )
        except Exception:
            base_token_by_pool[pool] = None

    for row in base_rows:
        pool = row.get("pool_contract")
        if pool not in base_token_by_pool:
            row["base_asset_resolution_status"] = "not_inspected_limit"
            row["asset_metadata_status"] = "base_asset_not_inspected_limit"
        elif base_token_by_pool[pool] is None:
            row["base_asset_resolution_status"] = "unavailable"
            row["asset_metadata_status"] = "base_asset_unavailable"
        else:
            row["base_asset_address"] = base_token_by_pool[pool]
            row["base_asset_resolution_status"] = "available"
            row["asset_metadata_status"] = None

    assets = []
    for row in rows:
        for key in ("reserve_address", "collateral_asset_address", "debt_asset_address", "asset_address", "base_asset_address"):
            address = row.get(key)
            if address and address not in assets:
                assets.append(address)
    selected = assets[:max_assets]
    decimals_by_asset = {}

    async def get_decimals(address):
        value = await call_word(address, "0x313ce567")
        if value is None:
            return None
        return value if value <= 255 else None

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
        elif row.get("base_asset_address"):
            asset = row["base_asset_address"]
            if asset not in decimals_by_asset:
                row["asset_metadata_status"] = "not_inspected_limit"
            else:
                decimals = decimals_by_asset[asset]
                row["base_asset_decimals"] = decimals
                row["asset_metadata_status"] = "available" if decimals is not None else "unavailable"
                raw_amount = row.get("amount_raw") or row.get("base_paid_out_raw")
                if decimals is not None and raw_amount is not None:
                    normalized = _format_asset_amount(raw_amount, decimals)
                    if row.get("base_paid_out_raw") is not None:
                        row["base_paid_out_normalized"] = normalized
                    else:
                        row["amount_normalized"] = normalized
        elif row.get("asset_address"):
            asset = row["asset_address"]
            if asset not in decimals_by_asset:
                row["asset_metadata_status"] = "not_inspected_limit"
            else:
                decimals = decimals_by_asset[asset]
                row["asset_decimals"] = decimals
                row["asset_metadata_status"] = "available" if decimals is not None else "unavailable"
                raw_amount = row.get("amount_raw") or row.get("collateral_absorbed_raw")
                if decimals is not None and raw_amount is not None:
                    row["amount_normalized"] = _format_asset_amount(raw_amount, decimals)
                    if row.get("collateral_absorbed_raw") is not None:
                        row["collateral_absorbed_normalized"] = row["amount_normalized"]
        elif row.get("collateral_asset_address") and row.get("debt_asset_address"):
            collateral = row.get("collateral_asset_address")
            debt = row.get("debt_asset_address")
            collateral_inspected = collateral in decimals_by_asset
            debt_inspected = debt in decimals_by_asset
            collateral_decimals = decimals_by_asset.get(collateral)
            debt_decimals = decimals_by_asset.get(debt)
            row["collateral_decimals"] = collateral_decimals
            row["debt_decimals"] = debt_decimals
            if debt_decimals is not None:
                row["debt_to_cover_normalized"] = _format_asset_amount(row["debt_to_cover_raw"], debt_decimals)
            if collateral_decimals is not None:
                row["liquidated_collateral_normalized"] = _format_asset_amount(
                    row["liquidated_collateral_raw"], collateral_decimals
                )
            row["asset_metadata_status"] = (
                "available" if collateral_decimals is not None and debt_decimals is not None
                else "partial" if collateral_decimals is not None or debt_decimals is not None
                else "not_inspected_limit" if not collateral_inspected or not debt_inspected
                else "unavailable"
            )
        elif row.get("asset_metadata_status") is None:
            row["asset_metadata_status"] = "not_emitted_by_event"

    available = sum(1 for row in rows if row.get("asset_metadata_status") == "available")
    partial = sum(1 for row in rows if row.get("asset_metadata_status") == "partial")
    return {
        "inspected_asset_count": len(selected),
        "inspected_base_pool_count": min(len(base_pools), max_assets),
        "base_pool_resolution_unavailable_count": sum(1 for value in base_token_by_pool.values() if value is None),
        "base_pool_truncated": len(base_pools) > max_assets,
        "available_event_count": available,
        "partial_event_count": partial,
        "unavailable_event_count": sum(1 for row in rows if row.get("asset_metadata_status") == "unavailable"),
        "metadata_truncated": len(assets) > max_assets,
        "block_tag": block_tag,
        "max_assets": max_assets,
        "coverage_note": "Reserve, collateral and Compound base-token addresses/decimals were resolved at the transaction block where archive RPC state is available. Raw amounts remain authoritative; normalized amounts are displayed only with valid decimals. No symbols, prices, health factor or USD values are inferred.",
    }
