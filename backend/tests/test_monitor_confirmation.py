from app.intel.finality import confirmation_evidence, supports_height_depth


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
    mismatch = confirmation_evidence("tron", "ACCOUNT", {"status": "confirmed", "block": 900}, 899)
    assert mismatch["status"] == "height_mismatch"
    assert mismatch["confirmations"] is None
    assert "may explain" in mismatch["note"]


def test_unverified_network_height_models_are_explicitly_unavailable():
    assert not supports_height_depth("solana", "ACCOUNT")
    result = confirmation_evidence("solana", "ACCOUNT", {"status": "confirmed", "block": 20}, 25)
    assert result["status"] == "not_available"
    assert result["confirmations"] is None
