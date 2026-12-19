"""Backup key: canonical base64 or 64 hex characters; fingerprint never reveals the key."""
import os

from app import backup_crypto


def test_hex_key_and_fingerprint(monkeypatch):
    monkeypatch.setenv(backup_crypto.BACKUP_KEY_ENV, "ab" * 32)
    assert backup_crypto.load_key() == bytes.fromhex("ab" * 32)
    fp = backup_crypto.key_fingerprint()
    assert len(fp) == 12 and "ab" * 6 != fp
    monkeypatch.setenv(backup_crypto.BACKUP_KEY_ENV, "zz" * 32)
    try:
        backup_crypto.load_key()
        raise AssertionError("bad key accepted")
    except backup_crypto.BackupEncryptionError:
        pass
    monkeypatch.delenv(backup_crypto.BACKUP_KEY_ENV)
    assert backup_crypto.key_fingerprint() is None
