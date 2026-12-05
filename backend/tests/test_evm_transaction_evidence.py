from app.intel.evm_transaction_evidence import build_transaction_evidence


def test_unified_index_keeps_asset_movements_separate_from_protocol_events():
    tx = {
        "transfers": [
            {"kind": "native", "asset": "ETH", "amount": "1", "from_address": "0x" + "11" * 20,
             "to_address": "0x" + "22" * 20, "log_index": None},
            {"kind": "token", "token_standard": "ERC-20", "asset": "USDC", "amount": "5",
             "raw_amount": "5000000", "decimals": 6, "contract": "0x" + "aa" * 20,
             "from_address": "0x" + "22" * 20, "to_address": "0x" + "33" * 20, "log_index": 3},
        ],
        "nft_transfers": [
            {"token_standard": "ERC-721", "contract": "0x" + "bb" * 20, "token_id": "0",
             "quantity_raw": "1", "from_address": "0x" + "33" * 20,
             "to_address": "0x" + "44" * 20, "log_index": 4},
            {"token_standard": "ERC-1155", "contract": "0x" + "cc" * 20, "token_id": "7",
             "quantity_raw": "10", "from_address": "0x" + "44" * 20,
             "to_address": "0x" + "55" * 20, "log_index": 5},
        ],
        "token_approvals": [
            {"event_type": "ApprovalForAll", "standard": "ERC-721/ERC-1155 (ambiguous)",
             "contract": "0x" + "dd" * 20, "owner": "0x" + "11" * 20,
             "operator": "0x" + "66" * 20, "state": "enabled", "log_index": 6}
        ],
        "defi_swaps": [
            {"event_type": "Swap", "event_shape": "Uniswap-V2-compatible",
             "pool": "0x" + "ee" * 20, "sender": "0x" + "22" * 20,
             "recipient": "0x" + "33" * 20, "amount0_in_raw": "100", "amount1_out_raw": "90",
             "log_index": 7}
        ],
        "lending_events": [
            {"event_type": "Borrow", "event_shape": "Aave-V3-compatible",
             "pool_contract": "0x" + "ff" * 20, "user": "0x" + "33" * 20,
             "on_behalf_of": "0x" + "44" * 20, "amount_raw": "123", "log_index": 8}
        ],
        "token_flow": {"transfer_count": 1, "malformed_event_count": 2, "scanned_log_count": 20,
                       "log_limit": 500, "truncated": False, "coverage_note": "ERC20 fixture"},
        "nft_flow": {"erc721_transfer_count": 1, "erc1155_transfer_count": 1,
                     "malformed_event_count": 1, "scanned_log_count": 20, "log_limit": 500},
        "approval_flow": {"approval_event_count": 1, "approval_for_all_event_count": 0,
                          "malformed_event_count": 0, "scanned_log_count": 20, "log_limit": 500},
        "defi_swap_flow": {"swap_event_count": 1, "malformed_event_count": 0,
                           "scanned_log_count": 20, "log_limit": 500},
        "lending_flow": {"borrow_count": 1, "malformed_event_count": 0,
                         "scanned_log_count": 20, "log_limit": 500},
    }

    result = build_transaction_evidence(tx)

    assert result["summary"]["asset_movement_count"] == 4
    assert result["summary"]["native_and_erc20_count"] == 2
    assert result["summary"]["erc721_count"] == 1
    assert result["summary"]["erc1155_count"] == 1
    assert result["summary"]["permission_event_count"] == 1
    assert result["summary"]["dex_event_count"] == 1
    assert result["summary"]["lending_event_count"] == 1
    assert len(result["protocol_events"]) == 3
    erc20 = next(row for row in result["asset_movements"] if row["movement_type"] == "erc20_transfer")
    erc721 = next(row for row in result["asset_movements"] if row["movement_type"] == "nft_transfer")
    assert erc20["amount_raw"] == "5000000"
    assert erc721["token_id"] == "0"
    assert result["coverage"][0]["decoded_count"] == 2
    assert result["coverage"][0]["malformed_event_count"] == 2
    assert result["coverage"][1]["decoded_count"] == 2
    assert "not a complete" in result["interpretation"]


