from app.intel.evm_defi import V4_INITIALIZE_TOPIC, decode_v4_pool_initializations

MANAGER = "0x" + "aa" * 20
ZERO = "0x" + "00" * 20
CURRENCY1 = "0x" + "22" * 20
HOOKS = "0x" + "33" * 20
POOL_ID = "0x" + "ab" * 32


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def word(value):
    return format(value % (2**256), "064x")


def make_log(currency0=ZERO, currency1=CURRENCY1, fee=3000, tick_spacing=60,
              hooks=ZERO, sqrt_price=2**96, tick=0, index="0x1"):
    return {
        "address": MANAGER,
        "topics": [V4_INITIALIZE_TOPIC, POOL_ID, topic_address(currency0), topic_address(currency1)],
        "data": "0x" + word(fee) + word(tick_spacing) + word(int(hooks, 16)) + word(sqrt_price) + word(tick),
        "logIndex": index,
    }


def test_decodes_v4_pool_initialization_currencies_fee_hooks_and_initial_state():
    result = decode_v4_pool_initializations([make_log(tick=-7)])

    row = result["pool_initializations"][0]
    assert row["event_shape"] == "Uniswap-V4-compatible"
    assert row["pool_manager"] == MANAGER
    assert row["pool_id"] == POOL_ID
    assert row["currency0"] == ZERO
    assert row["currency1"] == CURRENCY1
    assert row["fee_raw"] == "3000"
    assert row["tick_spacing"] == 60
    assert row["hooks"] == ZERO
    assert row["sqrt_price_x96_raw"] == str(2**96)
    assert row["tick"] == -7
    assert result["summary"]["pool_initialization_count"] == 1


def test_decodes_nonzero_v4_hook_address():
    result = decode_v4_pool_initializations([make_log(hooks=HOOKS)])

    assert result["pool_initializations"][0]["hooks"] == HOOKS


def test_rejects_unsorted_currencies_and_invalid_initialization_bounds():
    result = decode_v4_pool_initializations([
        make_log(currency0=CURRENCY1, currency1=ZERO),
        make_log(tick_spacing=0),
        make_log(tick_spacing=32768),
        make_log(sqrt_price=0),
        make_log(tick=887273),
    ])

    assert result["pool_initializations"] == []
    assert result["summary"]["malformed_event_count"] == 5


def test_v4_pool_initialization_decoder_counts_actual_scanned_logs_and_caps_output():
    logs = [make_log(index="0x1"), make_log(index="0x2"), {"address": MANAGER, "topics": ["0x" + "ff" * 32], "data": "0x"}]
    result = decode_v4_pool_initializations(logs, max_logs=3, max_items=1)

    assert len(result["pool_initializations"]) == 1
    assert result["summary"]["truncated"] is True
    assert result["summary"]["scanned_log_count"] == 2
