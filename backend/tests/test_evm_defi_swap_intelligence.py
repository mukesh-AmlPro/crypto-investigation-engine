import pytest

from app.intel.evm_defi import V2_SWAP_TOPIC, V3_SWAP_TOPIC, BALANCER_V2_SWAP_TOPIC, decode_dex_swap_logs, enrich_dex_swaps, attach_v4_pool_initializations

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



@pytest.mark.asyncio
async def test_enriches_pool_tokens_and_normalizes_only_with_valid_decimals():
    from app.intel.evm_defi import enrich_dex_swaps

    token0 = "0x" + "33" * 20
    token1 = "0x" + "44" * 20
    calls = []

    async def rpc(method, params, cache=True):
        calls.append((method, params))
        target, data = params[0]["to"], params[0]["data"]
        if target == POOL and data == "0x0dfe1681":
            return "0x" + "0" * 24 + token0[2:]
        if target == POOL and data == "0xd21220a7":
            return "0x" + "0" * 24 + token1[2:]
        if target == token0 and data == "0x313ce567":
            return "0x" + word(6)
        if target == token1 and data == "0x313ce567":
            return "0x" + word(18)
        raise AssertionError((target, data))

    swaps = [{
        "pool": POOL, "amount0_in_raw": "1250000", "amount1_in_raw": "0",
        "amount0_out_raw": "0", "amount1_out_raw": str(2 * 10**18),
    }]
    summary = await enrich_dex_swaps(swaps, rpc, "0x123")

    assert swaps[0]["token0_address"] == token0
    assert swaps[0]["token1_address"] == token1
    assert swaps[0]["amount0_in_normalized"] == "1.25"
    assert swaps[0]["amount1_out_normalized"] == "2"
    assert swaps[0]["token_metadata_status"] == "available"
    assert summary["available_pool_count"] == 1
    assert all(call[1][1] == "0x123" for call in calls)


@pytest.mark.asyncio
async def test_pool_metadata_failure_keeps_raw_swap_evidence():
    from app.intel.evm_defi import enrich_dex_swaps

    async def rpc(method, params, cache=True):
        raise RuntimeError("historical state unavailable")

    swaps = [{"pool": POOL, "amount0_raw": "100", "amount1_raw": "-50"}]
    summary = await enrich_dex_swaps(swaps, rpc, "0x10")

    assert swaps[0]["amount0_raw"] == "100"
    assert swaps[0]["token_metadata_status"] == "unavailable"
    assert "amount0_normalized" not in swaps[0]
    assert summary["unavailable_pool_count"] == 1


@pytest.mark.asyncio
async def test_pool_metadata_inspection_is_bounded():
    from app.intel.evm_defi import enrich_dex_swaps

    async def rpc(method, params, cache=True):
        raise RuntimeError("not supported")

    swaps = [{"pool": "0x" + format(i, "040x"), "amount0_raw": "1", "amount1_raw": "2"} for i in range(7)]
    summary = await enrich_dex_swaps(swaps, rpc, "0x10", max_pools=2)

    assert summary["inspected_pool_count"] == 2
    assert summary["metadata_truncated"] is True
    assert swaps[-1]["token_metadata_status"] == "not_inspected_limit"



def test_decodes_uniswap_v4_singleton_swap_without_inventing_recipient():
    from app.intel.evm_defi import V4_SWAP_TOPIC

    pool_id = "0x" + "ab" * 32
    result = decode_dex_swap_logs([{
        "address": POOL,
        "topics": [V4_SWAP_TOPIC, pool_id, topic_address(SENDER)],
        "data": "0x" + word(-7) + word(9) + word(2**96) + word(123) + word(-12) + word(3000),
        "logIndex": "0x2b",
    }])

    row = result["swaps"][0]
    assert row["event_shape"] == "Uniswap-V4-compatible"
    assert row["pool_manager"] == POOL
    assert row["pool_id"] == pool_id
    assert row["sender"] == SENDER
    assert row["recipient"] is None
    assert row["amount0_raw"] == "-7"
    assert row["amount1_raw"] == "9"
    assert row["tick"] == -12
    assert row["fee_raw"] == "3000"
    assert result["summary"]["v4_compatible_event_count"] == 1


def test_rejects_uniswap_v4_signed_int128_overflow():
    from app.intel.evm_defi import V4_SWAP_TOPIC

    result = decode_dex_swap_logs([{
        "address": POOL,
        "topics": [V4_SWAP_TOPIC, "0x" + "ab" * 32, topic_address(SENDER)],
        "data": "0x" + word(2**127) + word(1) + word(2**96) + word(123) + word(1) + word(3000),
    }])

    assert result["swaps"] == []
    assert result["summary"]["malformed_event_count"] == 1



