import pytest
from fastapi.testclient import TestClient

from app.chains import capability_contracts
from app.main import app


@pytest.fixture(autouse=True)
def reset_contract_matrix_cache():
    capability_contracts.public_contract_matrix.cache_clear()
    yield
    capability_contracts.public_contract_matrix.cache_clear()


def test_public_contract_matrix_projects_safe_structural_fields(monkeypatch):
    monkeypatch.setattr(capability_contracts, "build_matrix", lambda: {
        "schema_version": 1,
        "evidence_kind": "offline_adapter_declaration_contracts",
        "registered_network_count": 1,
        "status": "PASS",
        "networks": [{
            "network": "bitcoin",
            "default_enabled": True,
            "declared_capabilities": ["validate", "balance"],
            "status": "PASS",
            "capability_contracts": [
                {"capability": "validate", "method": "validate", "status": "PASS",
                 "implementation": "app.adapter.validate", "evidence_kind": "adapter_contract"},
                {"capability": "balance", "method": "balance", "status": "PASS",
                 "implementation": "app.adapter.balance", "evidence_kind": "adapter_contract"},
            ],
            "adapter_id": "bitcoin",
            "family": "UTXO",
            "sources": [{"url": "https://provider.invalid/?key=PRIVATE_SENTINEL"}],
            "error_type": "PrivateImplementationDetail",
        }],
    })

    response = TestClient(app).get("/api/v1/chains/capability-contracts")

    assert response.status_code == 200
    payload = response.json()
    assert payload["evidence_kind"] == "adapter_contract"
    assert payload["verification"] == "runtime_structural_inspection"
    assert payload["registered_network_count"] == 1
    row = payload["networks"][0]
    assert row == {
        "network": "bitcoin",
        "default_enabled": True,
        "declared_capabilities": ["validate", "balance"],
        "adapter_contract_status": "PASS",
        "capability_contracts": [
            {"capability": "validate", "status": "PASS", "evidence_kind": "adapter_contract"},
            {"capability": "balance", "status": "PASS", "evidence_kind": "adapter_contract"},
        ],
    }
    assert "PRIVATE_SENTINEL" not in repr(payload)
    assert "provider.invalid" not in repr(payload)
    assert "implementation" not in repr(payload)
    assert "error_type" not in repr(payload)
    assert "live_provider_status" not in payload


def test_contract_inspection_uses_adapter_structure_without_calling_methods(monkeypatch):
    calls = []

    class Adapter:
        capabilities = ("validate", "balance")
        family = "TEST"

        def __init__(self, network):
            self.id = network
            self.sources = [{"url": "https://provider.invalid/?key=PRIVATE_SENTINEL"}]

        def validate(self, address):
            raise AssertionError("contract inspection must not call adapter methods")

        async def balance(self, address):
            raise AssertionError("contract inspection must not call adapter methods")

    def get_adapter(network, *, include_disabled=False):
        assert include_disabled is True
        calls.append(network)
        return Adapter(network)

    monkeypatch.setattr(capability_contracts, "ALL_NETWORKS", ["testnet", "private-testnet"])
    monkeypatch.setattr(capability_contracts, "DEFAULT_DISABLED_NETWORKS", {"private-testnet"})
    monkeypatch.setattr(capability_contracts, "get_adapter", get_adapter)

    response = TestClient(app).get("/api/v1/chains/capability-contracts")

    assert response.status_code == 200
    payload = response.json()
    assert calls == ["testnet", "private-testnet"]
    assert payload["registered_network_count"] == 2
    assert payload["evidence_kind"] == "adapter_contract"
    assert [row["adapter_contract_status"] for row in payload["networks"]] == ["PASS", "PASS"]
    assert [row["default_enabled"] for row in payload["networks"]] == [True, False]
    assert all(row["capability_contracts"] for row in payload["networks"])
    assert "PRIVATE_SENTINEL" not in repr(payload)
    assert "provider.invalid" not in repr(payload)



def test_public_contract_endpoint_covers_all_registered_adapters_without_provider_data():
    response = TestClient(app).get("/api/v1/chains/capability-contracts")

    assert response.status_code == 200
    payload = response.json()
    assert payload["registered_network_count"] == 40
    assert len(payload["networks"]) == 40
    assert payload["evidence_kind"] == "adapter_contract"
    assert payload["verification"] == "runtime_structural_inspection"
    assert all(set(row) == {
        "network", "default_enabled", "declared_capabilities",
        "adapter_contract_status", "capability_contracts",
    } for row in payload["networks"])
    serialized = repr(payload)
    assert "http://" not in serialized and "https://" not in serialized
    assert "AMLPRO_" not in serialized
    assert "implementation" not in serialized
    assert "source_url" not in serialized



def test_contract_matrix_is_cached_for_repeated_public_reads(monkeypatch):
    calls = []

    def build_once():
        calls.append(1)
        return {
            "schema_version": 1,
            "evidence_kind": "offline_adapter_declaration_contracts",
            "registered_network_count": 0,
            "status": "FAIL",
            "networks": [],
        }

    monkeypatch.setattr(capability_contracts, "build_matrix", build_once)
    first = capability_contracts.public_contract_matrix()
    second = capability_contracts.public_contract_matrix()

    assert first == second
    assert calls == [1]


def test_public_contract_endpoint_preserves_unverified_status_without_calling_it_fail(monkeypatch):
    monkeypatch.setattr(capability_contracts, "build_matrix", lambda: {
        "schema_version": 1,
        "evidence_kind": "offline_adapter_declaration_contracts",
        "registered_network_count": 1,
        "status": "PARTIAL",
        "networks": [{
            "network": "testnet",
            "default_enabled": True,
            "declared_capabilities": ["balance", "trace"],
            "status": "PARTIAL",
            "capability_contracts": [
                {"capability": "balance", "method": "balance", "status": "PASS",
                 "implementation": "internal.adapter.balance", "evidence_kind": "adapter_contract"},
                {"capability": "trace", "method": None, "status": "UNVERIFIED",
                 "implementation": None, "evidence_kind": "adapter_contract"},
            ],
        }],
    })

    response = TestClient(app).get("/api/v1/chains/capability-contracts")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "PARTIAL"
    assert payload["networks"][0]["adapter_contract_status"] == "PARTIAL"
    assert payload["networks"][0]["capability_contracts"] == [
        {"capability": "balance", "status": "PASS", "evidence_kind": "adapter_contract"},
        {"capability": "trace", "status": "UNVERIFIED", "evidence_kind": "adapter_contract"},
    ]
