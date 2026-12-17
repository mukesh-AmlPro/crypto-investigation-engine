"""Offline contract tests for declared capabilities on every registered adapter."""
import json

from app.chains.base import ChainAdapter
from scripts.capability_contracts import build_matrix, inspect_adapter


def test_registered_network_capability_contract_matrix():
    matrix = build_matrix()

    assert matrix["evidence_kind"] == "offline_adapter_declaration_contracts"
    assert matrix["status"] == "PASS"
    assert matrix["registered_network_count"] == matrix["expected_registered_network_count"] == 40
    assert len({row["network"] for row in matrix["networks"]}) == 40
    assert {row["network"] for row in matrix["networks"] if not row["default_enabled"]} == {
        "base", "polkadot", "monero"
    }
    for network in matrix["networks"]:
        assert network["adapter_id"] == network["network"]
        assert network["capability_contracts"]
        assert all(item["status"] == "PASS" for item in network["capability_contracts"])
        assert all(item["evidence_kind"] == "adapter_contract" for item in network["capability_contracts"])
    # The artifact is safe to publish: it contains no provider endpoints, addresses, or credentials.
    serialized = json.dumps(matrix)
    assert "http://" not in serialized and "https://" not in serialized
    assert "AMLPRO_" not in serialized


def test_unimplemented_or_unknown_declared_capability_fails_contract():
    class InvalidAdapter(ChainAdapter):
        id = "test-network"
        family = "Test"
        capabilities = ("validate", "block", "future_capability")

    result = inspect_adapter("test-network", InvalidAdapter())
    assert result["status"] == "FAIL"
    contracts = {item["capability"]: item["status"] for item in result["capability_contracts"]}
    assert contracts == {"validate": "PASS", "block": "FAIL", "future_capability": "FAIL"}
    assert result["unknown_capabilities"] == ["future_capability"]
