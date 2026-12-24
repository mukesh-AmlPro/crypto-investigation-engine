"""S2.7.01: on every network whose address format has a checksum, a single wrong character is refused."""
import base64
import zlib

import pytest

from app.chains.health import _sample
from app.chains.registry import ORDER
from app.chains.validation import FORMAT_ONLY, InvalidAddress, VALIDATORS, b58decode, b58encode, crc16_xmodem, validate

LETTERS = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz0lIO"
BYRON = ("Ae2tdPwUPEZFRbyhz3cpfC2CumGzNkFBN2L42rcUc2yjQpEkxDbkPodpMAi",
         "DdzFFzCqrhsfZHjaBunVySZBU8i9Zom7Gujham6Jz8scCcAdkDmEbD9XSdXKdBiPoa1fjgL4ksGjQXD8ZkSNHGJfT25ieA9rWNCSA5qc")


def accepted_mistakes(network, address):
    base, out = validate(network, address), []
    for i, char in enumerate(address):
        for other in LETTERS[(i * 7) % 5::5]:
            if other != char:
                changed = address[:i] + other + address[i + 1:]
                try:
                    if validate(network, changed) != base:
                        out.append(changed)
                except InvalidAddress:
                    pass
    return out


@pytest.mark.parametrize("network", [n for n in ORDER if n not in FORMAT_ONLY])
def test_a_wrong_character_is_refused(network):
    address = _sample(network)
    assert address and VALIDATORS[network]
    assert accepted_mistakes(network, address) == []


@pytest.mark.parametrize("address", BYRON)
def test_byron_addresses_are_checked_with_their_crc(address):
    assert validate("cardano", address) == address
    assert accepted_mistakes("cardano", address) == []
    raw = b58decode(address)
    for bad in (raw[:-1], raw + b"\x00", raw[:4], b"\x82\xd8\x18\x58"):
        text = b58encode(bad)
        with pytest.raises(InvalidAddress):
            validate("cardano", text if text.startswith(("Ae2", "DdzFF")) else address[:8] + text)


def test_byron_checksum_stored_in_fewer_bytes_is_read():
    from app.chains.validation import _byron_check
    # The CRC-32 of an empty payload is 0, which CBOR writes in a single byte.
    assert zlib.crc32(b"") == 0
    _byron_check(b"\x82\xd8\x18\x40\x00")
    for bad in (b"\x82\xd8\x18\x40\x01", b"\x82\xd8\x18\x40\x18", b"\x82\xd8\x18\x40\x20"):
        with pytest.raises(InvalidAddress):
            _byron_check(bad)


def test_ton_test_network_and_unknown_types_are_refused():
    def ton(tag):
        raw = bytes([tag, 0]) + bytes(range(32))
        return base64.urlsafe_b64encode(raw + crc16_xmodem(raw).to_bytes(2, "big")).decode()
    for tag in (0x11, 0x51):
        assert validate("ton", ton(tag))
    for tag in (0x91, 0xD1):
        with pytest.raises(InvalidAddress, match="test network"):
            validate("ton", ton(tag))
    with pytest.raises(InvalidAddress, match="type"):
        validate("ton", ton(0x33))


def test_algorand_has_one_spelling_per_address():
    good = _sample("algorand")
    last = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    accepted = []
    for char in last:
        try:
            accepted.append(validate("algorand", good[:-1] + char))
        except InvalidAddress:
            pass
    assert accepted == [good]


def test_cardano_test_network_is_refused():
    from app.chains import validation as v
    data = bytes([0x60]) + bytes(28)          # enterprise address, network 0
    acc, bits, five = 0, 0, []
    for byte in data:
        acc, bits = (acc << 8) | byte, bits + 8
        while bits >= 5:
            bits -= 5
            five.append((acc >> bits) & 31)
    if bits:
        five.append((acc << (5 - bits)) & 31)
    hrp = [ord(c) >> 5 for c in "addr"] + [0] + [ord(c) & 31 for c in "addr"]
    poly = v._bech32_polymod(hrp + five + [0] * 6) ^ 1
    text = "addr1" + "".join(v.BECH32_CHARSET[x] for x in five + [(poly >> 5 * (5 - i)) & 31 for i in range(6)])
    with pytest.raises(InvalidAddress, match="mainnet"):
        validate("cardano", text)
