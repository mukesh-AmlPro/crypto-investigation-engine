import pytest

from app.intel.finality import UTXO_HEIGHT_NETWORKS, confirmation_evidence, supports_height_depth


def test_height_confirmation_depth_is_observed_not_finality():
    result = confirmation_evidence("ethereum", "EVM", {"status": "confirmed", "block": 100}, 107)
    assert result["status"] == "observed"
    assert result["confirmations"] == 8
    assert "does not establish protocol finality" in result["note"]


def test_hex_evm_heights_are_parsed_without_accepting_bad_values():
    result = confirmation_evidence("base", "EVM", {"status": "success", "block": "0x10"}, "0x13")
    assert result["confirmations"] == 4
    missing = confirmation_evidence("base", "EVM", {"status": "confirmed", "block": "not-a-height"}, 20)
    assert missing["status"] == "unknown"
    assert missing["confirmations"] is None


def test_pending_is_zero_and_reorg_or_lag_mismatch_is_not_claimed_as_final():
    pending = confirmation_evidence("bitcoin", "UTXO", {"status": "pending"}, 900)
    assert pending["status"] == "pending" and pending["confirmations"] == 0
    mismatch = confirmation_evidence("tron", "Account", {"status": "confirmed", "block": 900}, 899)
    assert mismatch["status"] == "height_mismatch"
    assert mismatch["confirmations"] is None
    assert "may explain" in mismatch["note"]


def test_unverified_network_height_models_are_explicitly_unavailable():
    assert not supports_height_depth("solana", "ACCOUNT")
    result = confirmation_evidence("solana", "ACCOUNT", {"status": "confirmed", "block": 20}, 25)
    assert result["status"] == "not_available"
    assert result["confirmations"] is None

def test_height_support_requires_registered_network_and_matching_family():
    from app.chains.evm import EVM_CONFIG
    from app.chains.registry import ALL_NETWORKS, get_adapter

    supported = set(EVM_CONFIG) | set(UTXO_HEIGHT_NETWORKS) | {"tron"}
    assert all(
        supports_height_depth(network, get_adapter(network, include_disabled=True).family)
        == (network in supported)
        for network in ALL_NETWORKS
    )
    assert not supports_height_depth("solana", "EVM")
    assert not supports_height_depth("ethereum", "UTXO")
    assert not supports_height_depth("bitcoin", "EVM")
    assert not supports_height_depth("tron", "UTXO")
    assert not supports_height_depth("unregistered-network", "EVM")


@pytest.mark.parametrize(
    ("inclusion", "head"),
    [
        (True, 20),
        (False, 20),
        (1.5, 20),
        (-1, 20),
        ("-1", 20),
        ("01", 20),
        ("0x", 20),
        ("0X10", "0x14"),
        (" 10 ", "20"),
        ("10", -1),
        ("10", "1.5"),
        ("9" * 79, 100),
        ("0x" + "f" * 65, "0x" + "f" * 65),
        (1 << 256, (1 << 256) - 1),
        (str(1 << 256), str((1 << 256) - 1)),
    ],
)
def test_noncanonical_or_negative_heights_remain_unknown(inclusion, head):
    result = confirmation_evidence(
        "ethereum", "EVM", {"status": "confirmed", "block": inclusion}, head
    )
    assert result["status"] == "unknown"
    assert result["confirmations"] is None


def test_large_nonnegative_integer_heights_are_exact():
    inclusion = 2**80 + 17
    latest = inclusion + 9
    result = confirmation_evidence(
        "ethereum", "EVM",
        {"status": "confirmed", "block": str(inclusion)},
        str(latest),
    )
    assert result["status"] == "observed"
    assert result["inclusion_block"] == inclusion
    assert result["latest_block"] == latest
    assert result["confirmations"] == 10


def test_canonical_zero_and_hex_uppercase_digits_are_supported():
    zero = confirmation_evidence(
        "ethereum", "EVM", {"status": "confirmed", "block": "0"}, "0xA"
    )
    assert zero["status"] == "observed"
    assert zero["confirmations"] == 11


def test_uint256_maximum_height_is_supported():
    maximum = (1 << 256) - 1
    result = confirmation_evidence(
        "ethereum", "EVM", {"status": "confirmed", "block": maximum - 1}, maximum
    )
    assert result["status"] == "observed"
    assert result["confirmations"] == 2
