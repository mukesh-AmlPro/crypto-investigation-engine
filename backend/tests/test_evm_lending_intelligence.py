import pytest

from app.intel.evm_lending import (
    BORROW_TOPIC,
    LIQUIDATION_TOPIC,
    REPAY_TOPIC,
    SUPPLY_TOPIC,
    WITHDRAW_TOPIC,
    decode_aave_lending_logs,
)

POOL = "0x" + "aa" * 20
RESERVE = "0x" + "bb" * 20
USER = "0x" + "11" * 20
BENEFICIARY = "0x" + "22" * 20
COUNTERPARTY = "0x" + "33" * 20
LIQUIDATOR = "0x" + "44" * 20


def word(value):
    return format(value, "064x")


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def topic_uint(value):
    return "0x" + word(value)


def make_log(topic, topics, data, index=1):
    return {"address": POOL, "topics": [topic, *topics], "data": "0x" + data, "logIndex": hex(index)}


def test_decodes_aave_supply_with_user_and_beneficiary():
    result = decode_aave_lending_logs([make_log(
        SUPPLY_TOPIC,
        [topic_address(RESERVE), topic_address(BENEFICIARY), topic_uint(7)],
        word(int(USER, 16)) + word(1000),
    )])

    row = result["events"][0]
    assert row["event_type"] == "Supply"
    assert row["user"] == USER
    assert row["on_behalf_of"] == BENEFICIARY
    assert row["amount_raw"] == "1000"
    assert row["referral_code"] == 7


def test_decodes_aave_withdraw_and_borrow():
    result = decode_aave_lending_logs([
        make_log(WITHDRAW_TOPIC,
                 [topic_address(RESERVE), topic_address(USER), topic_address(COUNTERPARTY)],
                 word(2000), 2),
        make_log(BORROW_TOPIC,
                 [topic_address(RESERVE), topic_address(BENEFICIARY), topic_uint(3)],
                 word(int(USER, 16)) + word(3000) + word(2) + word(10**27), 3),
    ])

    withdraw, borrow = result["events"]
    assert withdraw["event_type"] == "Withdraw"
    assert withdraw["recipient"] == COUNTERPARTY
    assert borrow["event_type"] == "Borrow"
    assert borrow["interest_rate_mode_label"] == "variable"
    assert borrow["borrow_rate_ray_raw"] == str(10**27)


def test_decodes_aave_repay_and_liquidation():
    result = decode_aave_lending_logs([
        make_log(REPAY_TOPIC,
                 [topic_address(RESERVE), topic_address(USER), topic_address(COUNTERPARTY)],
                 word(4000) + word(1), 4),
        make_log(LIQUIDATION_TOPIC,
                 [topic_address(RESERVE), topic_address(COUNTERPARTY), topic_address(USER)],
                 word(5000) + word(6000) + word(int(LIQUIDATOR, 16)) + word(0), 5),
    ])

    repay, liquidation = result["events"]
    assert repay["repayer"] == COUNTERPARTY
    assert repay["use_a_tokens"] is True
    assert liquidation["liquidator"] == LIQUIDATOR
    assert liquidation["debt_to_cover_raw"] == "5000"
    assert liquidation["liquidated_collateral_raw"] == "6000"
    assert liquidation["receive_a_token"] is False


def test_rejects_malformed_lending_event_and_ignores_unrelated_logs():
    result = decode_aave_lending_logs([
        make_log(REPAY_TOPIC,
                 [topic_address(RESERVE), topic_address(USER), topic_address(COUNTERPARTY)],
                 word(4000) + word(2)),
        {"address": POOL, "topics": ["0x" + "ff" * 32], "data": "0x"},
    ])

    assert result["events"] == []
    assert result["summary"]["malformed_event_count"] == 1


def test_lending_decoder_bounds_receipt_logs_and_output():
    logs = [make_log(WITHDRAW_TOPIC,
                     [topic_address(RESERVE), topic_address(USER), topic_address(COUNTERPARTY)],
                     word(i), i) for i in range(3)]
    result = decode_aave_lending_logs(logs, max_logs=2, max_items=1)

    assert len(result["events"]) == 1
    assert result["summary"]["truncated"] is True
    assert result["summary"]["scanned_log_count"] == 2


def test_lending_actor_can_drive_transaction_sanctions_risk():
    from app.intel.risk import transaction_risk

    result = transaction_risk(
        [{"from_address": COUNTERPARTY, "to_address": USER}],
        {COUNTERPARTY: {"classification": "No match found"},
         USER: {"classification": "Confirmed sanctions address match", "confirmed": [{"entity_name": "TEST"}]}},
    )

    assert result["band"] == "Critical"
    assert result["parties_screened"] == 2



