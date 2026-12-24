"""secp256k1 public key recovery (SEC 1, 4.1.6), pure Python, for reading signed Ethereum data.

Verification of public values only: there is no private key here and nothing is ever signed, so the code is not
written to be constant-time and must not be used for signing.
"""
from __future__ import annotations

from app.chains.abi import keccak256

P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _double(p):
    x, y, z = p
    if not y:
        return (0, 0, 0)
    s = 4 * x * y * y % P
    m = 3 * x * x % P
    nx = (m * m - 2 * s) % P
    return (nx, (m * (s - nx) - 8 * y**4) % P, 2 * y * z % P)


def _add(p, q):  # Jacobian coordinates; z == 0 is the point at infinity
    if not p[2]:
        return q
    if not q[2]:
        return p
    z1, z2 = p[2] * p[2] % P, q[2] * q[2] % P
    u1, u2 = p[0] * z2 % P, q[0] * z1 % P
    s1, s2 = p[1] * z2 * q[2] % P, q[1] * z1 * p[2] % P
    if u1 == u2:
        return _double(p) if s1 == s2 else (0, 0, 0)
    h, r = u2 - u1, s2 - s1
    h2 = h * h % P
    h3, v = h * h2 % P, u1 * h2 % P
    nx = (r * r - h3 - 2 * v) % P
    return (nx, (r * (v - nx) - s1 * h3) % P, h * p[2] * q[2] % P)


def multiply(k: int, point: tuple[int, int]):
    """k times an affine point, as an affine point; None for the point at infinity."""
    out, add = (0, 0, 0), (point[0], point[1], 1)
    while k:
        if k & 1:
            out = _add(out, add)
        add = _double(add)
        k >>= 1
    return _affine(out)


def _affine(p):
    if not p[2]:
        return None
    inv = pow(p[2], -1, P)
    return (p[0] * inv * inv % P, p[1] * inv**3 % P)


def address_of(point: tuple[int, int]) -> str:
    return "0x" + keccak256(point[0].to_bytes(32, "big") + point[1].to_bytes(32, "big"))[-20:].hex()


def recover_address(digest: bytes, y_parity: int, r: int, s: int) -> str | None:
    """The address whose key made this signature over the 32-byte digest, or None when it does not recover."""
    if len(digest) != 32 or y_parity not in (0, 1) or not (0 < r < N and 0 < s < N):
        return None
    y2 = (r**3 + 7) % P
    y = pow(y2, (P + 1) // 4, P)
    if y * y % P != y2:
        return None
    if y & 1 != y_parity:
        y = P - y
    inv = pow(r, -1, N)
    a, b = multiply(-int.from_bytes(digest, "big") * inv % N, G), multiply(s * inv % N, (r, y))
    point = _affine(_add((*a, 1) if a else (0, 0, 0), (*b, 1) if b else (0, 0, 0)))
    return address_of(point) if point else None
