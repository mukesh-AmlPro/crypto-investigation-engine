"""Minimal Keccak-256 and ABI function-selector helpers (Ethereum Keccak, not NIST SHA3)."""

_MASK = (1 << 64) - 1
_RATE = 136
_RC = (
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
)
_ROT = (
    (0, 36, 3, 41, 18),
    (1, 44, 10, 45, 2),
    (62, 6, 43, 15, 61),
    (28, 55, 25, 21, 56),
    (27, 20, 39, 8, 14),
)


def _rol(value: int, shift: int) -> int:
    if not shift:
        return value & _MASK
    return ((value << shift) | (value >> (64 - shift))) & _MASK


def _permutation(state: list[int]) -> None:
    for rc in _RC:
        columns = [state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15] ^ state[x + 20] for x in range(5)]
        delta = [columns[(x - 1) % 5] ^ _rol(columns[(x + 1) % 5], 1) for x in range(5)]
        for y in range(5):
            for x in range(5):
                state[x + 5 * y] ^= delta[x]
        rotated = [0] * 25
        for y in range(5):
            for x in range(5):
                rotated[y + 5 * ((2 * x + 3 * y) % 5)] = _rol(state[x + 5 * y], _ROT[x][y])
        for y in range(5):
            for x in range(5):
                state[x + 5 * y] = rotated[x + 5 * y] ^ (
                    (~rotated[(x + 1) % 5 + 5 * y]) & rotated[(x + 2) % 5 + 5 * y]
                )
        state[0] ^= rc


def keccak256(data: bytes) -> bytes:
    """Return Ethereum Keccak-256 (legacy 0x01 domain padding)."""
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % _RATE != _RATE - 1:
        padded.append(0)
    padded.append(0x80)
    state = [0] * 25
    for offset in range(0, len(padded), _RATE):
        block = padded[offset:offset + _RATE]
        for lane in range(_RATE // 8):
            state[lane] ^= int.from_bytes(block[lane * 8:(lane + 1) * 8], "little")
        _permutation(state)
    return b"".join(lane.to_bytes(8, "little") for lane in state)[:32]


def canonical_abi_type(parameter: dict) -> str:
    kind = parameter.get("type")
    if not isinstance(kind, str) or not kind:
        raise ValueError("ABI parameter type is missing")
    if kind.startswith("tuple"):
        suffix = kind[5:]
        components = parameter.get("components")
        if not isinstance(components, list):
            raise ValueError("tuple ABI parameter has no components")
        return "(" + ",".join(canonical_abi_type(item) for item in components) + ")" + suffix
    return kind


def function_signature(entry: dict) -> str:
    name = entry.get("name")
    inputs = entry.get("inputs") or []
    if not isinstance(name, str) or not name or not isinstance(inputs, list):
        raise ValueError("invalid ABI function entry")
    return name + "(" + ",".join(canonical_abi_type(item) for item in inputs) + ")"


def function_selector(signature: str) -> str:
    if not isinstance(signature, str) or not signature:
        raise ValueError("function signature is required")
    return "0x" + keccak256(signature.encode("utf-8"))[:4].hex()
