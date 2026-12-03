"""Key management helpers for data encryption and audit signing.

Production deployments must provide keys through environment variables
(ideally injected from a secrets manager). Outside production a local
development key is generated next to the database so tests and local runs work
without manual setup; that fallback is never used in production.
"""
import base64
import hashlib
import logging
import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

logger = logging.getLogger("amlpro.security")

ENCRYPTION_KEY_ENV = "AMLPRO_ENCRYPTION_KEY"
PREVIOUS_KEYS_ENV = "AMLPRO_ENCRYPTION_KEYS_PREVIOUS"
AUDIT_SIGNING_KEY_ENV = "AMLPRO_AUDIT_SIGNING_KEY"


class KeyConfigurationError(RuntimeError):
    """Raised when required key material is missing or malformed."""


def is_production() -> bool:
    return os.getenv("ENVIRONMENT", "development").strip().lower() in {"production", "prod"}


def data_dir() -> Path:
    db_path = os.getenv("AMLPRO_CASES_DB_PATH")
    if db_path:
        return Path(db_path).resolve().parent
    return Path(__file__).resolve().parents[2] / "data"


def _dev_key_file(name: str) -> Path:
    return data_dir() / f".amlpro_dev_{name}.key"


def _load_or_create_dev_secret(name: str, generator) -> str:
    path = _dev_key_file(name)
    if path.exists():
        return path.read_text().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    value = generator()
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(value)
    logger.warning("Generated a DEVELOPMENT %s key at %s. Never use this in production.", name, path)
    return value


def validate_fernet_key(value: str) -> bool:
    try:
        Fernet(value.encode())
        return True
    except Exception:
        return False


def _primary_encryption_key() -> str:
    value = os.getenv(ENCRYPTION_KEY_ENV, "").strip()
    if value:
        if not validate_fernet_key(value):
            raise KeyConfigurationError(f"{ENCRYPTION_KEY_ENV} must be a urlsafe base64 32-byte Fernet key")
        return value
    if is_production():
        raise KeyConfigurationError(f"{ENCRYPTION_KEY_ENV} is required in production")
    return _load_or_create_dev_secret("encryption", lambda: Fernet.generate_key().decode())


def get_cipher() -> MultiFernet:
    """Primary key encrypts; previous keys (comma separated) still decrypt during rotation."""
    keys = [Fernet(_primary_encryption_key().encode())]
    for previous in os.getenv(PREVIOUS_KEYS_ENV, "").split(","):
        previous = previous.strip()
        if previous:
            if not validate_fernet_key(previous):
                raise KeyConfigurationError(f"{PREVIOUS_KEYS_ENV} contains an invalid Fernet key")
            keys.append(Fernet(previous.encode()))
    return MultiFernet(keys)


def primary_cipher() -> Fernet:
    return Fernet(_primary_encryption_key().encode())


def encrypt_bytes(data: bytes) -> bytes:
    return get_cipher().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    try:
        return get_cipher().decrypt(token)
    except InvalidToken as exc:
        raise ValueError("Ciphertext failed authentication or was encrypted with an unknown key") from exc


def encrypt_text(value: str) -> str:
    return encrypt_bytes(value.encode()).decode()


def decrypt_text(value: str) -> str:
    return decrypt_bytes(value.encode()).decode()


def audit_signing_key() -> bytes:
    value = os.getenv(AUDIT_SIGNING_KEY_ENV, "").strip()
    if value:
        if len(value) < 32:
            raise KeyConfigurationError(f"{AUDIT_SIGNING_KEY_ENV} must contain at least 32 characters")
        return value.encode()
    if is_production():
        raise KeyConfigurationError(f"{AUDIT_SIGNING_KEY_ENV} is required in production")
    return _load_or_create_dev_secret("audit_signing", lambda: secrets.token_urlsafe(48)).encode()


def key_fingerprint(key: bytes) -> str:
    """Non-reversible identifier for a key, safe to store next to signatures."""
    return hashlib.sha256(b"amlpro-key-id:" + key).hexdigest()[:16]


def generate_fernet_key() -> str:
    return Fernet.generate_key().decode()


def b32_secret(num_bytes: int = 20) -> str:
    return base64.b32encode(secrets.token_bytes(num_bytes)).decode().rstrip("=")
