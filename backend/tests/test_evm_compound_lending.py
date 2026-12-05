from app.intel.evm_lending import decode_aave_lending_logs

POOL = "0x" + "aa" * 20
FROM = "0x" + "11" * 20
TO = "0x" + "22" * 20
ASSET = "0x" + "33" * 20
ABSORBER = "0x" + "44" * 20
BORROWER = "0x" + "55" * 20

SUPPLY = "0xd1cf3d156d5f8f0d50f6c122ed609cec09d35c9b9fb3fff6ea0959134dae424e"
WITHDRAW = "0x9b1bfa7fa9ee420a16e124f794c35ac9f90472acc99140eb2f6447c714cad8eb"
SUPPLY_COLLATERAL = "0xfa56f7b24f17183d81894d3ac2ee654e3c26388d17a28dbd9549b8114304e1f4"
WITHDRAW_COLLATERAL = "0xd6d480d5b3068db003533b170d67561494d72e3bf9fa40a266471351ebba9e16"
ABSORB_DEBT = "0x1547a878dc89ad3c367b6338b4be6a65a5dd74fb77ae044da1e8747ef1f4f62f"
ABSORB_COLLATERAL = "0x9850ab1af75177e4a9201c65a2cf7976d5d28e40ef63494b44366f86b2f9412e"


def word(value):
    return format(value, "064x")


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def log(topic, indexed, data, index=1):
    return {"address": POOL, "topics": [topic, *indexed], "data": "0x" + data, "logIndex": hex(index)}


def test_decodes_compound_v3_base_supply_and_withdraw():
    result = decode_aave_lending_logs([
        log(SUPPLY, [topic_address(FROM), topic_address(TO)], word(100), 1),
        log(WITHDRAW, [topic_address(FROM), topic_address(TO)], word(200), 2),
    ])

    supply, withdraw = result["events"]
    assert supply["event_type"] == "CompoundSupply"
    assert supply["event_shape"] == "Compound-V3-compatible"
    assert supply["amount_raw"] == "100"
    assert withdraw["event_type"] == "CompoundWithdraw"
    assert withdraw["from_address"] == FROM
    assert withdraw["to_address"] == TO
    assert result["summary"]["compound_event_count"] == 2


def test_decodes_compound_v3_collateral_supply_and_withdraw():
    result = decode_aave_lending_logs([
        log(SUPPLY_COLLATERAL, [topic_address(FROM), topic_address(TO), topic_address(ASSET)], word(300), 3),
        log(WITHDRAW_COLLATERAL, [topic_address(FROM), topic_address(TO), topic_address(ASSET)], word(400), 4),
    ])

    supply, withdraw = result["events"]
    assert supply["event_type"] == "CompoundSupplyCollateral"
    assert supply["asset_address"] == ASSET
    assert supply["amount_raw"] == "300"
    assert withdraw["event_type"] == "CompoundWithdrawCollateral"
    assert withdraw["amount_raw"] == "400"


def test_decodes_compound_v3_debt_and_collateral_absorption():
    result = decode_aave_lending_logs([
        log(ABSORB_DEBT, [topic_address(ABSORBER), topic_address(BORROWER)], word(500) + word(600), 5),
        log(ABSORB_COLLATERAL, [topic_address(ABSORBER), topic_address(BORROWER), topic_address(ASSET)],
            word(700) + word(800), 6),
    ])

    debt, collateral = result["events"]
    assert debt["event_type"] == "CompoundAbsorbDebt"
    assert debt["absorber"] == ABSORBER
    assert debt["borrower"] == BORROWER
    assert debt["base_paid_out_raw"] == "500"
    assert debt["reported_value_raw"] == "600"
    assert collateral["event_type"] == "CompoundAbsorbCollateral"
    assert collateral["asset_address"] == ASSET
    assert collateral["collateral_absorbed_raw"] == "700"
    assert collateral["reported_value_raw"] == "800"


def test_compound_v3_decoder_rejects_malformed_matching_logs():
    result = decode_aave_lending_logs([
        log(SUPPLY, [topic_address(FROM), "0x1234"], word(100)),
        log(ABSORB_DEBT, [topic_address(ABSORBER), topic_address(BORROWER)], word(500)),
    ])

    assert result["events"] == []
    assert result["summary"]["malformed_event_count"] == 2


