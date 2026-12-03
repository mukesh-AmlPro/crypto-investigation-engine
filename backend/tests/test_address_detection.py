import pytest

from app.blockchain.address_detection import detect_address_networks
from app.blockchain.networks import get_network_catalog


def test_catalog_has_23_networks_and_eleven_implemented_adapters():
    catalog = get_network_catalog()
    assert len(catalog) == 23
    assert {item["id"] for item in catalog if item["adapter_implemented"]} == {
        "solana", "xrp-ledger",
        "bitcoin", "ethereum", "tron", "bnb-smart-chain", "polygon",
        "arbitrum-one", "optimism", "avalanche-c", "base", "sonic",
    }


def test_evm_address_returns_all_possible_evm_candidates_without_guessing_chain():
    result = detect_address_networks("0x" + "a" * 40)
    assert result["match_type"] == "evm_address"
    assert result["candidate_count"] == 8
    assert result["requires_network_selection"] is True
    assert result["investigation_ready"] is False
    assert all(candidate["implemented"] for candidate in result["candidates"])


def test_tron_address_is_checksum_validated():
    result = detect_address_networks("TJRabPrwbZy45sbavfcjinPJC18kjpRTv8")
    assert result["candidate_count"] == 1
    assert result["candidates"][0]["id"] == "tron"
    assert result["confidence"] == "checksum_validated"


def test_empty_address_is_rejected():
    with pytest.raises(ValueError):
        detect_address_networks(" ")


def test_unrecognised_address_does_not_guess_a_network():
    result = detect_address_networks("not-a-wallet-address")
    assert result["candidate_count"] == 0
    assert result["investigation_ready"] is False


def test_solana_address_is_detected_as_implemented():
    result = detect_address_networks("11111111111111111111111111111111")
    assert result["match_type"] == "solana_base58_public_key"
    assert result["investigation_ready"] is True
    assert result["candidates"][0]["implementation_status"] == "implemented"


def test_xrp_classic_address_is_checksum_validated_and_implemented():
    result = detect_address_networks("rG1QQv2nh2gr7RCZ1P8YYcBUKCCN633jCn")
    assert result["match_type"] == "xrp_classic_base58check"
    assert result["investigation_ready"] is True
    assert result["candidates"][0]["id"] == "xrp-ledger"
