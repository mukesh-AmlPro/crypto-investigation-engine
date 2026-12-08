"""Unified, non-lossy index of EVM transaction evidence.

This is a presentation/index layer over the underlying typed records. It does
not add amounts together or treat protocol events as token transfers.
"""
import re


def _unique_addresses(*values):
    result = []
    seen = set()
    for value in values:
        if isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
            normalized = value.lower()
            if normalized not in seen:
                seen.add(normalized)
                result.append(normalized)
    return result


def _coverage(name, summary, count_key, event_count=None, source="transaction_receipt_logs"):
    summary = summary if isinstance(summary, dict) else {}
    count = event_count if event_count is not None else summary.get(count_key, 0)
    return {
        "section": name,
        "status": "events_decoded" if count else "no_decoded_events",
        "decoded_count": count,
        "malformed_event_count": summary.get("malformed_event_count", 0),
        "scanned_log_count": summary.get("scanned_log_count"),
        "log_limit": summary.get("log_limit"),
        "truncated": bool(summary.get("truncated", False)),
        "coverage_note": summary.get("coverage_note") or "No decoder-specific coverage note was supplied.",
        "source": source,
    }


def build_transaction_evidence(tx):
    """Build typed movement/protocol rows while preserving source distinctions."""
    tx = tx if isinstance(tx, dict) else {}
    movements = []
    protocol_events = []

    for index, item in enumerate(tx.get("transfers") or []):
        if not isinstance(item, dict):
            continue
        is_native = item.get("kind") != "token"
        movements.append({
            "row_type": "asset_movement",
            "movement_type": "native_value" if is_native else "erc20_transfer",
            "asset_standard": "native" if is_native else item.get("token_standard") or "ERC-20",
            "asset": item.get("asset"),
            "contract_address": item.get("contract"),
            "from_address": item.get("from_address"),
            "to_address": item.get("to_address"),
            "amount_display": item.get("amount"),
            "amount_raw": item.get("raw_amount"),
            "decimals": item.get("decimals"),
            "token_id": None,
            "quantity_raw": None,
            "event_index": item.get("log_index"),
            "evidence_source": "transaction_value" if is_native else "receipt_log",
            "source_index": index,
            "limitations": "Observed transaction value field." if is_native else "Decoded ERC-20 Transfer receipt event; token decimals may be unavailable.",
        })

    for index, item in enumerate(tx.get("nft_transfers") or []):
        if not isinstance(item, dict):
            continue
        movements.append({
            "row_type": "asset_movement",
            "movement_type": "nft_transfer" if item.get("token_standard") == "ERC-721" else "multi_token_transfer",
            "asset_standard": item.get("token_standard"),
            "asset": item.get("asset_type") or item.get("token_standard"),
            "contract_address": item.get("contract"),
            "from_address": item.get("from_address"),
            "to_address": item.get("to_address"),
            "amount_display": None,
            "amount_raw": None,
            "decimals": None,
            "token_id": item.get("token_id"),
            "quantity_raw": item.get("quantity_raw"),
            "event_index": item.get("log_index"),
            "evidence_source": "receipt_log",
            "source_index": index,
            "limitations": "Contract-emitted receipt event; not proof of beneficial ownership, authenticity or value.",
        })

    for index, item in enumerate(tx.get("token_approvals") or []):
        if isinstance(item, dict):
            protocol_events.append({
                "row_type": "permission_event",
                "event_type": item.get("event_type"),
                "event_shape": item.get("standard"),
                "contract_address": item.get("contract"),
                "participants": _unique_addresses(item.get("owner"), item.get("operator")),
                "from_address": item.get("owner"),
                "to_address": item.get("operator"),
                "state": item.get("state"),
                "raw_value": item.get("approved_value_raw"),
                "event_index": item.get("log_index"),
                "evidence_source": "receipt_log",
                "source_index": index,
                "limitations": item.get("interpretation") or "Historical approval event, not current allowance/operator state.",
            })

    for index, item in enumerate(tx.get("defi_swaps") or []):
        if isinstance(item, dict):
            protocol_events.append({
                "row_type": "protocol_event",
                "event_type": item.get("event_type", "Swap"),
                "event_shape": item.get("event_shape"),
                "contract_address": item.get("pool") or item.get("pool_manager"),
                "participants": _unique_addresses(
                    item.get("sender"), item.get("recipient"), item.get("pool"), item.get("pool_manager"),
                    item.get("token0_address") if not item.get("token0_is_native") else None,
                    item.get("token1_address") if not item.get("token1_is_native") else None,
                ),
                "from_address": item.get("sender"),
                "to_address": item.get("recipient") or item.get("pool_manager"),
                "pool_id": item.get("pool_id"),
                "currency0": item.get("currency0") or item.get("token0_address"),
                "currency1": item.get("currency1") or item.get("token1_address"),
                "state": None,
                "raw_value": None,
                "amounts_raw": {key: value for key, value in item.items() if key.endswith("_raw") and key.startswith("amount")},
                "token0_address": item.get("token0_address"),
                "token1_address": item.get("token1_address"),
                "event_index": item.get("log_index"),
                "evidence_source": "receipt_log",
                "source_index": index,
                "limitations": "ABI-compatible swap event; does not prove protocol identity or provide a complete transfer ledger.",
            })

    for index, item in enumerate(tx.get("defi_liquidity_events") or []):
        if isinstance(item, dict):
            protocol_events.append({
                "row_type": "protocol_event",
                "event_type": item.get("event_type", "ModifyLiquidity"),
                "event_shape": item.get("event_shape"),
                "contract_address": item.get("pool_manager"),
                "participants": _unique_addresses(item.get("sender"), item.get("pool_manager")),
                "from_address": item.get("sender"),
                "to_address": item.get("pool_manager"),
                "state": item.get("liquidity_action"),
                "raw_value": item.get("liquidity_delta_raw"),
                "pool_id": item.get("pool_id"),
                "tick_lower": item.get("tick_lower"),
                "tick_upper": item.get("tick_upper"),
                "liquidity_delta_raw": item.get("liquidity_delta_raw"),
                "liquidity_action": item.get("liquidity_action"),
                "salt": item.get("salt"),
                "event_index": item.get("log_index"),
                "evidence_source": "receipt_log",
                "source_index": index,
                "limitations": "V4-compatible liquidity modification event; sender is not assumed to be the position owner and liquidity delta is not a token amount or valuation.",
            })

    for index, item in enumerate(tx.get("defi_pool_initializations") or []):
        if isinstance(item, dict):
            protocol_events.append({
                "row_type": "protocol_event",
                "event_type": item.get("event_type", "Initialize"),
                "event_shape": item.get("event_shape"),
                "contract_address": item.get("pool_manager"),
                "participants": _unique_addresses(
                    item.get("pool_manager"),
                    item.get("currency0") if item.get("currency0") != "0x0000000000000000000000000000000000000000" else None,
                    item.get("currency1") if item.get("currency1") != "0x0000000000000000000000000000000000000000" else None,
                    item.get("hooks") if item.get("hooks") != "0x0000000000000000000000000000000000000000" else None,
                ),
                "pool_id": item.get("pool_id"),
                "currency0": item.get("currency0"),
                "currency1": item.get("currency1"),
                "state": "initialized",
                "raw_value": item.get("sqrt_price_x96_raw"),
                "fee_raw": item.get("fee_raw"),
                "tick_spacing": item.get("tick_spacing"),
                "hooks": item.get("hooks"),
                "sqrt_price_x96_raw": item.get("sqrt_price_x96_raw"),
                "tick": item.get("tick"),
                "event_index": item.get("log_index"),
                "evidence_source": "receipt_log",
                "source_index": index,
                "limitations": "V4-compatible pool initialization event; pool ID is opaque, zero currency address denotes native currency, and initial sqrt price is not a live quote.",
            })

    for index, item in enumerate(tx.get("lending_events") or []):
        if isinstance(item, dict):
            participants = _unique_addresses(
                item.get("user"), item.get("on_behalf_of"), item.get("recipient"), item.get("repayer"),
                item.get("liquidator"), item.get("borrower"), item.get("absorber"),
                item.get("from_address"), item.get("to_address"), item.get("pool_contract"),
            )
            protocol_events.append({
                "row_type": "protocol_event",
                "event_type": item.get("event_type"),
                "event_shape": item.get("event_shape"),
                "contract_address": item.get("pool_contract"),
                "participants": participants,
                "from_address": item.get("from_address") or item.get("user") or item.get("borrower"),
                "to_address": item.get("to_address") or item.get("recipient") or item.get("on_behalf_of"),
                "state": None,
                "raw_value": item.get("amount_raw") or item.get("collateral_absorbed_raw") or item.get("base_paid_out_raw"),
                "event_index": item.get("log_index"),
                "evidence_source": "receipt_log",
                "source_index": index,
                "limitations": "Protocol-compatible event evidence; no current debt, collateral balance or health factor inferred.",
            })

    for index, item in enumerate(tx.get("vault_events") or []):
        if isinstance(item, dict):
            participants = _unique_addresses(
                item.get("sender"), item.get("owner"), item.get("receiver"), item.get("vault_contract")
            )
            protocol_events.append({
                "row_type": "protocol_event",
                "event_type": "Vault" + str(item.get("event_type") or ""),
                "event_shape": item.get("event_shape"),
                "contract_address": item.get("vault_contract"),
                "participants": participants,
                "from_address": item.get("from_address"),
                "to_address": item.get("to_address"),
                "state": item.get("flow_type"),
                "raw_value": None,
                "amounts_raw": {"assets": item.get("assets_raw"), "shares": item.get("shares_raw")},
                "amounts_normalized": {"assets": item.get("assets_normalized"), "shares": item.get("shares_normalized")},
                "asset_address": item.get("asset_address"),
                "metadata_status": item.get("metadata_status"),
                "event_index": item.get("log_index"),
                "evidence_source": "receipt_log",
                "source_index": index,
                "limitations": item.get("interpretation") or "Raw ERC-4626-compatible vault event; no asset/share normalization or valuation.",
            })

    for index, item in enumerate(tx.get("bridge_messages") or []):
        if isinstance(item, dict):
            protocol_events.append({
                "row_type": "bridge_message_event",
                "event_type": "Hyperlane" + str(item.get("event_type") or "Message"),
                "event_shape": "Hyperlane Mailbox message-ID event",
                "contract_address": item.get("mailbox_contract"),
                "participants": _unique_addresses(item.get("mailbox_contract")),
                "from_address": None,
                "to_address": None,
                "state": "dispatched" if item.get("event_type") == "DispatchId" else "processed",
                "message_id": item.get("message_id"),
                "raw_value": None,
                "event_index": item.get("log_index"),
                "evidence_source": "receipt_log",
                "source_index": index,
                "limitations": "Exact Hyperlane message-ID event; emitting contract identity still requires independently sourced bridge labels.",
            })

    for index, item in enumerate(tx.get("balancer_liquidity_events") or []):
        if isinstance(item, dict):
            provider = item.get("liquidity_provider") or item.get("asset_manager")
            protocol_events.append({
                "row_type": "protocol_event",
                "event_type": item.get("event_type"),
                "event_shape": item.get("event_shape"),
                "contract_address": item.get("vault"),
                "participants": _unique_addresses(
                    item.get("vault"), provider, item.get("token_address")
                ),
                "from_address": provider,
                "to_address": item.get("vault"),
                "pool_id": item.get("pool_id"),
                "token_address": item.get("token_address"),
                "state": item.get("liquidity_action"),
                "raw_value": item.get("delta_raw") or item.get("cash_delta_raw"),
                "delta_raw": item.get("delta_raw"),
                "protocol_fee_raw": item.get("protocol_fee_raw"),
                "cash_delta_raw": item.get("cash_delta_raw"),
                "managed_delta_raw": item.get("managed_delta_raw"),
                "event_index": item.get("log_index"),
                "evidence_source": "receipt_log",
                "source_index": index,
                "limitations": (
                    "Balancer V2 Vault PoolBalanceChanged token delta; positive is deposit and negative is withdrawal, but it does not establish LP share ownership or value."
                    if item.get("event_type") == "PoolBalanceChanged"
                    else "Balancer V2 Vault PoolBalanceManaged asset-manager accounting event, not a user deposit or withdrawal."
                ),
            })

    token_flow = tx.get("token_flow") or {}
    nft_flow = tx.get("nft_flow") or {}
    approval_flow = tx.get("approval_flow") or {}
    swap_flow = tx.get("defi_swap_flow") or {}
    lending_flow = tx.get("lending_flow") or {}
    vault_flow = tx.get("vault_flow") or {}
    liquidity_flow = tx.get("defi_liquidity_flow") or {}
    initialization_flow = tx.get("defi_pool_initialization_flow") or {}
    balancer_liquidity_flow = tx.get("balancer_liquidity_flow") or {}
    bridge_flow = tx.get("bridge_flow") or {}

    coverage = [
        _coverage("native_and_erc20_movements", token_flow, "transfer_count",
                  sum(1 for item in movements if item["movement_type"] in ("native_value", "erc20_transfer")),
                  source="transaction_value_and_receipt_logs"),
        _coverage("erc721_and_erc1155_movements", nft_flow, "erc721_transfer_count",
                  sum(1 for item in movements if item["movement_type"] in ("nft_transfer", "multi_token_transfer"))),
        _coverage("token_approvals", approval_flow, "approval_event_count",
                  sum(1 for item in protocol_events if item["row_type"] == "permission_event")),
        _coverage("dex_swaps", swap_flow, "swap_event_count",
                  sum(1 for item in protocol_events if item.get("event_type") == "Swap")),
        _coverage("v4_liquidity_modifications", liquidity_flow, "modify_liquidity_event_count",
                  sum(1 for item in tx.get("defi_liquidity_events") or [] if isinstance(item, dict))),
        _coverage("v4_pool_initializations", initialization_flow, "pool_initialization_count",
                  sum(1 for item in tx.get("defi_pool_initializations") or [] if isinstance(item, dict))),
        _coverage("lending_and_liquidations", lending_flow, "event_count",
                  sum(1 for item in tx.get("lending_events") or [] if isinstance(item, dict))),
        _coverage("balancer_v2_liquidity", balancer_liquidity_flow, "pool_balance_changed_row_count",
                  sum(1 for item in tx.get("balancer_liquidity_events") or [] if isinstance(item, dict))),
        _coverage("hyperlane_bridge_messages", bridge_flow, "message_event_count",
                  sum(1 for item in tx.get("bridge_messages") or [] if isinstance(item, dict))),
        _coverage("erc4626_vault_flows", vault_flow, "event_count",
                  sum(1 for item in tx.get("vault_events") or [] if isinstance(item, dict))),
    ]
    # Decoder summaries sometimes use multiple subtype counters rather than event_count.
    for section_name, source_key in (
        ("lending_and_liquidations", "lending_events"),
        ("erc4626_vault_flows", "vault_events"),
    ):
        section = next(item for item in coverage if item["section"] == section_name)
        section["decoded_count"] = sum(1 for item in (tx.get(source_key) or []) if isinstance(item, dict))
        section["status"] = "events_decoded" if section["decoded_count"] else "no_decoded_events"

    movements.sort(key=lambda row: (row["event_index"] is None, row["event_index"] if row["event_index"] is not None else row["source_index"]))
    protocol_events.sort(key=lambda row: (row["event_index"] is None, row["event_index"] if row["event_index"] is not None else row["source_index"]))

    context = {
        "network": tx.get("network"),
        "tx_hash": tx.get("tx_hash"),
        "block": tx.get("block"),
        "timestamp": tx.get("timestamp"),
        "provider_source": tx.get("source"),
    }
    for row in movements + protocol_events:
        row.update(context)

    return {
        "asset_movements": movements,
        "protocol_events": protocol_events,
        "coverage": coverage,
        "summary": {
            "asset_movement_count": len(movements),
            "native_and_erc20_count": sum(1 for row in movements if row["movement_type"] in ("native_value", "erc20_transfer")),
            "erc721_count": sum(1 for row in movements if row["movement_type"] == "nft_transfer"),
            "erc1155_count": sum(1 for row in movements if row["movement_type"] == "multi_token_transfer"),
            "permission_event_count": sum(1 for row in protocol_events if row["row_type"] == "permission_event"),
            "dex_event_count": sum(1 for row in protocol_events if row.get("event_type") == "Swap"),
            "dex_liquidity_event_count": sum(1 for row in protocol_events if row.get("event_type") == "ModifyLiquidity"),
            "dex_pool_initialization_count": sum(1 for row in protocol_events if row.get("event_type") == "Initialize"),
            "lending_event_count": sum(1 for row in (tx.get("lending_events") or []) if isinstance(row, dict)),
            "vault_event_count": sum(1 for row in protocol_events if row.get("event_type") in ("VaultDeposit", "VaultWithdraw")),
            "balancer_v2_liquidity_event_count": sum(1 for row in protocol_events if row.get("event_shape") == "Balancer-V2-compatible" and row.get("event_type") in ("PoolBalanceChanged", "PoolBalanceManaged")),
            "bridge_message_event_count": sum(1 for row in protocol_events if row.get("row_type") == "bridge_message_event"),
        },
        "interpretation": "Unified index of typed evidence returned by this transaction investigation. Protocol events are not added to asset movements; rows are not a complete historical balance or ownership ledger, and amounts from different standards must not be summed.",
    }