def test_unified_index_handles_empty_or_missing_sections_without_claiming_completeness():
    result = build_transaction_evidence({})

    assert result["asset_movements"] == []
    assert result["protocol_events"] == []
    assert all(section["status"] == "no_decoded_events" for section in result["coverage"])
    assert all(section["truncated"] is False for section in result["coverage"])


def test_unified_index_preserves_truncation_and_protocol_event_classification():
    result = build_transaction_evidence({
        "defi_swaps": [{"event_type": "Swap", "event_shape": "Uniswap-V3-compatible",
                        "pool": "0x" + "ab" * 20, "sender": "0x" + "cd" * 20,
                        "recipient": "0x" + "ef" * 20, "log_index": 2}],
        "defi_swap_flow": {"swap_event_count": 1, "truncated": True, "malformed_event_count": 3,
                           "scanned_log_count": 500, "log_limit": 500},
    })

    assert result["asset_movements"] == []
    assert result["summary"]["dex_event_count"] == 1
    assert result["coverage"][3]["truncated"] is True
    assert result["coverage"][3]["malformed_event_count"] == 3



def test_unified_index_includes_v4_swap_manager_and_liquidity_modification():
    manager = "0x" + "aa" * 20
    sender = "0x" + "11" * 20
    pool_id = "0x" + "ab" * 32
    result = build_transaction_evidence({
        "defi_swaps": [{
            "event_type": "Swap", "event_shape": "Uniswap-V4-compatible",
            "pool_manager": manager, "pool_id": pool_id, "sender": sender,
            "recipient": None, "amount0_raw": "-10", "amount1_raw": "20", "log_index": 7,
        }],
        "defi_swap_flow": {"swap_event_count": 1, "v4_compatible_event_count": 1},
        "defi_liquidity_events": [{
            "event_type": "ModifyLiquidity", "event_shape": "Uniswap-V4-compatible",
            "pool_manager": manager, "pool_id": pool_id, "sender": sender,
            "tick_lower": -120, "tick_upper": 120, "liquidity_delta_raw": "500",
            "liquidity_action": "added", "salt": "0x" + "00" * 32, "log_index": 8,
        }],
        "defi_liquidity_flow": {"modify_liquidity_event_count": 1, "liquidity_added_count": 1},
        "lending_events": [],
        "vault_events": [],
    })

    swap = next(row for row in result["protocol_events"] if row["event_type"] == "Swap")
    liquidity = next(row for row in result["protocol_events"] if row["event_type"] == "ModifyLiquidity")
    assert swap["contract_address"] == manager
    assert manager in swap["participants"]
    assert swap["pool_id"] == pool_id
    assert swap["to_address"] == manager
    assert liquidity["contract_address"] == manager
    assert liquidity["pool_id"] == pool_id
    assert liquidity["liquidity_delta_raw"] == "500"
    assert result["summary"]["dex_event_count"] == 1
    assert result["summary"]["dex_liquidity_event_count"] == 1
    assert result["coverage"][4]["decoded_count"] == 1
    assert result["summary"]["lending_event_count"] == 0



def test_unified_index_includes_v4_pool_initialization_currency_and_hook_evidence():
    manager = "0x" + "aa" * 20
    currency0 = "0x" + "00" * 20
    currency1 = "0x" + "22" * 20
    hook = "0x" + "33" * 20
    pool_id = "0x" + "ab" * 32
    result = build_transaction_evidence({
        "defi_pool_initializations": [{
            "event_type": "Initialize", "event_shape": "Uniswap-V4-compatible",
            "pool_manager": manager, "pool_id": pool_id, "currency0": currency0,
            "currency1": currency1, "fee_raw": "3000", "tick_spacing": 60,
            "hooks": hook, "sqrt_price_x96_raw": str(2**96), "tick": 0, "log_index": 9,
        }],
        "defi_pool_initialization_flow": {"pool_initialization_count": 1},
        "lending_events": [],
        "vault_events": [],
    })

    row = next(x for x in result["protocol_events"] if x["event_type"] == "Initialize")
    assert row["contract_address"] == manager
    assert row["pool_id"] == pool_id
    assert row["currency0"] == currency0
    assert row["currency1"] == currency1
    assert currency0 not in row["participants"]
    assert currency1 in row["participants"]
    assert hook in row["participants"]
    assert result["summary"]["dex_pool_initialization_count"] == 1
    assert result["summary"]["lending_event_count"] == 0
    assert result["coverage"][5]["decoded_count"] == 1



