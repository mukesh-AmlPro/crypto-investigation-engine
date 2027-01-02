"""Will a dataset fit, measured and not guessed (roadmap S11.6.02; final roadmap S04-06, O05-06).

The bytes of a record are the bytes of its table in the real database divided by its rows. A target is then that figure times the number of addresses,
with room for one full copy as a backup. The importers check their own needs before the first row; this is the plan for larger targets.
"""
from __future__ import annotations

import shutil

from app.db import connect, database_path

SPARE = 0.15                 # of the volume stays free, for the write-ahead log, reports and evidence
COPIES = 2                   # the data itself and one backup beside it
SAMPLE = 1000                # rows that are written to measure a table that is not there yet
GOALS = (50_000_000, 100_000_000, 250_000_000, 1_000_000_000)


def table_bytes(db) -> dict[str, int]:
    """Bytes of each table with its indexes, read from SQLite itself."""
    owner = {r["name"]: r["tbl_name"] for r in db.execute("SELECT name, tbl_name FROM sqlite_master WHERE type IN ('table','index')")}
    out: dict[str, int] = {}
    for name, size in db.execute("SELECT name, SUM(pgsize) FROM dbstat GROUP BY name"):
        out[owner.get(name, name)] = out.get(owner.get(name, name), 0) + size
    return out


def measured(db, tables=("address_labels", "mbal_labels", "bitcoinheist_observed")) -> list[dict]:
    """Bytes per row of the address tables. Small tables are left out: their first page would look like a large record."""
    present = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    sizes, out = table_bytes(db), []
    for name in tables:
        if name in present and (rows := db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]) >= SAMPLE:
            out.append({"table": name, "rows": rows, "bytes": sizes.get(name, 0), "bytes_per_row": round(sizes.get(name, 0) / rows, 1)})
    return out


def room() -> dict:
    """Free bytes of the volume, and how many of them may be used."""
    use = shutil.disk_usage(database_path().parent)
    return {"total": use.total, "free": use.free, "usable": max(0, int(use.free - use.total * SPARE))}


def forecast(per_row: float, stored: int, free: dict, goals=GOALS) -> list[dict]:
    """What each goal needs on top of what is stored, and whether it fits."""
    out = []
    for goal in goals:
        need = int(max(0, goal - stored) * per_row * COPIES)
        out.append({"addresses": goal, "more_bytes": need, "fits": need <= free["usable"], "short_by": max(0, need - free["usable"])})
    return out


def plan(observed: int) -> dict:
    """For the Super Admin: measured sizes, and which targets this volume can hold."""
    with connect() as db:
        try:
            rows = measured(db)
        except Exception:  # dbstat is not part of every SQLite build
            return {"available": False, "reason": "This database cannot measure its tables."}
    free, smallest = room(), min((r["bytes_per_row"] for r in rows if r["table"] != "address_labels"), default=None)
    per_row = smallest or min((r["bytes_per_row"] for r in rows), default=None)
    if per_row is None:
        return {"available": False, "reason": f"No address table holds {SAMPLE:,} rows yet, so no size was measured.", "volume": free}
    return {"available": True, "measured": rows, "bytes_per_address": per_row, "volume": free, "goals": forecast(per_row, observed, free),
            "note": f"The smallest measured record is used, with one backup copy, and {SPARE:.0%} of the volume stays free. A larger volume costs money, so a goal that does not fit waits for the owner."}
