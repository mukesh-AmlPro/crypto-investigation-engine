"""Wallets that Tether froze on TRON, from the USDT contract's own events (roadmap S7.18.03, S2.13).

The contract writes AddedBlackList, RemovedBlackList and DestroyedBlackFunds itself, so every row can be checked by its transaction. A copy of
all events since June 2020 is part of the app; once a day the newer ones are read from TronGrid (no key needed, one or two questions).

What a freeze means: the issuer decided to block the address, often after a request of an authority. It is no court finding and no sanctions
listing. It is shown as a label with its date and transaction, and it does not count in a risk score. An address that is not in the list is not
shown to be clean: Circle's coins and other networks are not in it. Whether an address is blocked at this moment is asked from the contract
itself (stablecoin_freeze.py).
"""
from __future__ import annotations

import gzip
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

NETWORK, TOKEN, ISSUER = "tron", "USDT", "Tether"
CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
EVENTS = ("AddedBlackList", "RemovedBlackList", "DestroyedBlackFunds")
CATEGORY, ORIGIN = "issuer-freeze", "issuer_freeze"
COLUMNS = ("address", "frozen_at", "frozen_tx", "released_at", "released_tx", "destroyed_at", "destroyed_tx", "destroyed_units")
BUNDLE = Path(__file__).parent / "open_lists" / "tron_usdt_freezes.tsv.gz"
REFRESH_HOURS = 24
MAX_PAGES = 60


def _address(value) -> str | None:
    """An address as the event writes it (hex without the TRON prefix, or already as text)."""
    from app.chains.validation import b58encode
    text = str(value or "")
    if text.startswith("T") and len(text) == 34:
        return text
    body = text[-40:]
    if len(body) != 40 or any(c not in "0123456789abcdefABCDEF" for c in body):
        return None
    raw = bytes.fromhex("41" + body)
    return b58encode(raw + hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4])


async def read_events(adapter, name: str, since_ms: int = 0) -> list[list]:
    """[address, time in ms, transaction, units] of one event, newest first. Raises when a page is missing: half a list is no list."""
    rows, mark = [], None
    for _ in range(MAX_PAGES):
        params = {"event_name": name, "limit": 200, "order_by": "block_timestamp,desc", "only_confirmed": "true", "min_block_timestamp": since_ms}
        page = await adapter.request("GET", f"{adapter.base_url}/v1/contracts/{CONTRACT}/events", params={**params, **({"fingerprint": mark} if mark else {})}, cache=False)
        if not isinstance(page, dict) or not isinstance(page.get("data"), list):
            raise ValueError("The event list has an unexpected form")
        for e in page["data"]:
            result = e.get("result") or {}
            address = _address(result.get("_user") or result.get("_blackListedUser") or result.get("0"))
            if address and isinstance(e.get("block_timestamp"), int):
                rows.append([address, e["block_timestamp"], e.get("transaction_id") or "", result.get("_balance") or result.get("1")])
        mark = (page.get("meta") or {}).get("fingerprint")
        if not mark or not page["data"]:
            return rows
    raise ValueError("The event list is longer than expected")


