"""S1.17.01: every file that uses a cryptographic method is in docs/CRYPTOGRAPHIC_AGILITY.md."""
import re
from pathlib import Path

from app import auth

ROOT = Path(__file__).resolve().parents[2]
USES = re.compile(r"cryptography\.(hazmat|fernet)|hashlib\.(sha512|sha3|blake2|scrypt|pbkdf2|md5|sha1|new\()|^\s*(import|from) (hmac|bcrypt|argon2|jwt|nacl)\b", re.M)


def test_every_use_is_listed():
    doc = (ROOT / "docs/CRYPTOGRAPHIC_AGILITY.md").read_text(encoding="utf-8")
    listed = tuple(re.findall(r"`(backend/app/[\w/.]*)`", doc))
    using = [p.relative_to(ROOT).as_posix() for p in (ROOT / "backend/app").rglob("*.py")
             if USES.search(p.read_text(encoding="utf-8"))]
    assert len(using) > 8
    assert [p for p in using if not p.startswith(listed)] == []
    assert [p for p in listed if not any(u.startswith(p) for u in using)] == []


def test_a_higher_password_count_can_be_checked_and_a_lower_one_is_refused():
    salt, digest = auth.hash_password("a long TEST password")
    assert auth.verify_password("a long TEST password", salt, digest) and "$" not in digest
    more = auth.hash_password("a long TEST password", bytes.fromhex(salt), 320_000)[1]
    assert auth.verify_password("a long TEST password", salt, f"320000${more}") and not auth.verify_password("another", salt, f"320000${more}")
    weak = auth.hash_password("a long TEST password", bytes.fromhex(salt), 1000)[1]
    for count in ("1000", "0", "-1", "x", "99999999999", "\u0663\u0662\u0660\u0660\u0660\u0660"):
        assert not auth.verify_password("a long TEST password", salt, f"{count}${weak}")
