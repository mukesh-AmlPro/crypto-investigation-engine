"""Which version of every public list AMLPro used, and since when (roadmap S10.14.04).

Lists that ship with the application change with a release. At each start the files are compared with the last recorded version; a change adds
a row with the SHA-256, the number of entries and how many entries came and went. Downloaded sanctions lists have their own version records
and are listed beside them. A date asked for answers "which version was in use then", for a report that is questioned later. Records start
with the release that introduced them; earlier versions are said to be unknown.
"""
import gzip
import hashlib
import json
import logging
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.db import connect

router = APIRouter(prefix="/intel", tags=["Data transparency"])
APP = Path(__file__).resolve().parents[1]
FOLDERS = ("intel", "intel/label_packs", "intel/open_lists", "knowledge")
TYPES = {".json", ".gz", ".md"}
MAX_LISTED = 300
NOTE = "A changed entry counts as one removed and one added. A version is in use from the first start of the release that brought it, not from the date on which the publisher changed the list. The first record of a list says only that it was in use by then."
logger = logging.getLogger("amlpro.sources")


def _files() -> dict[str, Path]:
    found = {f"{folder}/{p.name}": p for folder in FOLDERS for p in sorted((APP / folder).iterdir()) if p.is_file() and p.suffix in TYPES}
    described = {name.split(".")[0] for name in found if name.endswith(".gz")}  # X.json only describes X.tsv.gz
    return {name: p for name, p in found.items() if name.endswith(".gz") or not (name.removesuffix(".json").removesuffix("_meta") in described)}


@lru_cache(maxsize=128)
def _marks(name: str, data: bytes) -> bytes | None:
    """A short mark for each entry, enough to count what came and went without storing the list again."""
    try:
        return b"".join(sorted({hashlib.sha256(e.encode()).digest()[:8] for e in entries(name, data)}))
    except (ValueError, OSError, EOFError, RecursionError):
        return None


def _split(marks: bytes | None) -> set | None:
    return None if marks is None else {marks[i:i + 8] for i in range(0, len(marks), 8)}


def entries(name: str, data: bytes) -> list[str]:
    """The entries of a list: lines of a text file, or the members of the longest list or table in a JSON file."""
    raw = gzip.decompress(data) if name.endswith(".gz") else data
    text = raw.decode("utf-8")
    if name.removesuffix(".gz").endswith(".json"):
        best: list = []

        def walk(value):
            nonlocal best
            members = value if isinstance(value, list) else [[k, v] for k, v in value.items()] if isinstance(value, dict) else []
            if len(members) > len(best):
                best = members
            for m in (value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()):
                if isinstance(m, (dict, list)):
                    walk(m)
        walk(json.loads(text))
        return [json.dumps(m, sort_keys=True, ensure_ascii=False) for m in best]
    return [line for line in text.splitlines() if line.strip()]


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS bundled_source_versions (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, sha256 TEXT, entries INTEGER, added INTEGER, removed INTEGER,
        marks BLOB, seen_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_bundled_source_versions ON bundled_source_versions(name, seq)")
    for op in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS bundled_source_versions_no_{op.lower()} BEFORE {op} ON bundled_source_versions
            BEGIN SELECT RAISE(ABORT, 'source versions are append-only'); END""")


def record(files: dict[str, Path] | None = None) -> int:
    """Add a row for each list that is new, changed or gone since the last start."""
    files, changed = _files() if files is None else files, 0
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        ensure_schema(db)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        last = {r["name"]: r for r in db.execute("SELECT * FROM bundled_source_versions WHERE seq IN (SELECT MAX(seq) FROM bundled_source_versions GROUP BY name)")}
        for name, path in files.items():
            data = path.read_bytes()
            digest, before = hashlib.sha256(data).hexdigest(), last.get(name)
            if before and before["sha256"] == digest:
                continue
            stored = _marks(name, data)
            marks, old = _split(stored), _split(before["marks"]) if before else None
            known = marks is not None and old is not None
            db.execute("INSERT INTO bundled_source_versions (name,sha256,entries,added,removed,marks,seen_at) VALUES (?,?,?,?,?,?,?)",
                       (name, digest, len(marks) if marks is not None else None, len(marks - old) if known else None, len(old - marks) if known else None,
                        stored, now))
            changed += 1
        for name, before in last.items():
            if name not in files and before["sha256"] is not None:
                db.execute("INSERT INTO bundled_source_versions (name,seen_at) VALUES (?,?)", (name, now))
                changed += 1
    return changed


def record_at_start() -> None:
    try:
        record()
    except Exception:  # noqa: BLE001 - a record of versions must never keep the application from starting
        logger.exception("The versions of the bundled lists could not be recorded")


def history(db, on: date | None = None) -> dict:
    from app.intel import sanctions
    ensure_schema(db)
    sanctions.ensure_schema(db)
    end = (datetime.combine(on, datetime.min.time(), timezone.utc) + timedelta(days=1)).isoformat() if on else "9999"
    rows = [{"kind": "bundled", "name": r["name"], "at": r["seen_at"], "sha256": r["sha256"], "entries": r["entries"], "added": r["added"], "removed": r["removed"], "gone": r["sha256"] is None}
            for r in db.execute("SELECT * FROM bundled_source_versions WHERE seen_at<? ORDER BY seq DESC", (end,))]
    rows += [{"kind": "downloaded", "name": r["source"], "at": r["retrieved_at"], "sha256": r["sha256"], "entries": r["address_count"], "added": r["added"], "removed": r["removed"],
              "gone": False, "published": r["publish_date"]} for r in db.execute("SELECT * FROM sanctions_versions WHERE status='success' AND retrieved_at<? ORDER BY retrieved_at DESC LIMIT 1000", (end,))]
    rows.sort(key=lambda r: r["at"], reverse=True)
    since = db.execute("SELECT MIN(seen_at) FROM bundled_source_versions").fetchone()[0]
    if on:
        latest: dict[str, dict] = {}
        for r in rows:
            latest.setdefault(r["name"], r)
        rows = [r for r in latest.values() if not r["gone"]]
        rows.sort(key=lambda r: r["name"])
    return {"on": on.isoformat() if on else None, "recorded_since": since, "before_records": bool(on and (not since or end <= since)), "items": rows[:MAX_LISTED], "more": max(0, len(rows) - MAX_LISTED), "note": NOTE}


@router.get("/source-history")
def source_history(on: date | None = Query(default=None), user=Depends(get_current_user)):
    with connect() as db:
        return history(db, on)
