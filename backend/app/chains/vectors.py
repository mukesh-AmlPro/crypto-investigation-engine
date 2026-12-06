"""Deterministic, checksum-valid address encoders (samples for health checks and tests)."""
import base64
import hashlib

from app.chains.validation import BECH32_CHARSET, _bech32_polymod, _dsha, b58encode, crc16_xmodem


def base58check(version: int, body: bytes, alphabet=None) -> str:
    payload = bytes([version]) + body
    data = payload + _dsha(payload)[:4]
    return b58encode(data, alphabet) if alphabet else b58encode(data)


def bech32(hrp: str, data5: list[int], m: bool = False) -> str:
    const = 0x2BC830A3 if m else 1
    values = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp] + data5
    polymod = _bech32_polymod(values + [0] * 6) ^ const
    checksum = [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(BECH32_CHARSET[d] for d in data5 + checksum)


def to5(data: bytes) -> list[int]:
    acc = bits = 0
    out = []
    for b in data:
        acc = (acc << 8) | b
        bits += 8
        while bits >= 5:
            bits -= 5
            out.append((acc >> bits) & 31)
    if bits:
        out.append((acc << (5 - bits)) & 31)
    return out


def ss58(prefix: int, pub: bytes) -> str:
    raw = bytes([prefix]) + pub
    return b58encode(raw + hashlib.blake2b(b"SS58PRE" + raw, digest_size=64).digest()[:2])


def ton(pub: bytes) -> str:
    raw = bytes([0x11, 0x00]) + pub
    return base64.urlsafe_b64encode(raw + crc16_xmodem(raw).to_bytes(2, "big")).decode()


def stellar(pub: bytes) -> str:
    raw = bytes([6 << 3]) + pub
    return base64.b32encode(raw + crc16_xmodem(raw).to_bytes(2, "little")).decode()


def algorand(pub: bytes) -> str:
    return base64.b32encode(pub + hashlib.new("sha512_256", pub).digest()[-4:]).decode().rstrip("=")


KEY = bytes(range(32))
H20 = bytes(range(20))
def _monero_standard() -> str:
    from app.chains.abi import keccak256
    from app.chains.validation import monero_b58encode
    body = bytes([18]) + KEY + KEY[::-1]
    return monero_b58encode(body + keccak256(body)[:4])


MONERO_STANDARD = _monero_standard()

VALID = {
    "bitcoin": ["1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"],
    "litecoin": [base58check(0x30, H20), bech32("ltc", [0] + to5(H20))],
    "dogecoin": [base58check(0x1E, H20)],
    "bitcoin-cash": ["bitcoincash:qpm2qsznhks23z7629mms6s4cwef74vcwvy22gdx6a", "qpm2qsznhks23z7629mms6s4cwef74vcwvy22gdx6a"],
    "ethereum": ["0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"],
    "tron": ["TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"],
    "solana": ["TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"],
    "xrp-ledger": ["rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh"],
    "cardano": [bech32("addr", to5(bytes([1]) + KEY + KEY[:24]))],
    "ton": [ton(KEY), "0:" + KEY.hex()],
    "polkadot": [ss58(0, KEY)],
    "cosmos": [bech32("cosmos", to5(H20))],
    "near": ["alice.near", KEY.hex()],
    "stellar": [stellar(KEY)],
    "algorand": [algorand(KEY)],
    "sui": ["0x" + KEY.hex()],
    "aptos": ["0x" + KEY.hex()],
    # Checksum-valid generated standard address, and the public Monero General Fund subaddress.
    "monero": [MONERO_STANDARD, "888tNkZrPN6JsEgekjMnABU4TBzc2Dt29EPAvkRxbANsAnjyPbb3iQ1YBRk1UXcdRsiKc9dhwMVgN5S9cQUiyoogDavup3H"],
}
