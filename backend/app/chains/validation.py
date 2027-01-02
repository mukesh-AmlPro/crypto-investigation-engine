"""Offline address validation for every supported network.

Each validator returns the normalised address or raises InvalidAddress.
Checksums are verified wherever the address format defines one; formats
without a checksum (Solana keys, NEAR names, raw TON) are validated by format and length.
"""
import base64
import hashlib
import re
import zlib

BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
RIPPLE58 = "rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"
BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


class InvalidAddress(ValueError):
    pass


# ----------------------------------------------------------------- encodings

def b58decode(value: str, alphabet: str = BASE58) -> bytes:
    number = 0
    for char in value:
        index = alphabet.find(char)
        if index < 0:
            raise InvalidAddress("Invalid base58 character")
        number = number * 58 + index
    body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    pad = len(value) - len(value.lstrip(alphabet[0]))
    return b"\x00" * pad + body


def b58encode(data: bytes, alphabet: str = BASE58) -> str:
    number = int.from_bytes(data, "big")
    out = ""
    while number:
        number, rem = divmod(number, 58)
        out = alphabet[rem] + out
    pad = len(data) - len(data.lstrip(b"\x00"))
    return alphabet[0] * pad + out


def _dsha(data: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def base58check(value: str, versions: set[int], alphabet: str = BASE58, length: int = 25) -> bytes:
    raw = b58decode(value, alphabet)
    if len(raw) != length:
        raise InvalidAddress("Unexpected address length")
    payload, checksum = raw[:-4], raw[-4:]
    if _dsha(payload)[:4] != checksum:
        raise InvalidAddress("Address checksum mismatch")
    if payload[0] not in versions:
        raise InvalidAddress("Address version is not valid for this network")
    return payload


def _bech32_polymod(values: list[int]) -> int:
    generator = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    chk = 1
    for value in values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ value
        for i in range(5):
            chk ^= generator[i] if (top >> i) & 1 else 0
    return chk


def bech32_decode(value: str, max_length: int = 90) -> tuple[str, list[int], str]:
    if value.lower() != value and value.upper() != value:
        raise InvalidAddress("Mixed-case bech32 address")
    value = value.lower()
    pos = value.rfind("1")
    if pos < 1 or pos + 7 > len(value) or len(value) > max_length:
        raise InvalidAddress("Malformed bech32 address")
    hrp, data_part = value[:pos], value[pos + 1:]
    if any(c not in BECH32_CHARSET for c in data_part):
        raise InvalidAddress("Invalid bech32 character")
    data = [BECH32_CHARSET.find(c) for c in data_part]
    const = _bech32_polymod([ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp] + data)
    if const == 1:
        return hrp, data[:-6], "bech32"
    if const == 0x2BC830A3:
        return hrp, data[:-6], "bech32m"
    raise InvalidAddress("Bech32 checksum mismatch")


def convertbits(data: list[int], frombits: int, tobits: int, pad: bool = False) -> bytes:
    acc = bits = 0
    out = []
    maxv = (1 << tobits) - 1
    for value in data:
        acc = (acc << frombits) | value
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            out.append((acc >> bits) & maxv)
    if pad and bits:
        out.append((acc << (tobits - bits)) & maxv)
    elif not pad and (bits >= frombits or ((acc << (tobits - bits)) & maxv)):
        raise InvalidAddress("Invalid bech32 padding")
    return bytes(out)


def segwit_check(value: str, hrp_expected: str) -> str:
    hrp, data, variant = bech32_decode(value)
    if hrp != hrp_expected or not data:
        raise InvalidAddress("Wrong address prefix for this network")
    version, program = data[0], convertbits(data[1:], 5, 8)
    if version > 16 or not 2 <= len(program) <= 40:
        raise InvalidAddress("Invalid witness program")
    if (version == 0) != (variant == "bech32"):
        raise InvalidAddress("Wrong bech32 variant for witness version")
    if version == 0 and len(program) not in (20, 32):
        raise InvalidAddress("Invalid v0 witness program length")
    return value.lower()


def crc16_xmodem(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


# ----------------------------------------------------------------- validators

def v_bitcoin(a: str) -> str:
    if a.lower().startswith("bc1"):
        return segwit_check(a, "bc")
    base58check(a, {0x00, 0x05})
    return a


def v_litecoin(a: str) -> str:
    if a.lower().startswith("ltc1"):
        return segwit_check(a, "ltc")
    base58check(a, {0x30, 0x32, 0x05})
    return a


def v_dogecoin(a: str) -> str:
    base58check(a, {0x1E, 0x16})
    return a


def _cashaddr_polymod(values: list[int]) -> int:
    gens = [0x98F2BC8E61, 0x79B76D99E2, 0xF33E5FB3C4, 0xAE2EABE2A8, 0x1E4F43E470]
    c = 1
    for d in values:
        c0 = c >> 35
        c = ((c & 0x07FFFFFFFF) << 5) ^ d
        for i in range(5):
            if (c0 >> i) & 1:
                c ^= gens[i]
    return c ^ 1


def v_bitcoin_cash(a: str) -> str:
    value = a.strip()
    if value[:1] in ("1", "3"):
        base58check(value, {0x00, 0x05})
        return value
    if value != value.lower() and value != value.upper():
        raise InvalidAddress("Mixed-case CashAddr")
    lowered = value.lower()
    if not lowered.startswith("bitcoincash:"):
        lowered = "bitcoincash:" + lowered
    prefix, payload = lowered.split(":", 1)
    if not payload or any(c not in BECH32_CHARSET for c in payload) or payload[0] not in "qp":
        raise InvalidAddress("Invalid CashAddr")
    data = [BECH32_CHARSET.find(c) for c in payload]
    if _cashaddr_polymod([ord(c) & 31 for c in prefix] + [0] + data) != 0:
        raise InvalidAddress("CashAddr checksum mismatch")
    return lowered


def v_evm(a: str) -> str:
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", a):
        raise InvalidAddress("EVM addresses are 0x followed by 40 hex characters")
    body = a[2:]
    # EIP-55: a mixed-case address carries a checksum and must match it; all-lower/all-upper carry none.
    if body != body.lower() and body != body.upper():
        from app.chains.abi import keccak256
        digest = keccak256(body.lower().encode("ascii")).hex()
        expected = "".join(ch.upper() if ch.isalpha() and int(digest[i], 16) >= 8 else ch.lower()
                           for i, ch in enumerate(body.lower()))
        if body != expected:
            raise InvalidAddress("EVM address checksum (EIP-55) mismatch: check the mixed-case address for typos")
    return a.lower()


def v_tron(a: str) -> str:
    if re.fullmatch(r"41[0-9a-fA-F]{40}", a):
        payload = bytes.fromhex(a)
        return b58encode(payload + _dsha(payload)[:4])
    base58check(a, {0x41})
    return a


def v_solana(a: str) -> str:
    if not 32 <= len(a) <= 44 or len(b58decode(a)) != 32:
        raise InvalidAddress("Solana addresses are 32-byte base58 public keys")
    return a


def v_xrp(a: str) -> str:
    if not a.startswith("r"):
        raise InvalidAddress("XRP classic addresses start with r")
    base58check(a, {0x00}, alphabet=RIPPLE58)
    return a


def _byron_check(raw: bytes) -> None:
    """A Byron address is CBOR: [tag 24 (payload bytes), CRC-32 of the payload]. Its checksum is the only guard against a typing mistake."""
    try:
        if raw[:3] != b"\x82\xd8\x18":
            raise ValueError
        if 0x40 <= raw[3] <= 0x57:
            start, size = 4, raw[3] - 0x40
        elif raw[3] == 0x58:
            start, size = 5, raw[4]
        else:
            raise ValueError
        payload, rest = raw[start:start + size], raw[start + size:]
        width = {0x18: 1, 0x19: 2, 0x1A: 4}.get(rest[0], 0)      # CBOR stores a small number in fewer bytes
        if len(payload) != size or len(rest) != 1 + width or (not width and rest[0] > 0x17):
            raise ValueError
        stored = int.from_bytes(rest[1:], "big") if width else rest[0]
    except (IndexError, ValueError):
        raise InvalidAddress("Malformed Cardano Byron address") from None
    if zlib.crc32(payload) != stored:
        raise InvalidAddress("Cardano address checksum mismatch")


def v_cardano(a: str) -> str:
    if a.startswith("addr1") or a.startswith("stake1"):
        hrp, data, variant = bech32_decode(a, max_length=130)
        raw = convertbits(data, 5, 8)
        # The header's low four bits are the network: 1 is mainnet (CIP-19).
        if hrp not in ("addr", "stake") or variant != "bech32" or len(raw) < 29 or raw[0] & 15 != 1:
            raise InvalidAddress("Not a Cardano mainnet address")
        return a.lower()
    if a.startswith(("Ae2", "DdzFF")):
        _byron_check(b58decode(a))
        return a
    raise InvalidAddress("Cardano mainnet addresses start with addr1, stake1, Ae2 or DdzFF")


def v_ton(a: str) -> str:
    if re.fullmatch(r"-?\d+:[0-9a-fA-F]{64}", a):
        return a.lower()
    if len(a) != 48:
        raise InvalidAddress("TON user-friendly addresses have 48 characters")
    try:
        raw = base64.urlsafe_b64decode(a.replace("+", "-").replace("/", "_"))
    except Exception as exc:
        raise InvalidAddress("Invalid TON address encoding") from exc
    if len(raw) != 36 or crc16_xmodem(raw[:34]) != int.from_bytes(raw[34:], "big"):
        raise InvalidAddress("TON address checksum mismatch")
    if raw[0] & 0x80:
        raise InvalidAddress("This is a TON test network address")
    if raw[0] not in (0x11, 0x51):
        raise InvalidAddress("Invalid TON address type")
    return a


def ss58_decode(a: str) -> tuple[int, bytes]:
    raw = b58decode(a)
    if len(raw) != 35:
        raise InvalidAddress("Unsupported SS58 address length")
    prefix, pub, check = raw[0], raw[1:33], raw[33:]
    digest = hashlib.blake2b(b"SS58PRE" + raw[:33], digest_size=64).digest()
    if digest[:2] != check:
        raise InvalidAddress("SS58 checksum mismatch")
    return prefix, pub


def v_polkadot(a: str) -> str:
    prefix, _ = ss58_decode(a)
    if prefix != 0:
        raise InvalidAddress("Not a Polkadot (SS58 prefix 0) address")
    return a


def v_cosmos(a: str) -> str:
    hrp, data, variant = bech32_decode(a)
    if hrp != "cosmos" or variant != "bech32":
        raise InvalidAddress("Cosmos Hub addresses start with cosmos1")
    if len(convertbits(data, 5, 8)) not in (20, 32):
        raise InvalidAddress("Invalid Cosmos address length")
    return a.lower()


NEAR_NAMED = re.compile(r"^(([a-z\d]+[-_])*[a-z\d]+\.)*([a-z\d]+[-_])*[a-z\d]+$")


def v_near(a: str) -> str:
    value = a.strip().lower()
    if re.fullmatch(r"[0-9a-f]{64}", value) or re.fullmatch(r"0x[0-9a-f]{40}", value):
        return value
    if 2 <= len(value) <= 64 and NEAR_NAMED.fullmatch(value) and "." in value:
        return value
    raise InvalidAddress("NEAR accounts are named (e.g. alice.near) or 64-hex implicit accounts")


def v_stellar(a: str) -> str:
    if len(a) != 56 or not a.startswith("G"):
        raise InvalidAddress("Stellar public keys start with G and have 56 characters")
    try:
        raw = base64.b32decode(a)
    except Exception as exc:
        raise InvalidAddress("Invalid Stellar address encoding") from exc
    if raw[0] != 6 << 3 or crc16_xmodem(raw[:33]) != int.from_bytes(raw[33:], "little"):
        raise InvalidAddress("Stellar address checksum mismatch")
    return a


def v_sui(a: str) -> str:
    value = a.strip().lower()
    if not re.fullmatch(r"0x[0-9a-f]{64}", value):
        raise InvalidAddress("Sui addresses are 0x followed by 64 hex characters")
    return value


def v_aptos(a: str) -> str:
    value = a.strip().lower()
    if not re.fullmatch(r"0x[0-9a-f]{1,64}", value):
        raise InvalidAddress("Aptos addresses are 0x followed by up to 64 hex characters")
    return "0x" + value[2:].rjust(64, "0")  # canonical long form (AIP-40)


def v_algorand(a: str) -> str:
    if len(a) != 58:
        raise InvalidAddress("Algorand addresses have 58 characters")
    try:
        raw = base64.b32decode(a + "======")
    except Exception as exc:
        raise InvalidAddress("Invalid Algorand address encoding") from exc
    if len(raw) != 36 or hashlib.new("sha512_256", raw[:32]).digest()[-4:] != raw[32:]:
        raise InvalidAddress("Algorand address checksum mismatch")
    if base64.b32encode(raw).decode().rstrip("=") != a:        # the last character has two spare bits: only one spelling is right
        raise InvalidAddress("Invalid Algorand address encoding")
    return a


MONERO_BLOCK_BYTES = {0: 0, 2: 1, 3: 2, 5: 3, 6: 4, 7: 5, 9: 6, 10: 7, 11: 8}
MONERO_PREFIXES = {18: "standard", 19: "integrated", 42: "subaddress"}  # mainnet network bytes


def monero_b58decode(a: str) -> bytes:
    """Monero base58: 11-character blocks encode 8 bytes, big-endian, last block shorter."""
    out = b""
    for i in range(0, len(a), 11):
        block = a[i:i + 11]
        size = MONERO_BLOCK_BYTES.get(len(block))
        if size is None:
            raise InvalidAddress("Monero address has an invalid base58 block length")
        n = 0
        for ch in block:
            idx = BASE58.find(ch)
            if idx < 0:
                raise InvalidAddress("Monero address contains a non-base58 character")
            n = n * 58 + idx
        if n >= 256 ** size:
            raise InvalidAddress("Monero address block overflows")
        out += n.to_bytes(size, "big")
    return out


def monero_b58encode(data: bytes) -> str:
    sizes = {v: k for k, v in MONERO_BLOCK_BYTES.items()}
    out = ""
    for i in range(0, len(data), 8):
        chunk = data[i:i + 8]
        n, chars = int.from_bytes(chunk, "big"), ""
        for _ in range(sizes[len(chunk)]):
            n, r = divmod(n, 58)
            chars = BASE58[r] + chars
        out += chars
    return out


def v_monero(a: str) -> str:
    if not re.fullmatch(r"[48][1-9A-HJ-NP-Za-km-z]{94}|4[1-9A-HJ-NP-Za-km-z]{105}", a):
        raise InvalidAddress("Monero addresses start with 4 or 8 and have 95 (or 106 integrated) characters")
    raw = monero_b58decode(a)
    if raw[0] not in MONERO_PREFIXES:
        raise InvalidAddress("Monero address is not a mainnet standard, integrated or subaddress")
    from app.chains.abi import keccak256
    if keccak256(raw[:-4])[:4] != raw[-4:]:
        raise InvalidAddress("Monero address checksum mismatch")
    return a


VALIDATORS = {
    "bitcoin": v_bitcoin, "litecoin": v_litecoin, "dogecoin": v_dogecoin,
    "bitcoin-cash": v_bitcoin_cash, "tron": v_tron, "solana": v_solana,
    "xrp-ledger": v_xrp, "cardano": v_cardano, "ton": v_ton, "polkadot": v_polkadot,
    "cosmos": v_cosmos, "near": v_near, "stellar": v_stellar, "algorand": v_algorand,
    "monero": v_monero, "sui": v_sui, "aptos": v_aptos,
}
from app.chains.evm_config import EVM_CONFIG as _EVM_CONFIG  # noqa: E402

for _evm in _EVM_CONFIG:
    VALIDATORS[_evm] = v_evm

# These address formats define no checksum, so a typing mistake can be another valid address. The API says so.
FORMAT_ONLY: set[str] = {"solana", "near", "sui", "aptos"}


def validate(network: str, address: str) -> str:
    if not isinstance(address, str) or not address.strip() or len(address.strip()) > 130:
        raise InvalidAddress("Address is required (max 130 characters)")
    validator = VALIDATORS.get(network)
    if validator is None:
        raise InvalidAddress(f"Unknown network: {network}")
    return validator(address.strip())


def detect(address: str) -> list[str]:
    """Return every network whose validator accepts the address."""
    matches = []
    for network in VALIDATORS:
        try:
            validate(network, address)
            matches.append(network)
        except InvalidAddress:
            continue
        except Exception:
            continue
    return matches


# ------------------------------------------------------------------ transaction ids (S2.7)
_HEX_ID = re.compile(r"(?:0x)?[0-9a-fA-F]{64}")
_BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_TX_SHAPES = {"solana": re.compile(f"[{_BASE58}]{{64,90}}"), "sui": re.compile(f"[{_BASE58}]{{40,46}}"),
              **{n: re.compile(r"[0-9a-fA-F]{64}") for n in ("bitcoin", "litecoin", "bitcoin-cash", "dogecoin", "cardano", "tron", "xrp-ledger", "stellar", "cosmos")}}


def tx_hash_ok(network: str, tx_hash: str) -> bool:
    """Has this text the form of a transaction id of the network? Asked before any provider is."""
    from app.chains.registry import describe
    text = str(tx_hash or "").strip()
    if network in _TX_SHAPES:
        return bool(_TX_SHAPES[network].fullmatch(text.removeprefix("0x") if network == "tron" else text))
    try:
        family = (describe(network) or {}).get("family")
    except Exception:
        family = None
    if family == "EVM":
        return bool(re.fullmatch(r"0x[0-9a-fA-F]{64}", text))
    # TON, NEAR, Algorand, Aptos: several forms are in use (base64, base32, a version number), so only the characters and the length.
    return bool(re.fullmatch(r"[A-Za-z0-9+/=_.@:-]{1,130}" if network == "aptos" else r"[A-Za-z0-9+/=_.@:-]{20,130}", text))


def same_transaction(asked: str, answered) -> bool:
    """False only when both ids have the same form and differ. Some networks name one transaction in two ways, and that is no mistake."""
    a, b = str(asked or "").strip(), str(answered or "").strip()
    if _HEX_ID.fullmatch(a) and _HEX_ID.fullmatch(b):
        return a.lower().removeprefix("0x") == b.lower().removeprefix("0x")
    base58 = re.compile(f"[{_BASE58}]{{64,90}}")
    return a == b or not (base58.fullmatch(a) and base58.fullmatch(b))
