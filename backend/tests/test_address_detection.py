import pytest

from app.blockchain.address_detection import detect_address_networks
from app.blockchain.networks import get_network_catalog


def test_catalog_has_more_than_twenty_networks_but_only_three_adapters():
    catalog = get_network_catalog()
    assert len(catalog) == 23
    assert {item["id"] for item in catalog if item["adapter_implemented"]} == {
        "bitcoin", "ethereum", "tron"
    }


def test_evm_address_returns_all_evm_candidates_instead_of_guessing_chain():
    result = detect_address_networks("0x" + "a" * 40)
    assert result["match_type"] == "evm_address"
    assert result["candidate_count"] == 8
    assert result["requires_network_selection"] is True
    assert result["investigation_ready"] is False
    assert {item["id"] for item in result["candidates"]} >= {
        "ethereum", "bnb-smart-chain", "polygon", "base"
    }


def test_tron_address_is_checksum_validated():
    # Known-format test address with a valid TRON Base58Check checksum.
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
