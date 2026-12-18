"""Backup space never exceeds a share of the volume (small Railway volumes)."""
from collections import namedtuple

from app import backup_ops


def test_backup_cap_is_bounded_by_volume_share(monkeypatch):
    import shutil
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Usage(500 * 1024 ** 2, 0, 500 * 1024 ** 2))
    monkeypatch.delenv("AMLPRO_BACKUP_MAX_TOTAL_BYTES", raising=False)
    assert backup_ops.max_total_bytes() == int(500 * 1024 ** 2 * 0.4)
    monkeypatch.setenv("AMLPRO_BACKUP_MAX_TOTAL_BYTES", str(10 * 1024 ** 2))
    assert backup_ops.max_total_bytes() == 10 * 1024 ** 2
