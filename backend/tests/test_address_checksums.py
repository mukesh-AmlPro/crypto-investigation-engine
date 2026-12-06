"""Checksum validation for EVM (EIP-55) and Monero (Keccak-256)."""
import pytest


def test_evm_validation_enforces_eip55_checksum_on_mixed_case():
    from app.chains.validation import InvalidAddress, validate
    # EIP-55 specification vectors.
    for address in ("0x52908400098527886E0F7030069857D2E4169EE7", "0x8617E340B3D01FA5F11F306F4090FD50E238070D",
                    "0xde709f2102306220921060314715629080e2fb77", "0x27b1fdb04752bbc536007a920d24acb045561c26",
                    "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed", "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359"):
        assert validate("polygon", address) == address.lower()
    for bad in ("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeD", "0xfb6916095ca1df60bB79Ce92cE3Ea74c37c5d359"):
        with pytest.raises(InvalidAddress, match="EIP-55"):
            validate("ethereum", bad)


def test_monero_validation_verifies_keccak_checksum():
    from app.chains.validation import InvalidAddress, validate
    real = "888tNkZrPN6JsEgekjMnABU4TBzc2Dt29EPAvkRxbANsAnjyPbb3iQ1YBRk1UXcdRsiKc9dhwMVgN5S9cQUiyoogDavup3H"
    assert validate("monero", real) == real
    for bad in (real[:40] + "c" + real[41:], "4" + "A" * 94):  # real[40] is "b"
        with pytest.raises(InvalidAddress):
            validate("monero", bad)