def test_compound_v3_liquidation_actor_direction_is_screenable():
    from app.intel.routes import _lending_risk_pair
    from app.intel.risk import transaction_risk

    event = {"event_type": "CompoundAbsorbDebt", "absorber": ABSORBER, "borrower": BORROWER}
    assert _lending_risk_pair(event) == (ABSORBER, BORROWER)
    result = transaction_risk(
        [{"from_address": ABSORBER, "to_address": BORROWER}],
        {ABSORBER: {"classification": "No match found"},
         BORROWER: {"classification": "Confirmed sanctions address match", "confirmed": [{"entity_name": "TEST"}]}},
    )
    assert result["band"] == "Critical"


def test_compound_base_asset_is_not_guessed_when_historical_getter_unavailable():
    from app.intel.evm_lending import enrich_lending_events

    import asyncio

    async def rpc(method, params, cache=True):
        assert method == "eth_call"
        assert params[0]["to"] == POOL
        assert params[0]["data"] == "0xc55dae63"
        raise RuntimeError("historical baseToken state unavailable")

    events = decode_aave_lending_logs([
        log(SUPPLY, [topic_address(FROM), topic_address(TO)], word(100))
    ])["events"]
    asyncio.run(enrich_lending_events(events, rpc, "0x123"))

    assert events[0]["asset_metadata_status"] == "base_asset_unavailable"
    assert events[0]["base_asset_resolution_status"] == "unavailable"
    assert "base_asset_address" not in events[0]
    assert "amount_normalized" not in events[0]



def test_compound_collateral_amount_uses_asset_decimals_when_available():
    import asyncio
    from app.intel.evm_lending import enrich_lending_events

    async def rpc(method, params, cache=True):
        assert params[0]["to"] == ASSET
        return "0x" + word(6)

    events = decode_aave_lending_logs([
        log(SUPPLY_COLLATERAL, [topic_address(FROM), topic_address(TO), topic_address(ASSET)], word(2500000))
    ])["events"]
    summary = asyncio.run(enrich_lending_events(events, rpc, "0x123"))

    assert events[0]["amount_normalized"] == "2.5"
    assert events[0]["asset_metadata_status"] == "available"
    assert summary["available_event_count"] == 1



def test_compound_supply_and_collateral_event_actor_direction():
    from app.intel.routes import _lending_risk_pair

    assert _lending_risk_pair({"event_type": "CompoundSupply", "from_address": FROM, "to_address": TO}) == (FROM, TO)
    assert _lending_risk_pair({"event_type": "CompoundWithdrawCollateral", "from_address": FROM, "to_address": TO}) == (FROM, TO)
    assert _lending_risk_pair({"event_type": "CompoundAbsorbCollateral", "absorber": ABSORBER, "borrower": BORROWER}) == (ABSORBER, BORROWER)



def test_compound_base_token_and_decimals_are_resolved_at_transaction_block():
    import asyncio
    from app.intel.evm_lending import enrich_lending_events

    base_token = "0x" + "66" * 20
    calls = []

    async def rpc(method, params, cache=True):
        calls.append(params)
        target, selector = params[0]["to"], params[0]["data"]
        if target == POOL and selector == "0xc55dae63":
            return "0x" + "0" * 24 + base_token[2:]
        if target == base_token and selector == "0x313ce567":
            return "0x" + word(6)
        raise AssertionError((target, selector))

    events = decode_aave_lending_logs([
        log(SUPPLY, [topic_address(FROM), topic_address(TO)], word(1250000)),
        log(ABSORB_DEBT, [topic_address(ABSORBER), topic_address(BORROWER)], word(2500000) + word(99)),
    ])["events"]
    summary = asyncio.run(enrich_lending_events(events, rpc, "0xabc"))

    assert all(x["base_asset_address"] == base_token for x in events)
    assert events[0]["amount_normalized"] == "1.25"
    assert events[1]["base_paid_out_normalized"] == "2.5"
    assert all(x["asset_metadata_status"] == "available" for x in events)
    assert all(params[1] == "0xabc" for params in calls)
    assert summary["inspected_base_pool_count"] == 1
