import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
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



def test_legacy_case_schema_restores_and_migrates_in_a_fresh_process(populated, tmp_path):
    _, case_id, _ = populated
    db_path = database_path()
    with closing(sqlite3.connect(db_path)) as db, db:
        # Emulate a database created before tenant, assignee and reviewer columns existed.
        for index in ("idx_cases_tenant_updated", "idx_cases_owner", "idx_cases_assignee", "idx_cases_reviewer"):
            db.execute(f"DROP INDEX IF EXISTS {index}")
        for column in ("tenant_id", "owner_user_id", "assigned_user_id", "reviewer_user_id", "reviewer_email"):
            db.execute(f"ALTER TABLE cases DROP COLUMN {column}")
    backend = Path(__file__).resolve().parents[1]

    def run(*args):
        completed = subprocess.run([sys.executable, *map(str, args)], cwd=backend,
                                   capture_output=True, text=True, timeout=60)
        assert completed.returncode == 0, completed.stdout + completed.stderr
        return completed.stdout

    created = json.loads(run("-m", "app.backup", "create", "--output", tmp_path / "legacy-backups"))
    backup = created["backup"]
    assert created["valid"]
    assert json.loads(run("-m", "app.backup", "verify", backup))["valid"]
    db_path.unlink()
    run("-m", "app.backup", "restore", backup, "--force")

    with closing(sqlite3.connect(db_path)) as db:
        assert "tenant_id" not in {row[1] for row in db.execute("PRAGMA table_info(cases)")}

    run("-c", """
from contextlib import closing
import sqlite3
import sys
from fastapi.testclient import TestClient
from app import audit
from app.db import database_path
from app.main import app

with TestClient(app) as client:
    response = client.get('/ready')
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'ready'
    with closing(sqlite3.connect(database_path())) as db:
        case = db.execute('SELECT title, tenant_id FROM cases WHERE id=?', (sys.argv[1],)).fetchone()
        assert case == ('Backup case', 'default'), case
        columns = {row[1] for row in db.execute('PRAGMA table_info(cases)')}
        assert {'reviewer_user_id', 'reviewer_email'} <= columns, columns
        indexes = {row[1] for row in db.execute('PRAGMA index_list(cases)')}
        assert 'idx_cases_reviewer' in indexes, indexes
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert audit.verify_chain()['valid']
""", case_id)


def test_restore_evidence_requires_separately_recovered_keys(populated, tmp_path, monkeypatch):
    from cryptography.fernet import Fernet
    from app.crypto_utils import audit_signing_key, decrypt_bytes

    client, case_id, original = populated
    source_dir = database_path().parent
    previous_key = (source_dir / ".amlpro_dev_encryption.key").read_text().strip()
    current_key = Fernet.generate_key().decode()
    signing_key = audit_signing_key().decode()
    original_file = next(vault_root().rglob("*.enc")).relative_to(vault_root())
    monkeypatch.setenv("AMLPRO_ENCRYPTION_KEY", current_key)
    monkeypatch.setenv("AMLPRO_ENCRYPTION_KEYS_PREVIOUS", previous_key)
    response = client.post(f"/api/v1/cases/{case_id}/evidence/files",
                           files={"file": ("after-rotation.txt", b"rotated-evidence", "text/plain")})
    assert response.status_code in (200, 201), response.text
    rotated = response.json()
    backup = create_backup(tmp_path / "backups")
    assert not list(backup.rglob("*.key"))

    destination = tmp_path / "restore-host"
    destination.mkdir()
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(destination / "database.sqlite3"))
    monkeypatch.setenv("AMLPRO_AUDIT_SIGNING_KEY", signing_key)
    monkeypatch.delenv("AMLPRO_ENCRYPTION_KEYS_PREVIOUS")
    restore_backup(backup)
    ciphertext = (vault_root() / original_file).read_bytes()
    with pytest.raises(ValueError, match="unknown key"):
        decrypt_bytes(ciphertext)

    rotated_download = f"/api/v1/cases/{case_id}/evidence/files/{rotated['id']}/download"
    assert client.get(rotated_download).content == b"rotated-evidence"
    monkeypatch.setenv("AMLPRO_ENCRYPTION_KEYS_PREVIOUS", previous_key)
    original_download = f"/api/v1/cases/{case_id}/evidence/files/{original['id']}/download"
    assert client.get(original_download).content == b"evidence-bytes"
    assert audit.verify_chain()["valid"]
