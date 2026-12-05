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
