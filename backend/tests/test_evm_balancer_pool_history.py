import asyncio
from contextlib import nullcontext

import pytest
from fastapi import HTTPException

from app.intel import routes
from app.intel.evm_balancer import (
    POOL_BALANCE_CHANGED_TOPIC, POOL_BALANCE_MANAGED_TOPIC,
    POOL_REGISTERED_TOPIC, TOKENS_REGISTERED_TOPIC,
)
from app.intel.evm_defi import BALANCER_V2_SWAP_TOPIC


VAULT = "0x" + "aa" * 20
POOL_ID = "0x" + "ab" * 32
WALLET = "0x" + "11" * 20
TOKEN0 = "0x" + "22" * 20
TOKEN1 = "0x" + "33" * 20
POOL_ADDRESS = "0x" + "44" * 20
MANAGER = "0x" + "55" * 20


def word(value):
    return format(value % (1 << 256), "064x")


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def addr_word(address):
    return word(int(address, 16))


def balance_changed_data():
    tokens_offset = 96
    deltas_offset = 160
    fees_offset = 224
    return "0x" + "".join([
        word(tokens_offset), word(deltas_offset), word(fees_offset),
        word(1), addr_word(TOKEN0),
        word(1), word(100),
        word(1), word(2),
    ])


def tokens_registered_data():
    tokens_offset = 64
    managers_offset = 128
    return "0x" + "".join([
        word(tokens_offset), word(managers_offset),
        word(1), addr_word(TOKEN0),
        word(1), addr_word(MANAGER),
    ])


def make_logs():
    return [
        {"address": VAULT, "topics": [BALANCER_V2_SWAP_TOPIC, POOL_ID, topic_address(TOKEN0), topic_address(TOKEN1)],
         "data": "0x" + word(100) + word(90), "logIndex": "0x1"},
        {"address": VAULT, "topics": [POOL_BALANCE_CHANGED_TOPIC, POOL_ID, topic_address(WALLET)],
         "data": balance_changed_data(), "logIndex": "0x2"},
        {"address": VAULT, "topics": [POOL_BALANCE_MANAGED_TOPIC, POOL_ID, topic_address(MANAGER), topic_address(TOKEN0)],
         "data": "0x" + word(-5) + word(7), "logIndex": "0x3"},
        {"address": VAULT, "topics": [POOL_REGISTERED_TOPIC, POOL_ID, topic_address(POOL_ADDRESS)],
         "data": "0x" + word(1), "logIndex": "0x4"},
        {"address": VAULT, "topics": [TOKENS_REGISTERED_TOPIC, POOL_ID],
         "data": tokens_registered_data(), "logIndex": "0x5"},
    ]


class FakeEVM:
    def __init__(self, logs):
        self.logs = logs
        self.calls = []

    async def rpc(self, method, params, cache=False):
        self.calls.append((method, params, cache))
        assert method == "eth_getLogs"
        return self.logs


def patch_route(monkeypatch, adapter):
    monkeypatch.setattr(routes, "EVMChain", FakeEVM)
    monkeypatch.setattr(routes, "get_adapter", lambda network: adapter)
    monkeypatch.setattr(routes, "connect", lambda: nullcontext(None))
    monkeypatch.setattr(routes.sanctions, "screen_address",
                        lambda db, network, address: {"classification": "No match found"})
    monkeypatch.setattr(routes, "labels_for", lambda db, network, parties, tenant: {})
    monkeypatch.setattr(routes.audit, "record_standalone", lambda *args, **kwargs: None)


def test_balancer_pool_history_decodes_events_and_screens_pool_parties(monkeypatch):
    adapter = FakeEVM(make_logs())
    patch_route(monkeypatch, adapter)

    result = asyncio.run(routes.balancer_v2_pool_history(
        network="ethereum", vault=VAULT, pool_id=POOL_ID,
        from_block=100, to_block=200, user={"tenant_id": "default", "id": "u1"},
    ))

    query = adapter.calls[0][1][0]
    assert query["address"] == VAULT
    assert query["topics"][1] == POOL_ID
    assert len(result["swaps"]) == 1
    assert result["swaps"][0]["event_shape"] == "Balancer-V2-compatible"
    assert len(result["liquidity_events"]) == 2
    assert len(result["registry_events"]) == 2
    parties = {row["address"] for row in result["parties"]}
    assert {VAULT, TOKEN0, TOKEN1, WALLET, MANAGER, POOL_ADDRESS}.issubset(parties)
    assert result["truncated"] is False


def test_balancer_pool_history_validates_pool_id_range_and_adapter(monkeypatch):
    with pytest.raises(HTTPException) as invalid:
        asyncio.run(routes.balancer_v2_pool_history(
            network="ethereum", vault=VAULT, pool_id="0x1234",
            from_block=1, to_block=2, user={"tenant_id": "default"},
        ))
    assert invalid.value.status_code == 422

    with pytest.raises(HTTPException) as wide:
        asyncio.run(routes.balancer_v2_pool_history(
            network="ethereum", vault=VAULT, pool_id=POOL_ID,
            from_block=1, to_block=2001, user={"tenant_id": "default"},
        ))
    assert wide.value.status_code == 422

    class NonEVM:
        pass

    monkeypatch.setattr(routes, "get_adapter", lambda network: NonEVM())
    with pytest.raises(HTTPException) as not_evm:
        asyncio.run(routes.balancer_v2_pool_history(
            network="bitcoin", vault=VAULT, pool_id=POOL_ID,
            from_block=1, to_block=2, user={"tenant_id": "default"},
        ))
    assert not_evm.value.status_code == 400
