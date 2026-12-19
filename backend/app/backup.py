"""Consistent backup, verification and restore for AMLPro data.

Usage (from the backend directory):

    python -m app.backup create --output /backups
    python -m app.backup verify /backups/amlpro-backup-20261203T101500Z
    python -m app.backup restore /backups/amlpro-backup-20261203T101500Z --force

What is captured: a consistent SQLite online snapshot encrypted with a dedicated
AES-256-GCM key, the encrypted evidence vault and the optional external audit
checkpoint. The manifest records each file SHA-256. The encryption key is never
included: provision AMLPRO_BACKUP_ENCRYPTION_KEY through a separate secrets
manager. New backups fail closed when that distinct key is absent.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from app.backup_crypto import BACKUP_KEY_ENV, DATABASE_ENCRYPTION, BackupEncryptionError, decrypt_file, encrypt_file, load_key

from app.audit import CHECKPOINT_FILE, external_checkpoint_path, verify_chain
from app.db import database_path
from app.evidence_vault import vault_root

MANIFEST = "manifest.json"
FORMAT_VERSION = 1


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_backup(output_dir: Path) -> Path:
    # New snapshots fail closed unless a distinct backup-encryption key is configured.
    load_key()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = Path(output_dir) / f"amlpro-backup-{stamp}"
    target.mkdir(parents=True, exist_ok=False)
    os.chmod(target, 0o700)

    source_db = database_path()
    if not source_db.exists():
        raise FileNotFoundError(f"Database not found: {source_db}")

    evidence_src = vault_root()
    if evidence_src.exists():
        shutil.copytree(evidence_src, target / "evidence", ignore=shutil.ignore_patterns(".ready-*", "*.tmp-*"))
    checkpoint_src = external_checkpoint_path()
    if checkpoint_src is not None and checkpoint_src.exists():
        (target / "checkpoints").mkdir()
        shutil.copy2(checkpoint_src, target / "checkpoints" / CHECKPOINT_FILE)

    # SQLite's online backup API produces a transactionally consistent snapshot.
    # The plaintext staging file lives only in a private temporary directory and
    # is removed before the backup is returned; only AES-GCM ciphertext persists.
    with TemporaryDirectory(prefix="amlpro-db-snapshot-") as staging:
        try:
            os.chmod(staging, 0o700)
        except OSError:
            pass
        snapshot_db = Path(staging) / "amlpro.sqlite3"
        with closing(sqlite3.connect(str(source_db))) as src, closing(sqlite3.connect(str(snapshot_db))) as dst:
            src.backup(dst)

        with closing(sqlite3.connect(str(snapshot_db))) as db:
            db.row_factory = sqlite3.Row
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            try:
                chain = verify_chain(db)
                audit_summary = {"valid": chain["valid"], "entries": chain["entries_checked"],
                                 "head_hash": chain["head_hash"], "errors": chain["errors"][:5]}
            except Exception as exc:  # pragma: no cover - reported, not fatal
                audit_summary = {"valid": None, "error": str(exc)}
        encrypt_file(snapshot_db, target / "amlpro.sqlite3.enc")

    files = {}
    for path in sorted(p for p in target.rglob("*") if p.is_file() and p.name != MANIFEST):
        files[path.relative_to(target).as_posix()] = {"sha256": _sha256(path), "size": path.stat().st_size}
    manifest = {
        "format_version": FORMAT_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_database": str(source_db),
        "source_evidence_dir": str(evidence_src),
        "database_file": "amlpro.sqlite3.enc",
        "database_encryption": DATABASE_ENCRYPTION,
        "encryption_key_env": BACKUP_KEY_ENV,
        "sqlite_integrity_check": integrity,
        "audit_chain": audit_summary,
        "keys_included": False,
        "encryption_key_fingerprint": __import__("app.backup_crypto", fromlist=["x"]).key_fingerprint(),
        "files": files,
    }
    (target / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True))
    try:
        from app import audit
        audit.record_standalone("backup.created", actor={"email": "system:backup"}, target_type="backup",
                                target_id=target.name, details={"integrity": integrity, "audit_chain_valid": audit_summary.get("valid"),
                                                                "files": len(files), "database_encrypted": True})
    except Exception:  # pragma: no cover - auditing must not break a completed backup
        pass
    return target

def verify_backup(backup_dir: Path) -> dict:
    backup_dir = Path(backup_dir).resolve()
    problems = []
    try:
        manifest_path = backup_dir / MANIFEST
        if manifest_path.is_symlink() or not manifest_path.is_file():
            raise ValueError("manifest is missing or is a symbolic link")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("format_version") != FORMAT_VERSION:
            raise ValueError("unsupported backup manifest format")
        files = manifest.get("files")
        if not isinstance(files, dict):
            raise ValueError("manifest file list is missing")
        database_file = manifest.get("database_file", "amlpro.sqlite3")
        database_encryption = manifest.get("database_encryption")
        if database_file not in ("amlpro.sqlite3", "amlpro.sqlite3.enc") or database_file not in files:
            raise ValueError("manifest must list a supported database snapshot")
        if database_encryption not in (None, DATABASE_ENCRYPTION):
            raise ValueError("unsupported database encryption format")
        if database_encryption == DATABASE_ENCRYPTION and database_file != "amlpro.sqlite3.enc":
            raise ValueError("encrypted database filename is inconsistent")
        if database_encryption is None and database_file != "amlpro.sqlite3":
            raise ValueError("legacy database filename is inconsistent")
        if not isinstance(manifest.get("created_at"), str):
            raise ValueError("manifest creation timestamp is missing")
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        return {"valid": False, "problems": [f"invalid manifest: {exc}"], "files": 0,
                "created_at": None, "audit_chain_at_backup": None}

    listed = set()
    for rel, meta in files.items():
        # Manifest paths are untrusted input: reject absolute paths, traversal,
        # symlinks and malformed hash/size records before reading any file.
        # Format 1 backups made on Windows wrote backslash-separated paths.
        normalized = rel.replace("\\", "/")
        candidate = PurePosixPath(normalized)
        if (not rel or ("/" in rel and "\\" in rel) or candidate.is_absolute()
                or candidate.as_posix() != normalized
                or any(part.endswith((".", " ")) or ":" in part or "\0" in part for part in candidate.parts)
                or normalized in listed):
            problems.append(f"unsafe manifest path: {rel!r}")
            continue
        listed.add(normalized)
        path = backup_dir / candidate
        try:
            resolved = path.resolve(strict=True)
            if backup_dir not in resolved.parents or path.is_symlink() or not resolved.is_file():
                problems.append(f"unsafe or missing file: {rel}")
                continue
            if not isinstance(meta, dict) or not isinstance(meta.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", meta["sha256"]):
                problems.append(f"invalid hash metadata: {rel}")
                continue
            if not isinstance(meta.get("size"), int) or meta["size"] < 0:
                problems.append(f"invalid size metadata: {rel}")
                continue
            if resolved.stat().st_size != meta["size"]:
                problems.append(f"size mismatch: {rel}")
            if _sha256(resolved) != meta["sha256"]:
                problems.append(f"hash mismatch: {rel}")
        except OSError:
            problems.append(f"missing or unreadable: {rel}")

    actual = set()
    for item in backup_dir.rglob("*"):
        if item.is_symlink():
            problems.append(f"unexpected symbolic link: {item.relative_to(backup_dir)}")
        elif item.is_file() and item.name != MANIFEST:
            actual.add(item.relative_to(backup_dir).as_posix())
    for missing in sorted(listed - actual):
        problems.append(f"manifest file is not present under its listed name: {missing}")
    for extra in sorted(actual - listed):
        problems.append(f"unexpected file: {extra}")
    database_file = manifest.get("database_file", "amlpro.sqlite3")
    db_file = backup_dir / database_file
    if db_file.is_file() and not db_file.is_symlink():
        try:
            with TemporaryDirectory(prefix="amlpro-db-verify-") as temp:
                try:
                    os.chmod(temp, 0o700)
                except OSError:
                    pass
                materialized = Path(temp) / "amlpro.sqlite3"
                materialize_backup_database(backup_dir, materialized)
                with closing(sqlite3.connect(f"file:{materialized}?mode=ro", uri=True)) as db:
                    result = db.execute("PRAGMA integrity_check").fetchone()[0]
                    if result != "ok":
                        problems.append(f"sqlite integrity_check: {result}")
        except (OSError, sqlite3.DatabaseError, BackupEncryptionError, ValueError) as exc:
            problems.append(f"sqlite database unreadable: {exc}")
    return {"valid": not problems, "problems": problems, "files": len(files),
            "created_at": manifest["created_at"], "audit_chain_at_backup": manifest.get("audit_chain")}


def materialize_backup_database(backup_dir: Path, destination: Path) -> Path:
    """Write a verified-format database snapshot to a private recovery staging path."""
    backup_dir = Path(backup_dir)
    manifest = json.loads((backup_dir / MANIFEST).read_text(encoding="utf-8"))
    database_file = manifest.get("database_file", "amlpro.sqlite3")
    if database_file not in ("amlpro.sqlite3", "amlpro.sqlite3.enc"):
        raise ValueError("unsupported database snapshot path")
    source = backup_dir / database_file
    if source.is_symlink() or not source.is_file():
        raise ValueError("database snapshot is missing or unsafe")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if manifest.get("database_encryption") == DATABASE_ENCRYPTION:
        decrypt_file(source, destination)
    elif manifest.get("database_encryption") is None and database_file == "amlpro.sqlite3":
        shutil.copy2(source, destination)
    else:
        raise ValueError("database encryption metadata is inconsistent")
    return destination


def restore_backup(backup_dir: Path, force: bool = False) -> dict:
    backup_dir = Path(backup_dir)
    check = verify_backup(backup_dir)
    if not check["valid"]:
        raise RuntimeError("Backup verification failed: " + "; ".join(check["problems"][:10]))
    target_db = database_path()
    target_vault = vault_root()
    if (target_db.exists() or (target_vault.exists() and any(target_vault.iterdir()))) and not force:
        raise RuntimeError("Target data already exists. Stop the service and re-run with --force to replace it.")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    checkpoint_target = external_checkpoint_path()
    checkpoint_backup = backup_dir / "checkpoints" / CHECKPOINT_FILE
    targets = [target_db, target_vault]
    if checkpoint_target is not None:
        targets.append(checkpoint_target)

    # Prepare every replacement beside its destination before moving live data.
    # Same-filesystem renames make the install phase atomic per path.
    for path in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
    staged = {}
    staged_paths = []
    try:
        staged_db = target_db.with_name(target_db.name + f".restore-stage-{stamp}")
        staged_paths.append(staged_db)
        materialize_backup_database(backup_dir, staged_db)
        staged[target_db] = staged_db

        staged_vault = target_vault.with_name(target_vault.name + f".restore-stage-{stamp}")
        staged_paths.append(staged_vault)
        if (backup_dir / "evidence").exists():
            shutil.copytree(backup_dir / "evidence", staged_vault)
        else:
            staged_vault.mkdir(parents=True, exist_ok=False)
        staged[target_vault] = staged_vault

        if checkpoint_target is not None and checkpoint_backup.is_file():
            staged_checkpoint = checkpoint_target.with_name(checkpoint_target.name + f".restore-stage-{stamp}")
            staged_paths.append(staged_checkpoint)
            shutil.copy2(checkpoint_backup, staged_checkpoint)
            staged[checkpoint_target] = staged_checkpoint
    except Exception:
        for staged_path in reversed(staged_paths):
            try:
                if staged_path.is_dir() and not staged_path.is_symlink():
                    shutil.rmtree(staged_path)
                elif staged_path.exists() or staged_path.is_symlink():
                    staged_path.unlink()
            except OSError:
                pass
        raise

    moved = {}
    installed = []
    try:
        for target in targets:
            if target.exists():
                aside = target.with_name(target.name + f".pre-restore-{stamp}")
                target.rename(aside)
                moved[target] = aside
        for target, staged_path in staged.items():
            staged_path.rename(target)
            installed.append(target)
    except Exception as exc:
        rollback_errors = []
        for target in reversed(installed):
            try:
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                elif target.exists() or target.is_symlink():
                    target.unlink()
            except OSError as rollback_exc:
                rollback_errors.append(f"remove {target}: {rollback_exc}")
        for target, aside in reversed(list(moved.items())):
            try:
                if aside.exists():
                    aside.rename(target)
            except OSError as rollback_exc:
                rollback_errors.append(f"restore {target}: {rollback_exc}")
        detail = f"; rollback errors: {'; '.join(rollback_errors)}" if rollback_errors else ""
        raise RuntimeError(f"Restore failed; previous data rollback attempted: {exc}{detail}") from exc
    finally:
        for staged_path in staged_paths:
            try:
                if staged_path.is_dir() and not staged_path.is_symlink():
                    shutil.rmtree(staged_path)
                elif staged_path.exists() or staged_path.is_symlink():
                    staged_path.unlink()
            except OSError:
                pass

    return {"restored_from": str(backup_dir), "database": str(target_db),
            "evidence_dir": str(target_vault), "previous_data_moved_to": [str(path) for path in moved.values()]}

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="AMLPro backup and restore")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--output", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("backup_dir")
    restore = sub.add_parser("restore")
    restore.add_argument("backup_dir")
    restore.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "create":
        path = create_backup(Path(args.output))
        print(json.dumps({"backup": str(path), **verify_backup(path)}, indent=2))
    elif args.command == "verify":
        result = verify_backup(Path(args.backup_dir))
        print(json.dumps(result, indent=2))
        return 0 if result["valid"] else 1
    else:
        print(json.dumps(restore_backup(Path(args.backup_dir), args.force), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

