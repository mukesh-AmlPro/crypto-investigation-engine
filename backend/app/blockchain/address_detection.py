import hashlib
import re

from app.blockchain.adapters.tron import TronAdapter


EVM_NETWORKS = [
    ("ethereum", "Ethereum", True),
    ("bnb-smart-chain", "BNB Smart Chain", False),
    ("polygon", "Polygon", False),
    ("arbitrum-one", "Arbitrum One", False),
    ("optimism", "Optimism", False),
    ("avalanche-c", "Avalanche C-Chain", False),
    ("base", "Base", False),
    ("sonic", "Sonic", False),
]

BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _decode_base58(value: str) -> bytes:
    number = 0
    for char in value:
        if char not in BASE58_ALPHABET:
            raise ValueError("Invalid Base58 character")
        number = number * 58 + BASE58_ALPHABET.index(char)

    decoded = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    leading_zeroes = len(value) - len(value.lstrip("1"))
    return (b"\x00" * leading_zeroes) + decoded


def _valid_base58check(value: str, versions: set[int]) -> bool:
    try:
        decoded = _decode_base58(value)
    except ValueError:
        return False
    if len(decoded) != 25:
        return False
    payload, checksum = decoded[:-4], decoded[-4:]
    expected = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    return payload[0] in versions and checksum == expected


def _solana_public_key(value: str) -> bool:
    try:
        return len(_decode_base58(value)) == 32
    except ValueError:
        return False


def detect_address_networks(address: str) -> dict:
    """Identify possible networks from address syntax; never infer an EVM chain."""
    if not isinstance(address, str) or not address.strip():
        raise ValueError("A wallet address is required")

    value = address.strip()
    if len(value) > 128:
        raise ValueError("Wallet address is too long")

    candidates = []
    match_type = "no_match"
    confidence = "none"

    if re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
        match_type = "evm_address"
        confidence = "format_only"
        candidates = [
            {
                "id": network_id,
                "name": name,
                "implementation_status": "implemented" if implemented else "planned",
                "implemented": implemented,
            }
            for network_id, name, implemented in EVM_NETWORKS
        ]
    else:
        try:
            is_tron = TronAdapter.validate_tron_address(value)
        except ValueError:
            is_tron = False

        if is_tron:
            match_type = "tron_base58check"
            confidence = "checksum_validated"
            candidates = [{
                "id": "tron",
                "name": "TRON",
                "implementation_status": "implemented",
                "implemented": True,
            }]
        elif value.lower().startswith("bc1") and re.fullmatch(
            r"(?i)bc1[ac-hj-np-z02-9]{11,87}", value
        ):
            match_type = "bitcoin_bech32_format"
            confidence = "format_only"
            candidates = [{
                "id": "bitcoin",
                "name": "Bitcoin",
                "implementation_status": "implemented",
                "implemented": True,
            }]
        elif _valid_base58check(value, {0x00, 0x05}):
            match_type = "bitcoin_base58check"
            confidence = "checksum_validated"
            candidates = [{
                "id": "bitcoin",
                "name": "Bitcoin",
                "implementation_status": "implemented",
                "implemented": True,
            }]
        elif _valid_base58check(value, {0x30, 0x32, 0x05}):
            match_type = "litecoin_base58check"
            confidence = "checksum_validated"
            candidates = [{
                "id": "litecoin",
                "name": "Litecoin",
                "implementation_status": "planned",
                "implemented": False,
            }]
        elif value.lower().startswith("ltc1") and re.fullmatch(
            r"(?i)ltc1[ac-hj-np-z02-9]{11,87}", value
        ):
            match_type = "litecoin_bech32_format"
            confidence = "format_only"
            candidates = [{
                "id": "litecoin",
                "name": "Litecoin",
                "implementation_status": "planned",
                "implemented": False,
            }]
        elif value.lower().startswith("bitcoincash:") or re.fullmatch(
            r"(?i)(q|p)[a-z0-9]{41,}:?", value
        ):
            match_type = "bitcoin_cash_address_format"
            confidence = "format_only"
            candidates = [{
                "id": "bitcoin-cash",
                "name": "Bitcoin Cash",
                "implementation_status": "planned",
                "implemented": False,
            }]
        elif _solana_public_key(value):
            match_type = "solana_base58_public_key"
            confidence = "format_only"
            candidates = [{
                "id": "solana",
                "name": "Solana",
                "implementation_status": "planned",
                "implemented": False,
            }]

    return {
        "address": value,
        "match_type": match_type,
        "confidence": confidence,
        "candidate_count": len(candidates),
        "requires_network_selection": len(candidates) != 1 or (
            len(candidates) == 1 and not candidates[0]["implemented"]
        ),
        "investigation_ready": len(candidates) == 1 and candidates[0]["implemented"],
        "candidates": candidates,
        "notice": (
            "Address format identifies possible networks, not wallet ownership. "
            "EVM addresses are shared across EVM-compatible chains; select the "
            "correct chain before investigation."
        ),
    }
