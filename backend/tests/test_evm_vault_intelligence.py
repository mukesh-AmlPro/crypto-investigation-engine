from app.intel.evm_vaults import DEPOSIT_TOPIC, WITHDRAW_TOPIC, decode_erc4626_vault_logs


VAULT = "0x" + "aa" * 20
SENDER = "0x" + "11" * 20
OWNER = "0x" + "22" * 20
RECEIVER = "0x" + "33" * 20


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def word(value):
    return format(value, "064x")


def test_decodes_erc4626_deposit_without_normalizing_asset_or_share_units():
    result = decode_erc4626_vault_logs([{
        "address": VAULT,
        "topics": [DEPOSIT_TOPIC, topic_address(SENDER), topic_address(OWNER)],
        "data": "0x" + word(123456) + word(987),
        "logIndex": "0x2a",
        "transactionHash": "0x" + "ab" * 32,
        "blockNumber": "0x123",
    }])

    event = result["events"][0]
    assert event["event_type"] == "Deposit"
    assert event["flow_type"] == "deposit"
    assert event["sender"] == SENDER
    assert event["owner"] == OWNER
    assert event["receiver"] == OWNER
    assert event["assets_raw"] == "123456"
    assert event["shares_raw"] == "987"
    assert event["log_index"] == 42
    assert event["block_number"] == 0x123
    assert event["event_shape"] == "ERC-4626-compatible"


def test_decodes_erc4626_withdraw_sender_receiver_and_owner_separately():
    result = decode_erc4626_vault_logs([{
        "address": VAULT,
        "topics": [WITHDRAW_TOPIC, topic_address(SENDER), topic_address(RECEIVER), topic_address(OWNER)],
        "data": "0x" + word(500) + word(400),
    }])

    event = result["events"][0]
    assert event["event_type"] == "Withdraw"
    assert event["sender"] == SENDER
    assert event["receiver"] == RECEIVER
    assert event["owner"] == OWNER
    assert event["from_address"] == OWNER
    assert event["to_address"] == RECEIVER
    assert event["assets_raw"] == "500"
    assert event["shares_raw"] == "400"


def test_vault_decoder_counts_malformed_matching_events_and_ignores_other_topics():
    result = decode_erc4626_vault_logs([
        {"address": VAULT, "topics": [DEPOSIT_TOPIC, "0x1234", topic_address(OWNER)], "data": "0x" + word(1) + word(1)},
        {"address": VAULT, "topics": [WITHDRAW_TOPIC, topic_address(SENDER), topic_address(RECEIVER), topic_address(OWNER)],
         "data": "0x" + word(1)},
        {"address": VAULT, "topics": ["0x" + "ff" * 32], "data": "0x"},
    ])

    assert result["events"] == []
    assert result["summary"]["malformed_event_count"] == 2


def test_vault_decoder_bounds_logs_and_rows():
    logs = [{
        "address": VAULT,
        "topics": [DEPOSIT_TOPIC, topic_address(SENDER), topic_address(OWNER)],
        "data": "0x" + word(i) + word(i + 1),
    } for i in range(3)]
    result = decode_erc4626_vault_logs(logs, max_logs=2, max_items=1)

    assert len(result["events"]) == 1
    assert result["summary"]["scanned_log_count"] == 2
    assert result["summary"]["truncated"] is True


def test_vault_events_are_indexed_as_protocol_evidence_not_asset_movements():
    from app.intel.evm_transaction_evidence import build_transaction_evidence

    result = build_transaction_evidence({
        "vault_events": [{
            "event_type": "Deposit", "flow_type": "deposit", "event_shape": "ERC-4626-compatible",
            "vault_contract": VAULT, "sender": SENDER, "owner": OWNER, "receiver": OWNER,
            "from_address": SENDER, "to_address": OWNER, "assets_raw": "1000", "shares_raw": "900",
            "log_index": 4,
        }],
        "vault_flow": {"event_count": 1, "deposit_count": 1, "withdraw_count": 0,
                       "malformed_event_count": 0, "scanned_log_count": 10, "log_limit": 500},
    })

    assert result["asset_movements"] == []
    assert result["summary"]["vault_event_count"] == 1
    assert result["protocol_events"][0]["amounts_raw"] == {"assets": "1000", "shares": "900"}
    assert result["coverage"][-1]["section"] == "erc4626_vault_flows"
    assert result["coverage"][-1]["decoded_count"] == 1



def test_vault_enrichment_uses_transaction_block_asset_and_share_decimals():
    import asyncio
    from app.intel.evm_vaults import enrich_erc4626_vault_events

    asset = "0x" + "bb" * 20
    event = {"vault_contract": VAULT, "assets_raw": "1234567", "shares_raw": "987000000000000000"}

    async def rpc(method, params, cache=True):
        assert method == "eth_call"
        call, block_tag = params
        assert block_tag == "0x123"
        if call["to"] == VAULT and call["data"] == "0x38d52e0f":
            return "0x" + "0" * 24 + asset[2:]
        if call["data"] == "0x313ce567":
            return "0x" + word(6 if call["to"] == asset else 18)
        raise AssertionError(call)

    result = asyncio.run(enrich_erc4626_vault_events([event], rpc, "0x123"))

    assert event["asset_address"] == asset
    assert event["asset_decimals"] == 6
    assert event["share_decimals"] == 18
    assert event["assets_normalized"] == "1.234567"
    assert event["shares_normalized"] == "0.987"
    assert event["metadata_status"] == "available"
    assert result["available_vault_count"] == 1


def test_vault_enrichment_keeps_raw_values_when_asset_metadata_is_unavailable():
    import asyncio
    from app.intel.evm_vaults import enrich_erc4626_vault_events

    event = {"vault_contract": VAULT, "assets_raw": "100", "shares_raw": "200"}

    async def rpc(method, params, cache=True):
        return "0x"

    result = asyncio.run(enrich_erc4626_vault_events([event], rpc, "0x456"))

    assert event["assets_normalized"] is None
    assert event["shares_normalized"] is None
    assert event["assets_raw"] == "100"
    assert event["shares_raw"] == "200"
    assert event["metadata_status"] == "unavailable"
    assert result["unavailable_vault_count"] == 1


def test_vault_enrichment_caps_unique_vault_inspection_and_marks_uninspected_rows():
    import asyncio
    from app.intel.evm_vaults import enrich_erc4626_vault_events

    events = [{
        "vault_contract": "0x" + format(i, "040x"),
        "assets_raw": "1",
        "shares_raw": "1",
    } for i in range(6)]
    calls = []

    async def rpc(method, params, cache=True):
        calls.append(params[0]["to"])
        return "0x"

    result = asyncio.run(enrich_erc4626_vault_events(events, rpc, "latest", max_vaults=5))

    assert result["inspected_vault_count"] == 5
    assert result["metadata_truncated"] is True
    assert events[5]["metadata_status"] == "not_inspected_limit"
    assert len(calls) == 5
