import asyncio
from unittest.mock import AsyncMock

import pytest

from app.chains.base import NotSupported
from app.intel import evm_contract


ADDRESS = "0x" + "11" * 20
IMPLEMENTATION = "0x" + "22" * 20
ADMIN = "0x" + "33" * 20
BEACON = "0x" + "44" * 20


def word_address(address):
    return "0x" + "0" * 24 + address[2:]


class FakeEVM:
    family = "EVM"
    id = "ethereum"
    rpc_url = "https://rpc.example.test"

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def validate(self, address):
        return address.lower()

    async def rpc(self, method, params, cache=True):
        self.calls.append((method, params))
        if method == "eth_getStorageAt":
            key = (method, params[1])
        elif method == "eth_getCode":
            key = (method, params[0])
        else:
            key = (method, params[0].get("data"))
        return self.responses.get(key, self.responses.get(method))

    def provenance(self, url=None):
        return {"source": "TEST RPC", "source_url": url or self.rpc_url, "retrieved_at": "2026-12-05T00:00:00Z"}


def test_contract_inspection_detects_eip1967_implementation_and_admin(monkeypatch):
    responses = {
        "eth_getCode": "0x6001600055",
        ("eth_getStorageAt", evm_contract.EIP1967_IMPLEMENTATION_SLOT): word_address(IMPLEMENTATION),
        ("eth_getStorageAt", evm_contract.EIP1967_ADMIN_SLOT): word_address(ADMIN),
        ("eth_getStorageAt", evm_contract.EIP1967_BEACON_SLOT): "0x" + "0" * 64,
        ("eth_getCode", IMPLEMENTATION): "0x6002600055",
        ("eth_call", "0x06fdde03"): "0x",
        ("eth_call", "0x95d89b41"): "0x",
        ("eth_call", "0x313ce567"): "0x" + format(6, "064x"),
        ("eth_call", "0x18160ddd"): "0x" + format(123456, "064x"),
    }
    fake = FakeEVM(responses)
    monkeypatch.setattr(evm_contract, "get_adapter", lambda network: fake)

    result = asyncio.run(evm_contract.inspect_contract("ethereum", ADDRESS))

    assert result["is_contract"] is True
    assert result["code_bytes"] == 5
    assert result["proxy"]["detected"] is True
    assert result["proxy"]["kind"] == "EIP-1967 implementation slot"
    assert result["proxy"]["implementation"] == IMPLEMENTATION
    assert result["proxy"]["admin"] == ADMIN
    assert result["proxy"]["implementation_code_bytes"] == 5
    assert result["metadata"]["decimals"] == 6
    assert result["metadata"]["total_supply_raw"] == "123456"
    assert result["source"] == "TEST RPC"


def test_contract_inspection_detects_eip1167_minimal_proxy(monkeypatch):
    runtime = "0x363d3d373d3d3d363d73" + IMPLEMENTATION[2:] + "5af43d82803e903d91602b57fd5bf3"
    fake = FakeEVM({
        "eth_getCode": runtime,
        ("eth_getStorageAt", evm_contract.EIP1967_IMPLEMENTATION_SLOT): "0x" + "0" * 64,
        ("eth_getStorageAt", evm_contract.EIP1967_ADMIN_SLOT): "0x" + "0" * 64,
        ("eth_getStorageAt", evm_contract.EIP1967_BEACON_SLOT): "0x" + "0" * 64,
        ("eth_getCode", IMPLEMENTATION): "0x6001",
        ("eth_call", "0x06fdde03"): None,
        ("eth_call", "0x95d89b41"): None,
        ("eth_call", "0x313ce567"): None,
        ("eth_call", "0x18160ddd"): None,
    })
    monkeypatch.setattr(evm_contract, "get_adapter", lambda network: fake)

    result = asyncio.run(evm_contract.inspect_contract("ethereum", ADDRESS))

    assert result["proxy"]["kind"] == "EIP-1167 minimal proxy"
    assert result["proxy"]["implementation"] == IMPLEMENTATION


def test_contract_inspection_returns_non_contract_for_empty_code(monkeypatch):
    fake = FakeEVM({"eth_getCode": "0x"})
    monkeypatch.setattr(evm_contract, "get_adapter", lambda network: fake)

    result = asyncio.run(evm_contract.inspect_contract("ethereum", ADDRESS))

    assert result["is_contract"] is False
    assert result["code_bytes"] == 0
    assert not any(method == "eth_getStorageAt" for method, _ in fake.calls)


def test_contract_inspection_rejects_non_evm_network(monkeypatch):
    fake = FakeEVM({"eth_getCode": "0x6001"})
    fake.family = "UTXO"
    monkeypatch.setattr(evm_contract, "get_adapter", lambda network: fake)

    with pytest.raises(NotSupported):
        asyncio.run(evm_contract.inspect_contract("bitcoin", ADDRESS))



def test_contract_inspection_tolerates_malformed_optional_metadata(monkeypatch):
    fake = FakeEVM({
        "eth_getCode": "0x6001",
        ("eth_getStorageAt", evm_contract.EIP1967_IMPLEMENTATION_SLOT): "0x" + "0" * 64,
        ("eth_getStorageAt", evm_contract.EIP1967_ADMIN_SLOT): "0x" + "0" * 64,
        ("eth_getStorageAt", evm_contract.EIP1967_BEACON_SLOT): "0x" + "0" * 64,
        ("eth_call", "0x06fdde03"): "0xzz",
        ("eth_call", "0x95d89b41"): "0x123",
        ("eth_call", "0x313ce567"): "0x" + format(999, "064x"),
        ("eth_call", "0x18160ddd"): "0x" + "0" * 64,
    })
    monkeypatch.setattr(evm_contract, "get_adapter", lambda network: fake)

    result = asyncio.run(evm_contract.inspect_contract("ethereum", ADDRESS))

    assert result["metadata"]["name"] is None
    assert result["metadata"]["symbol"] is None
    assert result["metadata"]["decimals"] is None
    assert result["proxy"]["slot_reads"] == {
        "implementation": "available", "admin": "available", "beacon": "available"
    }