def test_balancer_v2_swap_uses_vault_and_token_contracts_without_inventing_parties():
    vault = "0x" + "bb" * 20
    token_in = "0x" + "11" * 20
    token_out = "0x" + "22" * 20
    pool_id = "0x" + "cd" * 32
    result = build_transaction_evidence({
        "defi_swaps": [{
            "event_type": "Swap", "event_shape": "Balancer-V2-compatible",
            "pool": vault, "pool_id": pool_id, "sender": None, "recipient": None,
            "token0_address": token_in, "token1_address": token_out,
            "amount0_raw": "123", "amount1_raw": "456", "log_index": 5,
        }],
        "defi_swap_flow": {"swap_event_count": 1, "balancer_v2_compatible_event_count": 1},
        "lending_events": [],
        "vault_events": [],
    })

    row = next(x for x in result["protocol_events"] if x["event_type"] == "Swap")
    assert row["contract_address"] == vault
    assert row["pool_id"] == pool_id
    assert token_in in row["participants"]
    assert token_out in row["participants"]
    assert row["from_address"] is None
    assert row["to_address"] is None
    assert row["amounts_raw"] == {"amount0_raw": "123", "amount1_raw": "456"}



def test_unified_index_includes_balancer_v2_pool_liquidity_and_asset_manager_events():
    vault = "0x" + "aa" * 20
    provider = "0x" + "11" * 20
    manager = "0x" + "22" * 20
    token = "0x" + "33" * 20
    pool_id = "0x" + "ab" * 32
    result = build_transaction_evidence({
        "balancer_liquidity_events": [
            {"event_type": "PoolBalanceChanged", "event_shape": "Balancer-V2-compatible",
             "vault": vault, "pool_id": pool_id, "liquidity_provider": provider,
             "token_address": token, "delta_raw": "100", "protocol_fee_raw": "2",
             "liquidity_action": "deposit", "log_index": 10},
            {"event_type": "PoolBalanceManaged", "event_shape": "Balancer-V2-compatible",
             "vault": vault, "pool_id": pool_id, "asset_manager": manager,
             "token_address": token, "cash_delta_raw": "-10", "managed_delta_raw": "20",
             "log_index": 11},
        ],
        "balancer_liquidity_flow": {"pool_balance_changed_event_count": 1,
                                    "pool_balance_changed_row_count": 1,
                                    "pool_balance_managed_event_count": 1},
    })

    changed = next(x for x in result["protocol_events"] if x["event_type"] == "PoolBalanceChanged")
    managed = next(x for x in result["protocol_events"] if x["event_type"] == "PoolBalanceManaged")
    assert changed["contract_address"] == vault
    assert changed["from_address"] == provider
    assert changed["pool_id"] == pool_id
    assert changed["delta_raw"] == "100"
    assert managed["from_address"] == manager
    assert managed["cash_delta_raw"] == "-10"
    assert result["summary"]["balancer_v2_liquidity_event_count"] == 2
    balancer_coverage = next(x for x in result["coverage"] if x["section"] == "balancer_v2_liquidity")
    assert balancer_coverage["decoded_count"] == 2



def test_unified_index_keeps_hyperlane_message_ids_as_protocol_evidence():
    message_id = "0x" + "ab" * 32
    result = build_transaction_evidence({
        "bridge_messages": [{
            "protocol": "Hyperlane", "event_type": "DispatchId",
            "message_id": message_id, "mailbox_contract": "0x" + "11" * 20,
            "log_index": 9,
        }],
        "bridge_flow": {
            "message_event_count": 1, "dispatch_id_count": 1, "process_id_count": 0,
            "malformed_event_count": 0, "scanned_log_count": 10, "log_limit": 500,
            "truncated": False, "coverage_note": "Hyperlane fixture",
        },
    })

    assert result["asset_movements"] == []
    assert result["summary"]["bridge_message_event_count"] == 1
    row = next(x for x in result["protocol_events"] if x["row_type"] == "bridge_message_event")
    assert row["message_id"] == message_id
    assert row["state"] == "dispatched"
    coverage = next(x for x in result["coverage"] if x["section"] == "hyperlane_bridge_messages")
    assert coverage["decoded_count"] == 1
