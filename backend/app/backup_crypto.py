"""Streaming authenticated encryption for AMLPro database backup snapshots.

The key is a dedicated, base64-encoded 256-bit secret supplied out of band via
AMLPRO_BACKUP_ENCRYPTION_KEY. It is never written into a backup or Git.
"""
from __future__ import annotations

import base64
import os
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

BACKUP_KEY_ENV = "AMLPRO_BACKUP_ENCRYPTION_KEY"
DATABASE_ENCRYPTION = "AES-256-GCM-STREAM-v1"
DATABASE_MAGIC = b"AMLPRO-DB-AESGCM-STREAM-v1\n"
NONCE_BYTES = 12
TAG_BYTES = 16
CHUNK_BYTES = 1024 * 1024


class BackupEncryptionError(ValueError):
    """Raised when an encrypted backup cannot be safely written or opened."""


def _private_writer(path: Path):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    return os.fdopen(os.open(str(path), flags, 0o600), "wb")


def load_key() -> bytes:
    """Return a canonical URL-safe base64 encoded 256-bit key from the environment."""
    encoded = os.getenv(BACKUP_KEY_ENV, "")
    if not encoded:
        raise BackupEncryptionError(f"{BACKUP_KEY_ENV} must be configured before creating or restoring encrypted backups")
    # Also accept exactly 64 hex characters (32 random bytes), the form a platform secret generator such as Railway's
    # ${{secret(64, "abcdef0123456789")}} produces, so the key never has to pass through a person or a chat.
    if len(encoded) == 64 and all(c in "0123456789abcdefABCDEF" for c in encoded):
        return bytes.fromhex(encoded)
    try:
        key = base64.b64decode(encoded.encode("ascii"), altchars=b"-_", validate=True)
    except (UnicodeEncodeError, ValueError) as exc:
        raise BackupEncryptionError(f"{BACKUP_KEY_ENV} must be a canonical URL-safe base64 key") from exc
    if len(key) != 32 or base64.urlsafe_b64encode(key).decode("ascii") != encoded:
        raise BackupEncryptionError(f"{BACKUP_KEY_ENV} must encode exactly 32 random bytes using canonical URL-safe base64")
    return key


def encrypt_file(source: Path, destination: Path) -> Path:
    """Stream a file into an authenticated AES-256-GCM backup envelope."""
    source, destination = Path(source), Path(destination)
    if source.is_symlink() or not source.is_file():
        raise BackupEncryptionError("backup source must be a regular file")
    key = load_key()
    nonce = secrets.token_bytes(NONCE_BYTES)
    encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(DATABASE_MAGIC)
    destination.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        writer = _private_writer(destination)
        created = True
        with source.open("rb") as reader, writer:
            writer.write(DATABASE_MAGIC)
            writer.write(nonce)
            for chunk in iter(lambda: reader.read(CHUNK_BYTES), b""):
                writer.write(encryptor.update(chunk))
            writer.write(encryptor.finalize())
            writer.write(encryptor.tag)
            writer.flush()
            os.fsync(writer.fileno())
    except Exception:
        if created:
            try:
                destination.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    return destination


def decrypt_file(source: Path, destination: Path) -> Path:
    """Authenticate and decrypt into a caller-owned private staging file."""
    source, destination = Path(source), Path(destination)
    if source.is_symlink() or not source.is_file():
        raise BackupEncryptionError("encrypted backup source must be a regular file")
    key = load_key()
    minimum = len(DATABASE_MAGIC) + NONCE_BYTES + TAG_BYTES
    size = source.stat().st_size
    if size < minimum:
        raise BackupEncryptionError("encrypted database snapshot is truncated")
    destination.parent.mkdir(parents=True, exist_ok=True)
    decryptor = None
    created = False
    try:
        with source.open("rb") as reader:
            if reader.read(len(DATABASE_MAGIC)) != DATABASE_MAGIC:
                raise BackupEncryptionError("encrypted database snapshot has an unknown format")
            nonce = reader.read(NONCE_BYTES)
            if len(nonce) != NONCE_BYTES:
                raise BackupEncryptionError("encrypted database snapshot is truncated")
            decryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).decryptor()
            decryptor.authenticate_additional_data(DATABASE_MAGIC)
            ciphertext_size = size - minimum
            writer = _private_writer(destination)
            created = True
            with writer:
                remaining = ciphertext_size
                while remaining:
                    chunk = reader.read(min(CHUNK_BYTES, remaining))
                    if not chunk:
                        raise BackupEncryptionError("encrypted database snapshot is truncated")
                    remaining -= len(chunk)
                    writer.write(decryptor.update(chunk))
                tag = reader.read(TAG_BYTES)
                if len(tag) != TAG_BYTES or reader.read(1):
                    raise BackupEncryptionError("encrypted database snapshot has an invalid length")
                # GCM authenticity is established only when finalize succeeds. The
                # destination is private staging data and is removed on every error.
                decryptor.finalize_with_tag(tag)
                writer.flush()
                os.fsync(writer.fileno())
    except (InvalidTag, OSError, BackupEncryptionError) as exc:
        if created:
            try:
                destination.unlink(missing_ok=True)
            except OSError:
                pass
        if isinstance(exc, BackupEncryptionError):
            raise
        if isinstance(exc, InvalidTag):
            raise BackupEncryptionError("encrypted database authentication failed") from exc
        if isinstance(exc, FileExistsError):
            raise
        raise BackupEncryptionError("encrypted database could not be read") from exc
    except Exception:
        if created:
            try:
                destination.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    return destination


def key_fingerprint() -> str | None:
    """First 12 hex characters of SHA-256 of the key: shows whether the key changed, never the key itself."""
    import hashlib
    try:
        return hashlib.sha256(load_key()).hexdigest()[:12]
    except BackupEncryptionError:
        return None