def test_lending_event_risk_pairs_use_the_correct_actor_direction():
    from app.intel.routes import _lending_risk_pair

    assert _lending_risk_pair({"event_type": "Supply", "user": USER, "on_behalf_of": BENEFICIARY}) == (USER, BENEFICIARY)
    assert _lending_risk_pair({"event_type": "Withdraw", "user": USER, "recipient": COUNTERPARTY}) == (USER, COUNTERPARTY)
    assert _lending_risk_pair({"event_type": "Borrow", "user": USER, "on_behalf_of": BENEFICIARY}) == (USER, BENEFICIARY)
    assert _lending_risk_pair({"event_type": "Repay", "user": USER, "repayer": COUNTERPARTY}) == (COUNTERPARTY, USER)
    assert _lending_risk_pair({"event_type": "LiquidationCall", "user": USER, "liquidator": LIQUIDATOR}) == (LIQUIDATOR, USER)



@pytest.mark.asyncio
async def test_lending_event_amount_normalized_only_with_valid_reserve_decimals():
    from app.intel.evm_lending import enrich_lending_events

    async def rpc(method, params, cache=True):
        assert method == "eth_call"
        assert params[1] == "0x123"
        return "0x" + word(6)

    events = [{"event_type": "Supply", "reserve_address": RESERVE, "amount_raw": "1250000"}]
    summary = await enrich_lending_events(events, rpc, "0x123")

    assert events[0]["reserve_decimals"] == 6
    assert events[0]["amount_normalized"] == "1.25"
    assert events[0]["asset_metadata_status"] == "available"
    assert summary["available_event_count"] == 1


@pytest.mark.asyncio
async def test_liquidation_normalizes_debt_and_collateral_with_separate_decimals():
    from app.intel.evm_lending import enrich_lending_events

    collateral = "0x" + "55" * 20
    decimals = {RESERVE: 6, collateral: 18}

    async def rpc(method, params, cache=True):
        return "0x" + word(decimals[params[0]["to"]])

    events = [{
        "event_type": "LiquidationCall", "debt_asset_address": RESERVE,
        "collateral_asset_address": collateral, "debt_to_cover_raw": "1500000",
        "liquidated_collateral_raw": str(25 * 10**17),
    }]
    await enrich_lending_events(events, rpc, "0x123")

    assert events[0]["debt_to_cover_normalized"] == "1.5"
    assert events[0]["liquidated_collateral_normalized"] == "2.5"
    assert events[0]["asset_metadata_status"] == "available"


@pytest.mark.asyncio
async def test_missing_lending_decimals_preserves_raw_amount():
    from app.intel.evm_lending import enrich_lending_events

    async def rpc(method, params, cache=True):
        raise RuntimeError("archive state unavailable")

    events = [{"event_type": "Borrow", "reserve_address": RESERVE, "amount_raw": "1000000"}]
    await enrich_lending_events(events, rpc, "0x123")

    assert events[0]["amount_raw"] == "1000000"
    assert "amount_normalized" not in events[0]
    assert events[0]["asset_metadata_status"] == "unavailable"


@pytest.mark.asyncio
async def test_lending_asset_metadata_inspection_is_bounded():
    from app.intel.evm_lending import enrich_lending_events

    async def rpc(method, params, cache=True):
        return "0x" + word(18)

    events = [
        {"event_type": "Supply", "reserve_address": RESERVE, "amount_raw": "1"},
        {"event_type": "Supply", "reserve_address": "0x" + "66" * 20, "amount_raw": "2"},
    ]
    summary = await enrich_lending_events(events, rpc, "0x123", max_assets=1)

    assert summary["inspected_asset_count"] == 1
    assert summary["metadata_truncated"] is True
    assert events[1]["asset_metadata_status"] == "not_inspected_limit"



@pytest.mark.asyncio
async def test_liquidation_partial_metadata_keeps_one_verified_asset_amount():
    from app.intel.evm_lending import enrich_lending_events

    collateral = "0x" + "55" * 20
    debt = "0x" + "66" * 20

    async def rpc(method, params, cache=True):
        assert params[0]["to"] == collateral
        return "0x" + word(18)

    events = [{
        "event_type": "LiquidationCall", "collateral_asset_address": collateral,
        "debt_asset_address": debt, "debt_to_cover_raw": "100",
        "liquidated_collateral_raw": str(2 * 10**18),
    }]
    await enrich_lending_events(events, rpc, "0x123", max_assets=1)

    assert events[0]["asset_metadata_status"] == "partial"
    assert events[0]["liquidated_collateral_normalized"] == "2"
    assert "debt_to_cover_normalized" not in events[0]
