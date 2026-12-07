import json
import os
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import audit
from app.backup import create_backup, restore_backup, verify_backup
from app.db import database_path
from app.evidence_vault import vault_root
from app.main import app


@pytest.fixture()
def populated():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    client = TestClient(app)
    case_id = client.post("/api/v1/cases", json={"title": "Backup case"}).json()["id"]
    item = client.post(f"/api/v1/cases/{case_id}/evidence/files",
                       files={"file": ("a.txt", b"evidence-bytes", "text/plain")}).json()
    return client, case_id, item


def test_backup_verify_and_restore_round_trip(populated, tmp_path):
    client, case_id, item = populated
    backup = create_backup(tmp_path / "backups")
    result = verify_backup(backup)
    assert result["valid"], result
    assert result["audit_chain_at_backup"]["valid"] is True

    # Simulate data loss, then restore.
    os.remove(database_path())
    for path in vault_root().rglob("*.enc"):
        path.unlink()
    restored = restore_backup(backup, force=True)
    assert restored["previous_data_moved_to"]
    download = client.get(f"/api/v1/cases/{case_id}/evidence/files/{item['id']}/download")
    assert download.status_code == 200 and download.content == b"evidence-bytes"
    assert audit.verify_chain()["valid"] is True


def test_tampered_backup_is_rejected(populated, tmp_path):
    backup = create_backup(tmp_path / "backups")
    enc = next((backup / "evidence").rglob("*.enc"))
    enc.write_bytes(enc.read_bytes() + b"x")
    result = verify_backup(backup)
    assert result["valid"] is False
    with pytest.raises(RuntimeError, match="verification failed"):
        restore_backup(backup, force=True)


def test_restore_refuses_to_overwrite_without_force(populated, tmp_path):
    backup = create_backup(tmp_path / "backups")
    with pytest.raises(RuntimeError, match="--force"):
        restore_backup(backup)


def test_backup_does_not_contain_keys(populated, tmp_path):
    backup = create_backup(tmp_path / "backups")
    names = [p.name for p in backup.rglob("*")]
    assert not any(name.endswith(".key") for name in names)


def test_backup_manifest_rejects_path_traversal(populated, tmp_path):
    backup = create_backup(tmp_path / "backups")
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["files"]["../../outside.txt"] = {"sha256": "0" * 64, "size": 0}
    manifest_path.write_text(json.dumps(manifest))
    result = verify_backup(backup)
    assert result["valid"] is False
    assert any("unsafe manifest path" in problem for problem in result["problems"])


def test_legacy_windows_manifest_verifies_and_restores(populated, tmp_path):
    client, case_id, item = populated
    backup = create_backup(tmp_path / "backups")
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert any(path.startswith("evidence/") for path in manifest["files"])
    assert all("\\" not in path for path in manifest["files"])
    manifest["files"] = {path.replace("/", "\\"): meta for path, meta in manifest["files"].items()}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert verify_backup(backup)["valid"]
    restore_backup(backup, force=True)
    download = client.get(f"/api/v1/cases/{case_id}/evidence/files/{item['id']}/download")
    assert download.status_code == 200 and download.content == b"evidence-bytes"


def test_backup_rejects_duplicate_normalized_manifest_path(populated, tmp_path):
    backup = create_backup(tmp_path / "backups")
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    evidence_path = next(path for path in manifest["files"] if path.startswith("evidence/"))
    manifest["files"][evidence_path.replace("/", "\\")] = manifest["files"][evidence_path]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    result = verify_backup(backup)
    assert not result["valid"]
    assert any("unsafe manifest path" in problem for problem in result["problems"])


def test_restore_replaces_external_checkpoint_from_backup(populated, tmp_path, monkeypatch):
    checkpoint_dir = tmp_path / "external-checkpoints"
    monkeypatch.setenv("AMLPRO_AUDIT_CHECKPOINT_DIR", str(checkpoint_dir))
    audit.create_checkpoint(created_by="backup-test")
    backup = create_backup(tmp_path / "backups")
    checkpoint = checkpoint_dir / audit.CHECKPOINT_FILE
    backed_up = (backup / "checkpoints" / audit.CHECKPOINT_FILE).read_text()
    checkpoint.write_text('{"stale": true}\\n')
    restore_backup(backup, force=True)
    assert checkpoint.read_text() == backed_up


def test_restore_does_not_keep_target_only_stale_checkpoint(populated, tmp_path, monkeypatch):
    monkeypatch.delenv("AMLPRO_AUDIT_CHECKPOINT_DIR", raising=False)
    backup = create_backup(tmp_path / "backups")
    checkpoint_dir = tmp_path / "target-checkpoints"
    checkpoint_dir.mkdir()
    checkpoint = checkpoint_dir / audit.CHECKPOINT_FILE
    checkpoint.write_text('{"stale": true}\\n')
    monkeypatch.setenv("AMLPRO_AUDIT_CHECKPOINT_DIR", str(checkpoint_dir))
    restored = restore_backup(backup, force=True)
    assert not checkpoint.exists()
    assert any(audit.CHECKPOINT_FILE + ".pre-restore-" in item for item in restored["previous_data_moved_to"])


def test_restore_rolls_back_previous_data_when_install_fails(populated, tmp_path, monkeypatch):
    backup = create_backup(tmp_path / "backups")
    target_db = database_path()
    target_vault = vault_root()
    original_db = target_db.read_bytes()
    evidence_file = next(target_vault.rglob("*.enc"))
    original_evidence = evidence_file.read_bytes()

    original_rename = Path.rename

    def fail_vault_install(source, target):
        if ".restore-stage-" in source.name and target == target_vault:
            raise OSError("simulated evidence install failure")
        return original_rename(source, target)

    monkeypatch.setattr(Path, "rename", fail_vault_install)
    with pytest.raises(RuntimeError, match="previous data rollback attempted: simulated evidence install failure"):
        restore_backup(backup, force=True)

    assert target_db.read_bytes() == original_db
    assert evidence_file.exists()
    assert evidence_file.read_bytes() == original_evidence


def test_restore_cleans_partial_staging_when_evidence_copy_fails(populated, tmp_path, monkeypatch):
    import shutil

    backup = create_backup(tmp_path / "backups")
    target_db = database_path()
    target_vault = vault_root()
    original_copytree = shutil.copytree

    def fail_staged_evidence(source, destination, *args, **kwargs):
        if ".restore-stage-" in Path(destination).name:
            Path(destination).mkdir(parents=True, exist_ok=True)
            (Path(destination) / "partial.tmp").write_text("partial")
            raise OSError("simulated staging failure")
        return original_copytree(source, destination, *args, **kwargs)

    monkeypatch.setattr(shutil, "copytree", fail_staged_evidence)
    with pytest.raises(OSError, match="simulated staging failure"):
        restore_backup(backup, force=True)

    assert target_db.exists() and target_vault.exists()
    assert not list(target_db.parent.glob(target_db.name + ".restore-stage-*"))
    assert not list(target_vault.parent.glob(target_vault.name + ".restore-stage-*"))

