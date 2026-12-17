"""Offline contract tests for declared capabilities on every registered adapter."""
import json

from app.chains.base import ChainAdapter
from scripts.capability_contracts import build_matrix, inspect_adapter


def test_registered_network_capability_contract_matrix():
    matrix = build_matrix()

    assert matrix["evidence_kind"] == "offline_adapter_declaration_contracts"
    assert matrix["registered_network_count"] == matrix["expected_registered_network_count"] == 40
    assert len({row["network"] for row in matrix["networks"]}) == 40
    assert {row["network"] for row in matrix["networks"] if not row["default_enabled"]} == {
        "base", "polkadot", "monero"
    }
    for network in matrix["networks"]:
        assert network["adapter_id"] == network["network"]
        assert network["capability_contracts"]
        assert all(item["evidence_kind"] == "adapter_contract" for item in network["capability_contracts"])
        assert all(
            item["status"] in {"PASS", "UNVERIFIED"}
            for item in network["capability_contracts"]
        )
        assert all(
            item["status"] == "UNVERIFIED"
            for item in network["capability_contracts"]
            if item["method"] is None
        )
    has_unmapped = any(
        item["status"] == "UNVERIFIED"
        for row in matrix["networks"]
        for item in row["capability_contracts"]
    )
    assert matrix["status"] == ("PARTIAL" if has_unmapped else "PASS")
    serialized = json.dumps(matrix)
    assert "http://" not in serialized and "https://" not in serialized
    assert "AMLPRO_" not in serialized


def test_mapped_contract_failure_is_distinct_from_unmapped_declaration():
    class InvalidAdapter(ChainAdapter):
        id = "test-network"
        family = "Test"
        capabilities = ("validate", "block", "future_capability")

    result = inspect_adapter("test-network", InvalidAdapter())
    assert result["status"] == "FAIL"
    contracts = {item["capability"]: item["status"] for item in result["capability_contracts"]}
    assert contracts == {
        "validate": "PASS",
        "block": "FAIL",
        "future_capability": "UNVERIFIED",
    }
    assert result["unknown_capabilities"] == ["future_capability"]


def test_unmapped_only_declaration_is_unverified_and_partial():
    class NotMappedAdapter(ChainAdapter):
        id = "test-network"
        family = "Test"
        capabilities = ("future_capability",)

    result = inspect_adapter("test-network", NotMappedAdapter())
    assert result["status"] == "PARTIAL"
    assert result["capability_contracts"] == [{
        "capability": "future_capability",
        "method": None,
        "status": "UNVERIFIED",
        "implementation": None,
        "evidence_kind": "adapter_contract",
    }]
    assert result["unknown_capabilities"] == ["future_capability"]
