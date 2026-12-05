import asyncio
from contextlib import nullcontext

import pytest
from fastapi import HTTPException

from app.intel import routes


MANAGER = "0x" + "aa" * 20
SENDER = "0x" + "11" * 20
TOKEN = "0x" + "22" * 20
ZERO = "0x" + "00" * 20
POOL_ID = "0x" + "ab" * 32


def topic_address(address):
    return "0x" + "0" * 24 + address[2:]


def word(value):
    return format(value % (2**256), "064x")


def make_logs():
    return [
        {
            "address": MANAGER,
            "topics": [routes.V4_INITIALIZE_TOPIC if hasattr(routes, "V4_INITIALIZE_TOPIC") else "0xdd466e674ea557f56295e2d0218a125ea4b4f0f6f3307b95f85e6110838d6438",
                       POOL_ID, topic_address(ZERO), topic_address(TOKEN)],
            "data": "0x" + word(3000) + word(60) + word(0) + word(2**96) + word(0),
            "logIndex": "0x1", "blockNumber": "0x10",
        },
        {
            "address": MANAGER,
            "topics": ["0xf208f4912782fd25c7f114ca3723a2d5dd6f3bcc3ac8db5af63baa85f711d5ec",
                       POOL_ID, topic_address(SENDER)],
            "data": "0x" + word(-120) + word(120) + word(500) + word(1),
            "logIndex": "0x2", "blockNumber": "0x10",
        },
        {
            "address": MANAGER,
            "topics": ["0x40e9cecb9f5f1f1c5b9c97dec2917b7ee92e57ba5563708daca94dd84ad7112f",
                       POOL_ID, topic_address(SENDER)],
            "data": "0x" + word(-5) + word(7) + word(2**96) + word(123) + word(0) + word(3000),
            "logIndex": "0x3", "blockNumber": "0x10",
        },
    ]


class FakeEVM:
    def __init__(self, logs):
        self.logs = logs
        self.calls = []

    async def rpc(self, method, params, cache=False):
        self.calls.append((method, params, cache))
        assert method == "eth_getLogs"
        return self.logs


def patch_route_dependencies(monkeypatch, adapter):
    monkeypatch.setattr(routes, "EVMChain", FakeEVM)
    monkeypatch.setattr(routes, "get_adapter", lambda network: adapter)
    monkeypatch.setattr(routes, "connect", lambda: nullcontext(None))
    monkeypatch.setattr(routes.sanctions, "screen_address",
                        lambda db, network, address: {"classification": "No match found"})
    monkeypatch.setattr(routes, "labels_for", lambda db, network, parties, tenant: {})
    monkeypatch.setattr(routes.audit, "record_standalone", lambda *args, **kwargs: None)


def test_pool_history_decodes_v4_events_links_currency_and_screens_parties(monkeypatch):
    adapter = FakeEVM(make_logs())
    patch_route_dependencies(monkeypatch, adapter)

    result = asyncio.run(routes.evm_v4_pool_history(
        network="ethereum", pool_manager=MANAGER, pool_id=POOL_ID,
        from_block=10, to_block=20, user={"tenant_id": "default", "id": "u1"},
    ))

    assert adapter.calls[0][0] == "eth_getLogs"
    filter_args = adapter.calls[0][1][0]
    assert filter_args["address"] == MANAGER
    assert filter_args["topics"][1] == POOL_ID
    assert len(result["swaps"]) == 1
    assert result["swaps"][0]["currency0"] == ZERO
    assert result["swaps"][0]["currency1"] == TOKEN
    assert result["swaps"][0]["currency_resolution_status"] == "pool_history_initialize_event"
    assert result["swaps"][0]["recipient"] is None
    assert len(result["liquidity_events"]) == 1
    assert len(result["pool_initializations"]) == 1
    addresses = {p["address"] for p in result["parties"]}
    assert MANAGER in addresses and SENDER in addresses and TOKEN in addresses
    assert ZERO not in addresses
    assert result["truncated"] is False


def test_pool_history_rejects_invalid_pool_id_and_oversized_block_range(monkeypatch):
    with pytest.raises(HTTPException) as invalid:
        asyncio.run(routes.evm_v4_pool_history(
            network="ethereum", pool_manager=MANAGER, pool_id="0x1234",
            from_block=1, to_block=2, user={"tenant_id": "default"},
        ))
    assert invalid.value.status_code == 422

    with pytest.raises(HTTPException) as wide:
        asyncio.run(routes.evm_v4_pool_history(
            network="ethereum", pool_manager=MANAGER, pool_id=POOL_ID,
            from_block=1, to_block=2001, user={"tenant_id": "default"},
        ))
    assert wide.value.status_code == 422


def test_pool_history_caps_logs_and_reports_truncation(monkeypatch):
    logs = [{"address": MANAGER, "topics": ["0x" + "ff" * 32], "data": "0x"} for _ in range(501)]
    adapter = FakeEVM(logs)
    patch_route_dependencies(monkeypatch, adapter)

    result = asyncio.run(routes.evm_v4_pool_history(
        network="ethereum", pool_manager=MANAGER, pool_id=POOL_ID,
        from_block=1, to_block=10, user={"tenant_id": "default"},
    ))

    assert result["logs_inspected"] == 500
    assert result["logs_returned_by_provider"] == 501
    assert result["truncated"] is True


def test_pool_history_rejects_non_evm_adapter(monkeypatch):
    class NonEVM:
        pass

    monkeypatch.setattr(routes, "get_adapter", lambda network: NonEVM())
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes.evm_v4_pool_history(
            network="bitcoin", pool_manager=MANAGER, pool_id=POOL_ID,
            from_block=1, to_block=2, user={"tenant_id": "default"},
        ))
    assert error.value.status_code == 400
