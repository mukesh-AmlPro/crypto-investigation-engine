from app.intel.evm_defi import V4_MODIFY_LIQUIDITY_TOPIC, decode_v4_liquidity_logs

MANAGER = "0x" + "aa" * 20
SENDER = "0x" + "11" * 20
POOL_ID = "0x" + "ab" * 32


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def word(value):
    return format(value % (2**256), "064x")


def make_log(delta, lower=-120, upper=120, index="0x1"):
    return {
        "address": MANAGER,
        "topics": [V4_MODIFY_LIQUIDITY_TOPIC, POOL_ID, topic_address(SENDER)],
        "data": "0x" + word(lower) + word(upper) + word(delta) + word(42),
        "logIndex": index,
    }


def test_decodes_v4_liquidity_add_and_remove_without_token_amount_inference():
    result = decode_v4_liquidity_logs([
        make_log(500, index="0x1"),
        make_log(-200, index="0x2"),
    ])

    assert [x["liquidity_action"] for x in result["liquidity_events"]] == ["added", "removed"]
    assert [x["liquidity_delta_raw"] for x in result["liquidity_events"]] == ["500", "-200"]
    assert result["liquidity_events"][0]["pool_id"] == POOL_ID
    assert result["liquidity_events"][0]["sender"] == SENDER
    assert result["summary"]["modify_liquidity_event_count"] == 2


def test_zero_delta_is_not_misclassified_as_add_or_remove():
    result = decode_v4_liquidity_logs([make_log(0)])

    assert result["liquidity_events"][0]["liquidity_action"] == "zero_delta"
    assert result["summary"]["zero_delta_count"] == 1


def test_rejects_malformed_v4_liquidity_abi_and_non_increasing_ticks():
    result = decode_v4_liquidity_logs([
        make_log(1, lower=200, upper=100),
        make_log(1, lower=2**23, upper=2**23 + 1),
    ])

    assert result["liquidity_events"] == []
    assert result["summary"]["malformed_event_count"] == 2


def test_v4_liquidity_decoder_ignores_other_events_and_bounds_output():
    logs = [make_log(1, index="0x1"), make_log(2, index="0x2")]
    logs.append({"address": MANAGER, "topics": ["0x" + "ff" * 32], "data": "0x"})
    result = decode_v4_liquidity_logs(logs, max_logs=3, max_items=1)

    assert len(result["liquidity_events"]) == 1
    assert result["summary"]["truncated"] is True
    assert result["summary"]["scanned_log_count"] == 2


def test_v4_liquidity_sender_can_be_used_for_sanctions_risk_evidence():
    from app.intel.risk import transaction_risk

    result = transaction_risk(
        [{"from_address": SENDER, "to_address": MANAGER}],
        {SENDER: {"classification": "No match found"},
         MANAGER: {"classification": "Confirmed sanctions address match", "confirmed": [{"entity_name": "TEST"}]}},
    )

    assert result["band"] == "Critical"
    assert result["parties_screened"] == 2
