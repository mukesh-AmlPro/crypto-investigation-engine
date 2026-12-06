import pytest

from app.blockchain.address_detection import detect_address_networks
from app.blockchain.networks import get_network_catalog


def test_catalog_has_20_enabled_networks_all_with_adapters():
    catalog = get_network_catalog()
    assert len(catalog) == 35  # base, polkadot, monero disabled by default (code kept)
    assert all(item["adapter_implemented"] for item in catalog)
    assert not {"base", "polkadot", "monero"} & {item["id"] for item in catalog}


def test_evm_address_returns_all_possible_evm_candidates_without_guessing_chain():
    result = detect_address_networks("0x" + "a" * 40)
    assert result["match_type"] == "evm_address"
    assert result["candidate_count"] == 22  # 23 EVM networks, Base disabled by default
    assert "base" not in {c["id"] for c in result["candidates"]}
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