def fold(events: dict[str, list]) -> dict[str, dict]:
    """One row per address: its first freeze, its last release (only when no later freeze followed) and what was destroyed."""
    rows: dict[str, dict] = {}
    last: dict[str, int] = {}
    for address, at, tx, _u in sorted(events.get("AddedBlackList") or [], key=lambda e: e[1]):
        rows.setdefault(address, {**dict.fromkeys(COLUMNS), "address": address, "frozen_at": at, "frozen_tx": tx})
        last[address] = at
    for address, at, tx, _u in sorted(events.get("RemovedBlackList") or [], key=lambda e: e[1]):
        if address in rows and at >= last[address]:
            rows[address].update(released_at=at, released_tx=tx)
    for address, at, tx, units in sorted(events.get("DestroyedBlackFunds") or [], key=lambda e: e[1]):
        if address in rows:
            rows[address].update(destroyed_at=at, destroyed_tx=tx, destroyed_units=str(int(rows[address]["destroyed_units"] or 0) + int(units or 0)))
    return rows


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS issuer_freezes (network TEXT NOT NULL, token TEXT NOT NULL, address TEXT NOT NULL, frozen_at INTEGER NOT NULL,
                  frozen_tx TEXT NOT NULL, released_at INTEGER, released_tx TEXT, destroyed_at INTEGER, destroyed_tx TEXT, destroyed_units TEXT,
                  PRIMARY KEY (network, address, token))""")
    db.execute("""CREATE TABLE IF NOT EXISTS issuer_freeze_reads (network TEXT NOT NULL, token TEXT NOT NULL, read_at TEXT NOT NULL, newest_event INTEGER,
                  added INTEGER NOT NULL DEFAULT 0, changed INTEGER NOT NULL DEFAULT 0, error TEXT)""")
    if not db.execute("SELECT 1 FROM issuer_freezes LIMIT 1").fetchone():
        lines = gzip.decompress(BUNDLE.read_bytes()).decode("ascii").splitlines()
        rows = [dict(zip(COLUMNS, line.split("\t"))) for line in lines]
        db.executemany(f"INSERT OR IGNORE INTO issuer_freezes (network,token,{','.join(COLUMNS)}) VALUES (?,?{',?' * len(COLUMNS)})",
                       [(NETWORK, TOKEN, *(r.get(k) or None for k in COLUMNS)) for r in rows])


def apply(db, events: dict[str, list]) -> dict:
    """Adds newer events to the stored rows. Reading the same events twice changes nothing."""
    ensure_schema(db)
    added = changed = 0
    for address, at, tx, _u in sorted(events.get("AddedBlackList") or [], key=lambda e: e[1]):
        row = db.execute("SELECT frozen_at, released_at FROM issuer_freezes WHERE network=? AND token=? AND address=?", (NETWORK, TOKEN, address)).fetchone()
        if row is None:
            db.execute("INSERT INTO issuer_freezes (network,token,address,frozen_at,frozen_tx) VALUES (?,?,?,?,?)", (NETWORK, TOKEN, address, at, tx))
            added += 1
        elif row["released_at"] and at > row["released_at"]:  # frozen once more: it is not released any longer
            db.execute("UPDATE issuer_freezes SET released_at=NULL, released_tx=NULL WHERE network=? AND token=? AND address=?", (NETWORK, TOKEN, address))
            changed += 1
    for name, column in (("RemovedBlackList", "released"), ("DestroyedBlackFunds", "destroyed")):
        for address, at, tx, units in sorted(events.get(name) or [], key=lambda e: e[1]):
            row = db.execute(f"SELECT frozen_at, {column}_at, destroyed_units FROM issuer_freezes WHERE network=? AND token=? AND address=?", (NETWORK, TOKEN, address)).fetchone()
            if row is None or at < row["frozen_at"] or (row[f"{column}_at"] or 0) >= at:
                continue
            db.execute(f"UPDATE issuer_freezes SET {column}_at=?, {column}_tx=? WHERE network=? AND token=? AND address=?", (at, tx, NETWORK, TOKEN, address))
            if column == "destroyed":
                db.execute("UPDATE issuer_freezes SET destroyed_units=? WHERE network=? AND token=? AND address=?",
                           (str(int(row["destroyed_units"] or 0) + int(units or 0)), NETWORK, TOKEN, address))
            changed += 1
    return {"added": added, "changed": changed}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def day(ms: int | None) -> str | None:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d") if ms else None


def newest(db) -> int:
    ensure_schema(db)
    return db.execute("SELECT MAX(MAX(frozen_at, COALESCE(released_at,0), COALESCE(destroyed_at,0))) FROM issuer_freezes").fetchone()[0] or 0


def refresh_due() -> bool:
    from app.db import connect
    from app.intel.sanctions import refresh_hours
    if refresh_hours() <= 0:  # the same switch as the sanctions lists: no reading in tests or offline
        return False
    with connect() as db:
        ensure_schema(db)
        row = db.execute("SELECT read_at FROM issuer_freeze_reads WHERE error IS NULL ORDER BY read_at DESC LIMIT 1").fetchone()
    return row is None or _now() - datetime.fromisoformat(row["read_at"]) >= timedelta(hours=REFRESH_HOURS)


async def refresh() -> dict:
    from app.chains.registry import get_adapter
    from app.db import connect
    with connect() as db:
        since = newest(db)
    error, events = None, {}
    try:
        adapter = get_adapter(NETWORK)
        for name in EVENTS:
            events[name] = await read_events(adapter, name, since)
    except Exception as exc:  # the stored list stays as it is; the next hour tries again
        error = f"{type(exc).__name__}: {str(exc)[:200]}"
    with connect() as db:
        done = {"added": 0, "changed": 0} if error else apply(db, events)
        db.execute("INSERT INTO issuer_freeze_reads (network,token,read_at,newest_event,added,changed,error) VALUES (?,?,?,?,?,?,?)",
                   (NETWORK, TOKEN, _now().isoformat(), newest(db), done["added"], done["changed"], error))
        db.execute("DELETE FROM issuer_freeze_reads WHERE rowid NOT IN (SELECT rowid FROM issuer_freeze_reads ORDER BY read_at DESC LIMIT 400)")
    return {**done, "error": error}


def lookup(db, network: str, addresses: list[str]) -> dict[str, dict]:
    if network != NETWORK or not addresses:
        return {}
    ensure_schema(db)
    out, unique = {}, list(dict.fromkeys(addresses))
    for i in range(0, len(unique), 400):
        part = unique[i:i + 400]
        for r in db.execute(f"SELECT * FROM issuer_freezes WHERE network=? AND address IN ({','.join('?' * len(part))})", (network, *part)):
            out[r["address"]] = dict(r)
    return out


def as_label(row: dict) -> dict:
    """The row in the form of an address label, so that every page that shows labels shows it. Made up for the answer, not stored twice."""
    frozen, released = day(row["frozen_at"]), day(row["released_at"])
    burnt = f", {int(row['destroyed_units'] or 0) / 1e6:,.0f} {row['token']} destroyed on {day(row['destroyed_at'])}" if row["destroyed_at"] else ""
    text = f"Frozen by {ISSUER} on {frozen}" + (f", released on {released}" if released else "") + burnt
    return {"id": f"{ORIGIN}:{row['address']}", "network": row["network"], "address": row["address"], "label": text, "category": CATEGORY if not released else "other",
            "classification": "INDEPENDENTLY VERIFIED", "source": f"{row['token']} contract, event AddedBlackList",
            "source_url": f"https://tronscan.org/#/transaction/{row['frozen_tx']}", "publication_date": frozen, "retrieved_at": frozen,
            "evidence_reference": f"Transaction {row['frozen_tx']}" + (f"; released in {row['released_tx']}" if released else ""), "confidence": "high",
            "last_reviewed": frozen, "created_by": "system:issuer_freezes", "tenant_id": None, "origin": ORIGIN, "active": 1, "review_status": "approved",
            "entity": "", "first_identified": frozen, "effective_date": frozen, "relationship": "direct",
            "analyst_notes": "The issuer decided to block this address. That is no court finding and no sanctions listing, and it does not count in the risk score.",
            "reviewed_by": None, "source_last_verified": None, "expires_at": None}


def status(db) -> dict:
    ensure_schema(db)
    n = db.execute("SELECT COUNT(*) total, SUM(released_at IS NOT NULL) released, SUM(destroyed_at IS NOT NULL) destroyed, MIN(frozen_at) first FROM issuer_freezes").fetchone()
    reads = db.execute("SELECT read_at, error FROM issuer_freeze_reads ORDER BY read_at DESC LIMIT 1").fetchone()
    good = db.execute("SELECT read_at FROM issuer_freeze_reads WHERE error IS NULL ORDER BY read_at DESC LIMIT 1").fetchone()
    return {"network": NETWORK, "token": TOKEN, "issuer": ISSUER, "contract": CONTRACT, "frozen": n["total"], "released": n["released"] or 0, "destroyed": n["destroyed"] or 0,
            "since": day(n["first"]), "newest_event": day(newest(db)), "last_read": good["read_at"] if good else None, "last_error": reads["error"] if reads else None}
