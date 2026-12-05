from app.intel.evm_balancer import (
    POOL_BALANCE_CHANGED_TOPIC,
    POOL_BALANCE_MANAGED_TOPIC,
    POOL_REGISTERED_TOPIC,
    TOKENS_REGISTERED_TOPIC,
    TOKENS_DEREGISTERED_TOPIC,
    decode_balancer_v2_liquidity_logs,
    decode_balancer_v2_registry_logs,
)

VAULT = "0x" + "aa" * 20
POOL_ID = "0x" + "ab" * 32
PROVIDER = "0x" + "11" * 20
MANAGER = "0x" + "22" * 20
TOKEN0 = "0x" + "33" * 20
TOKEN1 = "0x" + "44" * 20


def word(value):
    return format(value % (1 << 256), "064x")


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def balance_changed_data(tokens, deltas, fees):
    token_offset = 96
    delta_offset = token_offset + 32 + 32 * len(tokens)
    fee_offset = delta_offset + 32 + 32 * len(deltas)
    parts = [word(token_offset), word(delta_offset), word(fee_offset), word(len(tokens))]
    parts.extend(word(int(token, 16)) for token in tokens)
    parts.append(word(len(deltas)))
    parts.extend(word(x) for x in deltas)
    parts.append(word(len(fees)))
    parts.extend(word(x) for x in fees)
    return "0x" + "".join(parts)


def test_decodes_balancer_pool_balance_changed_deposits_and_withdrawals():
    result = decode_balancer_v2_liquidity_logs([{
        "address": VAULT,
        "topics": [POOL_BALANCE_CHANGED_TOPIC, POOL_ID, topic_address(PROVIDER)],
        "data": balance_changed_data([TOKEN0, TOKEN1], [100, -50], [2, 3]),
        "logIndex": "0x12",
    }])

    assert len(result["events"]) == 2
    assert result["events"][0]["event_type"] == "PoolBalanceChanged"
    assert result["events"][0]["liquidity_action"] == "deposit"
    assert result["events"][0]["delta_raw"] == "100"
    assert result["events"][0]["protocol_fee_raw"] == "2"
    assert result["events"][1]["liquidity_action"] == "withdrawal"
    assert result["events"][1]["delta_raw"] == "-50"
    assert result["summary"]["pool_balance_changed_event_count"] == 1
    assert result["summary"]["pool_balance_changed_row_count"] == 2


def test_decodes_balancer_pool_balance_managed_signed_accounting_event():
    result = decode_balancer_v2_liquidity_logs([{
        "address": VAULT,
        "topics": [POOL_BALANCE_MANAGED_TOPIC, POOL_ID, topic_address(MANAGER), topic_address(TOKEN0)],
        "data": "0x" + word(-10) + word(20),
        "logIndex": "0x13",
    }])

    row = result["events"][0]
    assert row["event_type"] == "PoolBalanceManaged"
    assert row["asset_manager"] == MANAGER
    assert row["token_address"] == TOKEN0
    assert row["cash_delta_raw"] == "-10"
    assert row["managed_delta_raw"] == "20"
    assert result["summary"]["pool_balance_managed_event_count"] == 1


def test_rejects_mismatched_dynamic_array_lengths_and_noncanonical_addresses():
    data = balance_changed_data([TOKEN0, TOKEN1], [100], [1, 2])
    result = decode_balancer_v2_liquidity_logs([{
        "address": VAULT,
        "topics": [POOL_BALANCE_CHANGED_TOPIC, POOL_ID, topic_address(PROVIDER)],
        "data": data,
    }, {
        "address": VAULT,
        "topics": [POOL_BALANCE_CHANGED_TOPIC, POOL_ID, "0x" + "ff" * 64],
        "data": balance_changed_data([TOKEN0], [1], [0]),
    }])

    assert result["events"] == []
    assert result["summary"]["malformed_event_count"] == 2


def test_rejects_overlapping_or_out_of_bounds_abi_arrays():
    # All offsets point to the same dynamic array: invalid overlapping ABI regions.
    overlap = "0x" + word(96) + word(96) + word(96) + word(1) + word(int(TOKEN0, 16))
    out_of_bounds = "0x" + word(96) + word(128) + word(999999) + word(0) + word(0)
    result = decode_balancer_v2_liquidity_logs([{
        "address": VAULT, "topics": [POOL_BALANCE_CHANGED_TOPIC, POOL_ID, topic_address(PROVIDER)],
        "data": overlap,
    }, {
        "address": VAULT, "topics": [POOL_BALANCE_CHANGED_TOPIC, POOL_ID, topic_address(PROVIDER)],
        "data": out_of_bounds,
    }])

    assert result["events"] == []
    assert result["summary"]["malformed_event_count"] == 2


def test_bounds_per_event_arrays_and_total_output():
    tokens = [TOKEN0, TOKEN1, TOKEN0]
    result = decode_balancer_v2_liquidity_logs([{
        "address": VAULT,
        "topics": [POOL_BALANCE_CHANGED_TOPIC, POOL_ID, topic_address(PROVIDER)],
        "data": balance_changed_data(tokens, [1, 2, 3], [0, 0, 0]),
        "logIndex": "0x1",
    }], max_tokens_per_event=2)

    assert len(result["events"]) == 2
    assert result["summary"]["truncated"] is True



def address_array(values):
    return word(len(values)) + "".join(word(int(value, 16)) for value in values)


def test_decodes_balancer_pool_registration_and_token_registry_events():
    pool_address = "0x" + "55" * 20
    tokens_offset = 64
    managers_offset = tokens_offset + 32 + 64
    registered_data = "0x" + word(tokens_offset) + word(managers_offset) + address_array([TOKEN0, TOKEN1]) + address_array([MANAGER, "0x" + "00" * 20])
    deregistered_data = "0x" + word(32) + address_array([TOKEN1])

    result = decode_balancer_v2_registry_logs([
        {"address": VAULT, "topics": [POOL_REGISTERED_TOPIC, POOL_ID, topic_address(pool_address)],
         "data": "0x" + word(2), "logIndex": "0x1"},
        {"address": VAULT, "topics": [TOKENS_REGISTERED_TOPIC, POOL_ID],
         "data": registered_data, "logIndex": "0x2"},
        {"address": VAULT, "topics": [TOKENS_DEREGISTERED_TOPIC, POOL_ID],
         "data": deregistered_data, "logIndex": "0x3"},
    ])

    pool, registered, deregistered = result["events"]
    assert pool["pool_address"] == pool_address
    assert pool["specialization"] == 2
    assert registered["tokens"] == [TOKEN0, TOKEN1]
    assert registered["asset_managers"] == [MANAGER, "0x" + "00" * 20]
    assert deregistered["tokens"] == [TOKEN1]
    assert result["summary"]["pool_registered_count"] == 1
    assert result["summary"]["tokens_registered_count"] == 1
    assert result["summary"]["tokens_deregistered_count"] == 1


def test_registry_decoder_rejects_mismatched_token_and_asset_manager_arrays():
    data = "0x" + word(64) + word(128) + address_array([TOKEN0]) + address_array([MANAGER, MANAGER])
    result = decode_balancer_v2_registry_logs([{
        "address": VAULT,
        "topics": [TOKENS_REGISTERED_TOPIC, POOL_ID],
        "data": data,
    }])

    assert result["events"] == []
    assert result["summary"]["malformed_event_count"] == 1