def test_v4_singleton_manager_is_not_queried_as_a_v2_v3_pool():
    import asyncio

    calls = []

    async def rpc(method, params, cache=True):
        calls.append((method, params))
        raise AssertionError("V4 singleton manager must not be queried for pool token0/token1")

    result = asyncio.run(enrich_dex_swaps([{
        "event_shape": "Uniswap-V4-compatible",
        "pool_manager": POOL,
        "pool_id": "0x" + "ab" * 32,
        "sender": SENDER,
        "recipient": None,
        "amount0_raw": "-1",
        "amount1_raw": "2",
    }], rpc, "0x100"))

    assert calls == []
    assert result["inspected_pool_count"] == 0
    assert result["v4_singleton_event_count"] == 1



def test_v4_swap_currencies_attach_only_from_same_receipt_pool_initialization():
    zero = "0x" + "00" * 20
    token = "0x" + "22" * 20
    pool_id = "0x" + "ab" * 32
    swaps = [
        {"event_shape": "Uniswap-V4-compatible", "pool_id": pool_id, "recipient": None},
        {"event_shape": "Uniswap-V4-compatible", "pool_id": "0x" + "cd" * 32, "recipient": None},
    ]
    initializations = [{
        "pool_id": pool_id, "currency0": zero, "currency1": token,
    }]

    linked = attach_v4_pool_initializations(swaps, initializations)

    assert linked == 1
    assert swaps[0]["token0_address"] == zero
    assert swaps[0]["token0_is_native"] is True
    assert swaps[0]["token1_address"] == token
    assert swaps[0]["currency_resolution_status"] == "same_receipt_initialize_event"
    assert swaps[0]["recipient"] is None
    assert "token0_address" not in swaps[1]



def test_decodes_balancer_v2_vault_swap_with_pool_id_and_indexed_tokens():
    vault = "0x" + "bb" * 20
    token_in = "0x" + "11" * 20
    token_out = "0x" + "22" * 20
    pool_id = "0x" + "cd" * 32
    result = decode_dex_swap_logs([{
        "address": vault,
        "topics": [BALANCER_V2_SWAP_TOPIC, pool_id, topic_address(token_in), topic_address(token_out)],
        "data": "0x" + word(123) + word(456),
        "logIndex": "0x20",
    }])

    row = result["swaps"][0]
    assert row["event_shape"] == "Balancer-V2-compatible"
    assert row["pool"] == vault
    assert row["pool_id"] == pool_id
    assert row["token0_address"] == token_in
    assert row["token1_address"] == token_out
    assert row["amount0_raw"] == "123"
    assert row["amount1_raw"] == "456"
    assert row["sender"] is None
    assert row["recipient"] is None
    assert result["summary"]["balancer_v2_compatible_event_count"] == 1


def test_balancer_v2_vault_is_not_queried_as_uniswap_pool_for_token_getters():
    import asyncio

    vault = "0x" + "bb" * 20
    token_in = "0x" + "11" * 20
    token_out = "0x" + "22" * 20
    result = decode_dex_swap_logs([{
        "address": vault,
        "topics": [BALANCER_V2_SWAP_TOPIC, "0x" + "cd" * 32, topic_address(token_in), topic_address(token_out)],
        "data": "0x" + word(1) + word(2),
    }])

    async def rpc(method, params, cache=True):
        raise AssertionError("Balancer Vault is not a V2/V3 pool with token0/token1 getters")

    metadata = asyncio.run(enrich_dex_swaps(result["swaps"], rpc, "0x100"))

    assert metadata["inspected_pool_count"] == 0
    assert result["swaps"][0]["token_metadata_status"] == "event_contains_token_addresses_no_pool_getters"


def test_skips_malformed_balancer_v2_swap_events():
    vault = "0x" + "bb" * 20
    token = "0x" + "11" * 20
    result = decode_dex_swap_logs([
        {"address": vault, "topics": [BALANCER_V2_SWAP_TOPIC, "0x" + "cd" * 32, topic_address(token)], "data": "0x" + word(1) + word(2)},
        {"address": vault, "topics": [BALANCER_V2_SWAP_TOPIC, "0x" + "cd" * 32, "0x1234", topic_address(token)], "data": "0x" + word(1) + word(2)},
    ])

    assert result["swaps"] == []
    assert result["summary"]["malformed_event_count"] == 2
