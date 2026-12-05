from app.intel.evm_dex import V2_SWAP_TOPIC, V3_SWAP_TOPIC, decode_dex_swap_logs

POOL = "0x" + "aa" * 20
SENDER = "0x" + "11" * 20
RECIPIENT = "0x" + "22" * 20


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def word(value):
    return format(value % (1 << 256), "064x")


def test_decodes_v2_compatible_swap_pool_perspective_deltas():
    result = decode_dex_swap_logs([{
        "address": POOL,
        "topics": [V2_SWAP_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
        "data": "0x" + word(100) + word(0) + word(0) + word(90),
        "logIndex": "0x9",
    }])

    row = result["swaps"][0]
    assert row["protocol_family"] == "Uniswap V2-compatible"
    assert row["amount0_delta_raw"] == "100"
    assert row["amount1_delta_raw"] == "-90"
    assert row["log_index"] == 9
    assert result["summary"]["v2_compatible_swap_count"] == 1


def test_decodes_v3_compatible_swap_signed_amounts_and_tick():
    result = decode_dex_swap_logs([{
        "address": POOL,
        "topics": [V3_SWAP_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
        "data": "0x" + word(123) + word(-456) + word(2**96) + word(5000) + word(-2),
    }])

    row = result["swaps"][0]
    assert row["protocol_family"] == "Uniswap V3-compatible"
    assert row["amount0_delta_raw"] == "123"
    assert row["amount1_delta_raw"] == "-456"
    assert row["tick"] == -2
    assert row["sqrt_price_x96"] == str(2**96)
    assert row["liquidity_raw"] == "5000"


def test_rejects_malformed_swap_topics_and_noncanonical_v3_tick():
    bad_tick = 1 << 24  # outside int24 range
    result = decode_dex_swap_logs([
        {"address": POOL, "topics": [V2_SWAP_TOPIC, "0x1234", topic_address(RECIPIENT)],
         "data": "0x" + word(1) * 4},
        {"address": POOL, "topics": [V3_SWAP_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
         "data": "0x" + word(1) + word(-1) + word(2**96) + word(1) + word(bad_tick)},
    ])

    assert result["swaps"] == []
    assert result["summary"]["malformed_event_count"] == 2


def test_ignores_unrelated_events_and_bounds_log_scan_and_output():
    logs = [{
        "address": POOL,
        "topics": [V2_SWAP_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
        "data": "0x" + word(1) + word(0) + word(0) + word(1),
    } for _ in range(3)]
    logs.append({"address": POOL, "topics": ["0x" + "ff" * 32], "data": "0x"})
    result = decode_dex_swap_logs(logs, max_logs=3, max_items=1)

    assert len(result["swaps"]) == 1
    assert result["summary"]["scanned_log_count"] == 3
    assert result["summary"]["truncated"] is True
    assert result["summary"]["malformed_event_count"] == 0


def test_dex_swap_counterparties_can_be_sanctions_screened():
    from app.intel.risk import transaction_risk

    result = transaction_risk(
        [{"from_address": SENDER, "to_address": RECIPIENT}],
        {SENDER: {"classification": "No match found"},
         RECIPIENT: {"classification": "Confirmed sanctions address match", "confirmed": [{"entity_name": "TEST"}]}},
    )

    assert result["band"] == "Critical"
    assert result["parties_screened"] == 2
