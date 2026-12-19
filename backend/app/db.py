"""Shared SQLite connection helpers."""
import os
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "amlpro_cases.sqlite3"


class ManagedConnection(sqlite3.Connection):
    """Commit or roll back a managed connection, then release its file handle."""

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def database_path() -> Path:
    return Path(os.getenv("AMLPRO_CASES_DB_PATH", str(DEFAULT_DB)))


def connect() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=15, factory=ManagedConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 15000")
    _ensure_wal(connection, path)
    return connection


_WAL_DONE: set = set()


def _ensure_wal(connection, path) -> None:
    """Write-ahead logging, once per database file: long read-only work (dataset recounts, verification, backups) no longer
    blocks sign-ins, audit records and other writes, which waited behind it in the default rollback-journal mode."""
    key = str(path)
    if key in _WAL_DONE or os.getenv("AMLPRO_SQLITE_JOURNAL", "wal").lower() != "wal":
        return
    try:
        mode = connection.execute("PRAGMA journal_mode=WAL").fetchone()[0]
        if str(mode).lower() == "wal":
            _WAL_DONE.add(key)
    except sqlite3.OperationalError:
        pass  # another connection holds a lock; try again on the next connection

