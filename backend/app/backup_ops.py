"""Backups on the running service: a daily automatic backup, a restore drill after every backup, and a Super
Admin download for an off-site copy.

* Daily backup (AMLPRO_BACKUP_INTERVAL_HOURS, default 24; 0 turns it off) into the backup folder, keeping the
  newest AMLPRO_BACKUP_KEEP (default 7). This protects against bad changes and accidental deletion; it does not
  protect against losing the whole volume, which is why the download exists.
* Restore drill: verify every file hash in the manifest, copy the database to a temporary folder, open it,
  run the SQLite integrity check, verify the audit hash chain and count key tables. The live data is never
  touched. The latest drill result is kept next to the backups.
* Download (Super Admin, recent sign-in with MFA): a zip of one backup. Encryption keys are never inside a
  backup, so evidence files in it stay encrypted; the database holds account e-mails and password hashes, so
  store the download privately (for example an encrypted drive).
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app import audit
from app.auth import require_recent_authentication, require_roles
from app.backup import create_backup, materialize_backup_database, verify_backup
from app.roles import SUPER_ADMIN

log = logging.getLogger("amlpro.backup")
router = APIRouter(prefix="/api/v1/admin/backups", tags=["Backups (Super Admin)"])
NAME_RE = re.compile(r"^amlpro-backup-\d{8}T\d{6,12}Z$")
DRILL_FILE = "last_restore_drill.json"
KEY_TABLES = ("users", "cases", "audit_log", "investigations", "monitor_alerts", "mbal_labels")


def backup_dir() -> Path:
    from app.control_centre import backup_dir as configured
    return configured()


def interval_hours() -> float:
    try:
        return float(os.getenv("AMLPRO_BACKUP_INTERVAL_HOURS", "24"))
    except ValueError:
        return 24.0


def keep() -> int:
    try:
        return max(1, int(os.getenv("AMLPRO_BACKUP_KEEP", "7")))
    except ValueError:
        return 7


class BackupSpaceLimit(RuntimeError):
    """The next backup would not fit in the backup space ceiling; existing backups are kept."""


def max_total_bytes() -> int:
    """Zero-spend ceiling (S1.16) for all kept backups together, so backups never fill the free volume.
    Default 2 GiB (AMLPRO_BACKUP_MAX_TOTAL_BYTES), but never more than AMLPRO_BACKUP_MAX_VOLUME_SHARE (default 40%)
    of the disk the database lives on: a small volume (for example 500 MB) is not filled by backups."""
    try:
        configured = max(1, int(os.getenv("AMLPRO_BACKUP_MAX_TOTAL_BYTES", str(2 * 1024 ** 3))))
    except ValueError:
        configured = 2 * 1024 ** 3
    try:
        import shutil
        from app.db import database_path
        share = min(0.9, max(0.05, float(os.getenv("AMLPRO_BACKUP_MAX_VOLUME_SHARE", "0.4"))))
        return max(1, min(configured, int(shutil.disk_usage(database_path().parent).total * share)))
    except (OSError, ValueError):
        return configured


def size_bytes(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.exists() else 0


def backups(folder: Path | None = None) -> list[Path]:
    folder = folder or backup_dir()
    return sorted((p for p in folder.glob("amlpro-backup-*") if p.is_dir() and NAME_RE.match(p.name)), reverse=True) \
        if folder.exists() else []


def prune(folder: Path | None = None) -> list[str]:
    """Keep the newest AMLPRO_BACKUP_KEEP backups, then drop the oldest until all kept backups fit in
    AMLPRO_BACKUP_MAX_TOTAL_BYTES. The newest backup is never removed."""
    removed = []
    kept = backups(folder)
    for old in kept[keep():]:
        shutil.rmtree(old, ignore_errors=True)
        removed.append(old.name)
    kept = kept[:keep()]
    sizes = {p: size_bytes(p) for p in kept}
    while len(kept) > 1 and sum(sizes[p] for p in kept) > max_total_bytes():
        old = kept.pop()
        shutil.rmtree(old, ignore_errors=True)
        removed.append(old.name)
    return removed


def restore_drill(target: Path) -> dict:
    """Prove a backup restores, without touching live data."""
    result = {"backup": target.name, "checked_at": datetime.now(timezone.utc).isoformat(), "passed": False}
    check = verify_backup(target)
    result["manifest_valid"] = bool(check.get("valid"))
    result["problems"] = list(check.get("problems") or [])[:5]
    with tempfile.TemporaryDirectory(prefix="amlpro-drill-") as tmp:
        restored = Path(tmp) / "restored.sqlite3"
        try:
            materialize_backup_database(target, restored)
            with closing(sqlite3.connect(f"file:{restored}?mode=ro", uri=True)) as db:
                db.row_factory = sqlite3.Row
                result["integrity"] = db.execute("PRAGMA integrity_check").fetchone()[0]
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                result["rows"] = {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in KEY_TABLES if t in tables}
                try:
                    chain = audit.verify_chain(db)
                    result["audit_chain_valid"] = bool(chain["valid"])
                except Exception as exc:  # reported, not raised
                    result["audit_chain_valid"] = None
                    result["problems"].append(f"audit chain check failed: {type(exc).__name__}")
        except (OSError, sqlite3.Error, ValueError) as exc:
            result["integrity"] = None
            result["rows"] = {}
            result["audit_chain_valid"] = None
            result["problems"].append(f"database restore check failed: {type(exc).__name__}")
    result["passed"] = result["manifest_valid"] and result["integrity"] == "ok" and result.get("audit_chain_valid") is True \
        and result["rows"].get("users", 0) > 0
    (target.parent / DRILL_FILE).write_text(json.dumps(result, indent=2))
    audit.record_standalone("backup.restore_drill", actor={"email": "system:backup"}, target_type="backup", target_id=target.name,
                            details={"passed": result["passed"], "integrity": result["integrity"]})
    return result


def backup_and_drill() -> dict:
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    existing = backups(folder)
    if existing and size_bytes(existing[0]) > max_total_bytes():
        # The next backup will be about as large as the last one: refuse before writing, keep what exists.
        raise BackupSpaceLimit(f"The last backup is {size_bytes(existing[0])} bytes, above the backup space limit of "
                               f"{max_total_bytes()} bytes (AMLPRO_BACKUP_MAX_TOTAL_BYTES). No new backup was written; "
                               "download the latest backup and raise the limit only within the free volume size.")
    # Never fill the volume: a backup needs about the database's size in free space, plus a margin.
    import shutil
    from app.db import database_path
    need = (database_path().stat().st_size if database_path().exists() else 0) + 300 * 1024 * 1024
    free = shutil.disk_usage(folder).free
    if free < need:
        raise BackupSpaceLimit(f"Only {free} bytes are free on the volume and a backup needs about {need}. No backup was written.")
    before = {p.name for p in folder.glob("amlpro-backup-*")}
    try:
        target = create_backup(folder)
    except Exception as exc:
        # Remove a half-written backup folder so it is never mistaken for a good one, and record why it failed.
        for p in folder.glob("amlpro-backup-*"):
            if p.name not in before and p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
        record_error(exc)
        raise
    drill = restore_drill(target)
    removed = prune(folder)
    return {"backup": target.name, "drill": drill, "pruned": removed}


def backup_time(path: Path) -> datetime | None:
    m = re.match(r"amlpro-backup-(\d{8}T\d{6})\d*Z$", path.name)
    return datetime.strptime(m.group(1), "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc) if m else None


def drill_latest_since(since: datetime, table: str, expected_rows: int) -> dict | None:
    """Re-drill the newest backup if it was written after `since`; return the drill only when it passed and the
    restored copy holds exactly `expected_rows` rows of `table`. Lets a caller rely on an existing fresh backup
    instead of writing a second full copy when the volume has no room for one."""
    existing = backups()
    if not existing:
        return None
    t = backup_time(existing[0])
    if t is None or t < since:
        return None
    drill = restore_drill(existing[0])
    if drill.get("passed") and drill.get("rows", {}).get(table) == expected_rows:
        return {"backup": existing[0].name, "drill": drill, "pruned": [], "reused": True}
    return None


ERROR_FILE = "last-backup-error.json"


def record_error(exc: BaseException) -> None:
    try:
        folder = backup_dir()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ERROR_FILE).write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "error": type(exc).__name__,
                                                     "message": str(exc)[:300]}))
    except OSError:
        pass


def last_error() -> dict | None:
    try:
        return json.loads((backup_dir() / ERROR_FILE).read_text())
    except (OSError, ValueError):
        return None


def last_drill() -> dict | None:
    path = backup_dir() / DRILL_FILE
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


async def background_loop(first_delay: float = 300):
    """Daily backup + drill. Failures are logged and retried at the next interval; they never stop the service."""
    await asyncio.sleep(first_delay)
    while True:
        try:
            latest = backups()
            age_h = None
            if latest:
                stamp = latest[0].name.removeprefix("amlpro-backup-")[:15]
                age_h = (datetime.now(timezone.utc) - datetime.strptime(stamp, "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)).total_seconds() / 3600
            if age_h is None or age_h >= interval_hours():
                result = await asyncio.to_thread(backup_and_drill)
                log.info("backup created: %s drill passed: %s", result["backup"], result["drill"]["passed"])
        except Exception as exc:  # noqa: BLE001
            log.warning("automatic backup failed: %s", type(exc).__name__)
            record_error(exc)
        await asyncio.sleep(1800)


admin = Depends(require_roles(SUPER_ADMIN))


@router.get("")
def list_backups(user=admin):
    items = []
    for b in backups()[:20]:
        try:
            m = json.loads((b / "manifest.json").read_text())
        except (OSError, ValueError):
            m = {}
        items.append({"name": b.name, "created_at": m.get("created_at"), "integrity": m.get("sqlite_integrity_check"),
                      "files": len(m.get("files", {}))})
    return {"items": items, "last_drill": last_drill(), "last_error": last_error(), "interval_hours": interval_hours(), "keep": keep(),
            "space": {"used_bytes": sum(size_bytes(b) for b in backups()), "limit_bytes": max_total_bytes()},
            "note": "Backups live on the server volume. Download one regularly and keep it on an encrypted drive: "
                    "it contains account e-mails and password hashes. Encryption keys are never included."}


@router.post("")
def create_now(user=admin, _step_up=Depends(require_recent_authentication)):
    try:
        result = backup_and_drill()
    except BackupSpaceLimit as exc:
        audit.record_standalone("backup.space_limit_reached", actor=user, outcome="denied", target_type="backup",
                                details={"limit_bytes": max_total_bytes()})
        raise HTTPException(status_code=507, detail={"code": "backup_space_limit_reached", "message": str(exc)})
    except (OSError, sqlite3.Error, FileNotFoundError) as exc:
        raise HTTPException(status_code=500, detail=f"Backup failed: {type(exc).__name__}")
    audit.record_standalone("backup.requested", actor=user, target_type="backup", target_id=result["backup"],
                            details={"drill_passed": result["drill"]["passed"]})
    return result


@router.get("/{name}/download")
def download(name: str, user=admin, _step_up=Depends(require_recent_authentication)):
    if not NAME_RE.match(name):
        raise HTTPException(status_code=404, detail="Backup not found")
    target = backup_dir() / name
    if not target.is_dir() or target.is_symlink():
        raise HTTPException(status_code=404, detail="Backup not found")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(target.rglob("*")):
            if path.is_file() and not path.is_symlink():
                zf.write(path, f"{name}/{path.relative_to(target).as_posix()}")
    audit.record_standalone("backup.downloaded", actor=user, target_type="backup", target_id=name)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}.zip"', "Cache-Control": "no-store"})
