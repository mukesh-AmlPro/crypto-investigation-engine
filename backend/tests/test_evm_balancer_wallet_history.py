import asyncio

from app.chains.evm import EVMChain
from app.intel.evm_balancer import POOL_BALANCE_CHANGED_TOPIC, POOL_BALANCE_MANAGED_TOPIC


WALLET = "0x" + "11" * 20
VAULT = "0x" + "aa" * 20
TOKEN = "0x" + "33" * 20
POOL_ID = "0x" + "ab" * 32


def word(value):
    return format(value % (1 << 256), "064x")


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def balance_changed_data(token, delta, fee):
    token_offset = 96
    delta_offset = 160
    fee_offset = 224
    return "0x" + "".join([
        word(token_offset), word(delta_offset), word(fee_offset),
        word(1), word(int(token, 16)),
        word(1), word(delta),
        word(1), word(fee),
    ])


def make_logs():
    return [
        {
            "address": VAULT,
            "topics": [POOL_BALANCE_CHANGED_TOPIC, POOL_ID, topic_address(WALLET)],
            "data": balance_changed_data(TOKEN, 500, 5),
            "transactionHash": "0x" + "01" * 32,
            "logIndex": "0x1",
            "blockNumber": "0x3e8",
        },
        {
            "address": VAULT,
            "topics": [POOL_BALANCE_MANAGED_TOPIC, POOL_ID, topic_address(WALLET), topic_address(TOKEN)],
            "data": "0x" + word(-10) + word(20),
            "transactionHash": "0x" + "02" * 32,
            "logIndex": "0x2",
            "blockNumber": "0x3e8",
        },
    ]


def matches(log, filters):
    topics = log.get("topics") or []
    for index, expected in enumerate(filters):
        if expected is None:
            continue
        if index >= len(topics):
            return False
        actual = topics[index].lower()
        if isinstance(expected, list):
            if actual not in [x.lower() for x in expected]:
                return False
        elif actual != expected.lower():
            return False
    return True


def test_rpc_wallet_history_includes_indexed_balancer_v2_liquidity_events():
    adapter = EVMChain("ethereum")
    adapter.RPC_MAX_WINDOWS = 1
    adapter.RPC_WINDOW = 100
    logs = make_logs()

    async def fake_rpc(method, params, cache=False):
        if method == "eth_blockNumber":
            return "0x3e8"
        if method == "eth_getLogs":
            filters = params[0].get("topics") or []
            return [log for log in logs if matches(log, filters)]
        if method == "eth_getBlockByNumber":
            return {"timestamp": "0x6553f100"}
        raise AssertionError(f"Unexpected RPC method: {method}")

    adapter.rpc = fake_rpc
    result = asyncio.run(adapter._rpc_history(WALLET, 50, {}, []))

    events = result["protocol_events"]
    assert {event["event_class"] for event in events} == {"balancer_liquidity"}
    assert {event["event_type"] for event in events} == {"PoolBalanceChanged", "PoolBalanceManaged"}
    assert all(event["contract_address"] == VAULT for event in events)
    assert all(WALLET in event["participants"] for event in events)
    coverage = result["protocol_history_coverage"]
    assert coverage["balancer_v2_pool_balance_changed_event_count"] == 1
    assert coverage["balancer_v2_pool_balance_managed_event_count"] == 1
    assert coverage["balancer_v2_liquidity_row_count"] == 2
    assert result["complete_history"] is False



def test_wallet_profile_aggregates_balancer_liquidity_counts_across_pages():
    from app.intel.profile import collect_history

    class PagedAdapter:
        history_note = "partial protocol history"

        def __init__(self):
            self.calls = 0

        async def history(self, address, limit, cursor):
            self.calls += 1
            return {
                "items": [],
                "protocol_events": [],
                "protocol_history_coverage": {
                    "dex_swap_count": 0,
                    "balancer_v2_swap_count": 1 if self.calls == 1 else 2,
                    "balancer_v2_liquidity_row_count": 2,
                    "balancer_v2_pool_balance_changed_event_count": 1,
                    "balancer_v2_pool_balance_managed_event_count": 1,
                    "lending_event_count": 0,
                    "malformed_event_count": 0,
                    "scanned_log_count": 5,
                    "log_limit": 1000,
                    "truncated": False,
                    "provider_available": True,
                    "scanned_block_start": 100 if self.calls == 1 else 50,
                    "scanned_block_end": 149 if self.calls == 1 else 99,
                    "coverage_note": "Balancer partial history",
                },
                "source": "RPC",
                "complete_history": False,
                "coverage_note": "partial",
                "next_cursor": "older" if self.calls == 1 else None,
            }

    _, coverage = asyncio.run(collect_history(PagedAdapter(), WALLET, 2))
    protocol = coverage["protocol_history_coverage"]
    assert protocol["page_count"] == 2
    assert protocol["balancer_v2_swap_count"] == 3
    assert protocol["balancer_v2_liquidity_row_count"] == 4
    assert protocol["balancer_v2_pool_balance_changed_event_count"] == 2
    assert protocol["balancer_v2_pool_balance_managed_event_count"] == 2
    assert protocol["scanned_log_count"] == 10
    assert protocol["scanned_block_start"] == 50
    assert protocol["scanned_block_end"] == 149
