from app.intel.evm_defi import V2_SWAP_TOPIC, V3_SWAP_TOPIC, decode_dex_swap_logs

POOL = "0x" + "aa" * 20
SENDER = "0x" + "11" * 20
RECIPIENT = "0x" + "22" * 20


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def word(value):
    return format(value % (2**256), "064x")


def test_decodes_canonical_v2_swap_raw_amounts():
    result = decode_dex_swap_logs([{
        "address": POOL,
        "topics": [V2_SWAP_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
        "data": "0x" + word(12) + word(0) + word(0) + word(9),
        "logIndex": "0x2a",
    }])

    row = result["swaps"][0]
    assert row["event_shape"] == "Uniswap-V2-compatible"
    assert row["amount0_in_raw"] == "12"
    assert row["amount1_out_raw"] == "9"
    assert row["log_index"] == 42


def test_decodes_v3_signed_amounts_and_pool_state_fields():
    result = decode_dex_swap_logs([{
        "address": POOL,
        "topics": [V3_SWAP_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
        "data": "0x" + word(-100) + word(50) + word(2**96) + word(1234) + word(-7),
    }])

    row = result["swaps"][0]
    assert row["amount0_raw"] == "-100"
    assert row["amount1_raw"] == "50"
    assert row["sqrt_price_x96_raw"] == str(2**96)
    assert row["liquidity_raw"] == "1234"
    assert row["tick"] == -7


def test_rejects_malformed_matching_swap_logs():
    result = decode_dex_swap_logs([{
        "address": POOL,
        "topics": [V2_SWAP_TOPIC, "0x1234", topic_address(RECIPIENT)],
        "data": "0x" + word(1) * 4,
    }, {
        "address": POOL,
        "topics": [V3_SWAP_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
        "data": "0x" + word(1) * 4,
    }])

    assert result["swaps"] == []
    assert result["summary"]["malformed_event_count"] == 2


def test_ignores_unrecognized_logs_and_bounds_output():
    logs = [{
        "address": POOL,
        "topics": [V2_SWAP_TOPIC, topic_address(SENDER), topic_address(RECIPIENT)],
        "data": "0x" + word(i) + word(0) + word(0) + word(0),
    } for i in range(3)]
    logs.append({"address": POOL, "topics": ["0x" + "ff" * 32], "data": "0x"})
    result = decode_dex_swap_logs(logs, max_logs=3, max_items=1)

    assert len(result["swaps"]) == 1
    assert result["summary"]["truncated"] is True
    assert result["summary"]["scanned_log_count"] == 3


def test_swap_counterparties_can_drive_transaction_sanctions_risk():
    from app.intel.risk import transaction_risk

    result = transaction_risk(
        [{"from_address": SENDER, "to_address": RECIPIENT}],
        {SENDER: {"classification": "No match found"},
         RECIPIENT: {"classification": "Confirmed sanctions address match", "confirmed": [{"entity_name": "TEST"}]}},
    )

    assert result["band"] == "Critical"
    assert result["parties_screened"] == 2
