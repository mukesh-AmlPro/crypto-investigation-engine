"""The 48-bit key under which an EVM address is filed. The same function in numpy (builder) and in plain Python (backend/app/address_index.py)."""
import numpy as np

M1, M2 = np.uint64(0xBF58476D1CE4E5B9), np.uint64(0x94D049BB133111EB)


def _mix(x):
    x = (x ^ (x >> np.uint64(30))) * M1
    x = (x ^ (x >> np.uint64(27))) * M2
    return x ^ (x >> np.uint64(31))


def keys(raw: "np.ndarray") -> "np.ndarray":
    """raw: uint8 array of shape (n, 20). Returns the top 48 bits of the mixed address as uint64."""
    n = len(raw)
    a = raw[:, 0:8].copy().view(">u8").reshape(n).astype(np.uint64)
    b = raw[:, 8:16].copy().view(">u8").reshape(n).astype(np.uint64)
    c = raw[:, 16:20].copy().view(">u4").reshape(n).astype(np.uint64)
    with np.errstate(over="ignore"):
        return _mix(a ^ _mix(b ^ _mix(c + np.uint64(0x9E3779B97F4A7C15)))) >> np.uint64(16)


def from_hex(column) -> "np.ndarray":
    """A column of '0x' + 40 hex digits as raw bytes, without a Python loop."""
    text = np.frombuffer(b"".join(column), dtype=np.uint8) if isinstance(column, list) else column
    text = text.reshape(-1, 42)
    if not ((text[:, 0] == 48) & (text[:, 1] == 120)).all():
        raise ValueError("not an EVM address")
    d = text[:, 2:]
    v = np.where(d <= 57, d - 48, (d | 32) - 87).astype(np.uint8)
    if (v > 15).any():
        raise ValueError("not a hex digit")
    return (v[:, 0::2] << 4) | v[:, 1::2]
