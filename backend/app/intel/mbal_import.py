"""MBAL full import: every row, resumable, with quarantine and verified statistics (owner order 2026-12-19 10:01).

Owner instructions implemented here:
1. All 10,000,000 rows across all five networks; no category excluded.
2. Address, chain, entity, categories and source preserved (strings interned once in mbal_dict).
3. Duplicates (the same network, address, categories, entity and source) are stored once and counted; overlap with
   existing AMLPro labels is counted without merging, so every label keeps its own source.
4. Every address validated with the network's own rules; invalid or damaged rows (for example Bitcoin Base58
   addresses that were lowercased in the file) go to mbal_quarantine, row for row, with the reason.
5. The MBAL category "sanctioned" is kept as unverified intelligence: it never touches sanctions screening or the
   risk score and is shown as "not an official sanctions list match".
6. Licence: not stated by the publisher; rights unverified. Lookups carry that notice, and when AMLPRO_COMMERCIAL_USE=1
   the data is withheld unless AMLPRO_MBAL_RIGHTS_VERIFIED=1.
7. Storage: one WITHOUT ROWID table keyed by (network, address, categories, entity, source); EVM addresses stored as
   20 raw bytes; strings interned; batched inserts.
8. Resumable: progress and every counter are committed together every CHECKPOINT rows, so a restart continues from
   the last checkpoint with no double counting.
9. The staged zip is deleted only by finalize() after verification passed and a backup restore drill passed.
"""
import csv
import io
import json
import os
import re
import threading
import zipfile
from collections import Counter
from datetime import datetime, timezone

from app.chains.validation import InvalidAddress, validate
from app.db import connect

CHAINS = {"ethereum_mainnet": (1, "ethereum"), "bitcoin_mainnet": (2, "bitcoin"), "bnb_chain_mainnet": (3, "bnb-smart-chain"),
          "polygon_mainnet": (4, "polygon"), "avalanche_c_chain": (5, "avalanche-c")}
NET_NAME = {code: name for code, name in CHAINS.values()}
EVM = {1, 3, 4, 5}
HEX40 = re.compile(r"^0x[0-9a-fA-F]{40}$")
CHECKPOINT = 100_000
EXPECTED_ROWS = 10_000_000
SOURCE_INFO = {
    "name": "MBAL: 10 million annotated crypto addresses (Kaggle yidongchaintoolai/mbal-10m-crypto-address-label-dataset)",
    "url": "https://www.kaggle.com/datasets/yidongchaintoolai/mbal-10m-crypto-address-label-dataset",
    "licence": "Not stated by the publisher (no licence file in the archive, 2026-12-19). Rights unverified: non-commercial use "
               "only until the authors' permission or a licence is confirmed.",
    "provenance": "Research dataset; per-row 'source' column as published. Labels are investigative leads, never proof.",
}
_lock = threading.Lock()
_thread: threading.Thread | None = None


def now():
    return datetime.now(timezone.utc).isoformat()


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS mbal_labels (net INTEGER NOT NULL, address NOT NULL, cat INTEGER NOT NULL,
                  ent INTEGER NOT NULL, src INTEGER NOT NULL, PRIMARY KEY (net, address, cat, ent, src)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS mbal_dict (kind TEXT NOT NULL, id INTEGER NOT NULL, value TEXT NOT NULL,
                  PRIMARY KEY (kind, id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS mbal_quarantine (row_no INTEGER PRIMARY KEY, chain TEXT NOT NULL, address TEXT NOT NULL,
                  categories TEXT NOT NULL, entity TEXT NOT NULL, source TEXT NOT NULL, reason TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS mbal_import_state (id INTEGER PRIMARY KEY CHECK (id = 1), status TEXT NOT NULL,
                  rows_done INTEGER NOT NULL, started_at TEXT, updated_at TEXT, finished_at TEXT, error TEXT,
                  counters_json TEXT NOT NULL, verification_json TEXT, finalized_json TEXT)""")


def state(db=None) -> dict:
    own = db is None
    db = db or connect()
    try:
        ensure_schema(db)
        r = db.execute("SELECT * FROM mbal_import_state WHERE id=1").fetchone()
        if r is None:
            return {"status": "not started", "rows_done": 0, "counters": {}}
        out = dict(r)
        out["counters"] = json.loads(out.pop("counters_json") or "{}")
        out["verification"] = json.loads(out.pop("verification_json") or "null")
        out["finalized"] = json.loads(out.pop("finalized_json") or "null")
        return out
    finally:
        if own:
            db.close()


def _dict_ids(db) -> dict:
    ids = {"cat": {}, "ent": {}, "src": {}}
    for r in db.execute("SELECT kind, id, value FROM mbal_dict"):
        ids[r["kind"]][r["value"]] = r["id"]
    return ids


def _intern(db, ids, kind, value):
    table = ids[kind]
    i = table.get(value)
    if i is None:
        i = len(table) + 1
        table[value] = i
        db.execute("INSERT INTO mbal_dict (kind, id, value) VALUES (?,?,?)", (kind, i, value))
    return i


def key_address(net: int, address: str):
    """Stored form: EVM addresses as 20 raw bytes, everything else as text."""
    return bytes.fromhex(address[2:]) if net in EVM else address


def display_address(net: int, stored) -> str:
    return "0x" + stored.hex() if isinstance(stored, (bytes, memoryview)) and net in EVM else str(stored)


def check(chain: str, address: str) -> tuple[int | None, str | None, str | None]:
    """(network code, normalised address, quarantine reason)."""
    c = CHAINS.get(chain.strip())
    if c is None:
        return None, None, f"unknown chain '{chain[:40]}'"
    code, name = c
    a = address.strip()
    if not a:
        return code, None, "empty address"
    if code in EVM:
        return (code, a.lower(), None) if HEX40.match(a) else (code, None, "not a valid EVM address")
    try:
        return code, validate(name, a), None
    except InvalidAddress:
        lowered = a == a.lower() and a[:1] in ("1", "3")
        return code, None, ("Base58 address lowercased in the source file; original letters cannot be recovered"
                            if lowered else "not a valid Bitcoin address")


def _categories(raw: str) -> list[str]:
    return [c.strip().strip("'\"") for c in raw.strip().strip("[]").replace(";", ",").replace("|", ",").split(",") if c.strip().strip("'\"")]


def run(zip_path, member: str | None = None, stop: threading.Event | None = None) -> dict:
    """Import from the last checkpoint to the end. Safe to call again after any failure."""
    from app.intel.mbal import _address_member
    with connect() as db:
        ensure_schema(db)
        st = state(db)
        if st["status"] in ("verified", "finalized"):
            return st
        start = st["rows_done"]
        counters = st.get("counters") or {}
        if st["status"] == "not started":
            db.execute("INSERT INTO mbal_import_state (id, status, rows_done, started_at, updated_at, counters_json) VALUES (1,'running',0,?,?,'{}')",
                       (now(), now()))
        else:
            db.execute("UPDATE mbal_import_state SET status='running', error=NULL, updated_at=? WHERE id=1", (now(),))
    c = {k: counters.get(k, 0) for k in ("rows_read", "valid_rows", "inserted", "duplicates", "quarantined")}
    by_net = Counter(counters.get("by_network") or {})
    by_cat = Counter(counters.get("by_category") or {})
    q_reasons = Counter(counters.get("quarantine_reasons") or {})
    try:
        with zipfile.ZipFile(zip_path) as zf:
            member = member or _address_member(zf)
            with zf.open(member) as fh:
                reader = csv.reader(io.TextIOWrapper(fh, encoding="utf-8", errors="replace", newline=""))
                header = [h.strip().lower() for h in next(reader)]
                ix = {k: header.index(k) for k in ("chain", "address", "categories", "entity", "source")}
                row_no = 0
                for _ in range(start):
                    next(reader)
                    row_no += 1
                db = connect()
                try:
                    ids = _dict_ids(db)
                    batch, quarantine = [], []
                    for r in reader:
                        row_no += 1
                        r += [""] * (5 - len(r))
                        chain, addr, cats, ent, src = (r[ix[k]] for k in ("chain", "address", "categories", "entity", "source"))
                        c["rows_read"] += 1
                        code, norm, reason = check(chain, addr)
                        if reason:
                            quarantine.append((row_no, chain[:60], addr[:200], cats[:500], ent[:300], src[:200], reason))
                            q_reasons[reason] += 1
                        else:
                            c["valid_rows"] += 1
                            by_net[NET_NAME[code]] += 1
                            for one in _categories(cats) or ["(none)"]:
                                by_cat[one] += 1
                            batch.append((code, key_address(code, norm), _intern(db, ids, "cat", cats.strip()),
                                          _intern(db, ids, "ent", ent.strip()), _intern(db, ids, "src", src.strip())))
                        if row_no % CHECKPOINT == 0:
                            _flush(db, batch, quarantine, c)
                            batch, quarantine = [], []
                            _save(db, row_no, c, by_net, by_cat, q_reasons, "running")
                            db.commit()
                            if stop is not None and stop.is_set():
                                _save(db, row_no, c, by_net, by_cat, q_reasons, "paused")
                                db.commit()
                                return state()
                    _flush(db, batch, quarantine, c)
                    _save(db, row_no, c, by_net, by_cat, q_reasons, "imported")
                    db.execute("UPDATE mbal_import_state SET finished_at=? WHERE id=1", (now(),))
                    db.commit()
                finally:
                    db.close()
    except Exception as exc:
        with connect() as db:
            db.execute("UPDATE mbal_import_state SET status='failed', error=?, updated_at=? WHERE id=1",
                       (f"{type(exc).__name__}: {str(exc)[:300]}", now()))
        raise
    return state()


def _flush(db, batch, quarantine, c):
    if batch:
        before = db.total_changes
        db.executemany("INSERT OR IGNORE INTO mbal_labels (net, address, cat, ent, src) VALUES (?,?,?,?,?)", batch)
        added = db.total_changes - before
        c["inserted"] += added
        c["duplicates"] += len(batch) - added
    if quarantine:
        before = db.total_changes
        db.executemany("INSERT OR IGNORE INTO mbal_quarantine VALUES (?,?,?,?,?,?,?)", quarantine)
        c["quarantined"] += db.total_changes - before


def _save(db, rows_done, c, by_net, by_cat, q_reasons, status):
    counters = {**c, "by_network": dict(by_net), "by_category": dict(by_cat), "quarantine_reasons": dict(q_reasons)}
    db.execute("UPDATE mbal_import_state SET status=?, rows_done=?, updated_at=?, counters_json=? WHERE id=1",
               (status, rows_done, now(), json.dumps(counters)))


def verify() -> dict:
    """Recount everything from the tables themselves and compare with the import counters."""
    from app.intel.labels import ensure_schema as labels_schema
    with connect() as db:
        ensure_schema(db)
        labels_schema(db)
        st = state(db)
        c = st["counters"]
        stored = db.execute("SELECT COUNT(*) FROM mbal_labels").fetchone()[0]
        unique = db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT net, address FROM mbal_labels)").fetchone()[0]
        per_net = {NET_NAME[r[0]]: {"records": r[1]} for r in db.execute("SELECT net, COUNT(*) FROM mbal_labels GROUP BY net")}
        for r in db.execute("SELECT net, COUNT(*) FROM (SELECT DISTINCT net, address FROM mbal_labels) GROUP BY net"):
            per_net[NET_NAME[r[0]]]["unique_addresses"] = r[1]
        quarantined = db.execute("SELECT COUNT(*) FROM mbal_quarantine").fetchone()[0]
        overlap = 0
        for code, name in NET_NAME.items():
            if code in EVM:
                q = """SELECT COUNT(*) FROM (SELECT DISTINCT address FROM mbal_labels WHERE net=?) m WHERE EXISTS
                       (SELECT 1 FROM address_labels a WHERE a.network=? AND a.address='0x'||lower(hex(m.address)))"""
            else:
                q = """SELECT COUNT(*) FROM (SELECT DISTINCT address FROM mbal_labels WHERE net=?) m WHERE EXISTS
                       (SELECT 1 FROM address_labels a WHERE a.network=? AND a.address=m.address)"""
            n = db.execute(q, (code, name)).fetchone()[0]
            per_net.setdefault(name, {})["already_labelled_elsewhere"] = n
            overlap += n
        integrity = db.execute("PRAGMA quick_check").fetchone()[0]
        checks = {
            "all_rows_read": c.get("rows_read") == st["rows_done"] and st["rows_done"] >= EXPECTED_ROWS,
            "rows_accounted": c.get("valid_rows", 0) + c.get("quarantined", 0) == c.get("rows_read"),
            "stored_matches_inserted": stored == c.get("inserted"),
            "duplicates_add_up": c.get("inserted", 0) + c.get("duplicates", 0) == c.get("valid_rows"),
            "quarantine_matches": quarantined == c.get("quarantined"),
            "database_quick_check": integrity == "ok",
        }
        v = {"checked_at": now(), "passed": all(checks.values()), "checks": checks, "stored_records": stored,
             "unique_valid_addresses": unique, "quarantined": quarantined, "overlap_with_existing_labels": overlap,
             "per_network": per_net}
        db.execute("UPDATE mbal_import_state SET verification_json=?, status=?, updated_at=? WHERE id=1",
                   (json.dumps(v), "verified" if v["passed"] else st["status"], now()))
    return v


def start_background(zip_path) -> bool:
    global _thread
    with _lock:
        if _thread is not None and _thread.is_alive():
            return False
        _thread = threading.Thread(target=_bg, args=(zip_path,), name="mbal-import", daemon=True)
        _thread.start()
        return True


def _bg(zip_path):
    try:
        st = run(zip_path)
        if st["status"] == "imported":
            verify()
    except Exception:
        pass  # recorded in mbal_import_state


def running() -> bool:
    return _thread is not None and _thread.is_alive()


def lookup(db, network: str, address: str) -> list[dict]:
    """MBAL rows for one exact address, with the rights notice; empty when withheld for commercial use."""
    if os.getenv("AMLPRO_COMMERCIAL_USE") == "1" and os.getenv("AMLPRO_MBAL_RIGHTS_VERIFIED") != "1":
        return []
    code = next((k for k, v in NET_NAME.items() if v == network), None)
    if code is None:
        return []
    try:
        ensure_schema(db)
        key = key_address(code, address.lower()) if code in EVM else address
        rows = db.execute("""SELECT c.value AS categories, e.value AS entity, s.value AS source FROM mbal_labels m
                             JOIN mbal_dict c ON c.kind='cat' AND c.id=m.cat JOIN mbal_dict e ON e.kind='ent' AND e.id=m.ent
                             JOIN mbal_dict s ON s.kind='src' AND s.id=m.src WHERE m.net=? AND m.address=? LIMIT 20""", (code, key)).fetchall()
    except (ValueError, Exception):
        return []
    out = []
    for r in rows:
        cats = _categories(r["categories"])
        out.append({"categories": cats, "entity": r["entity"] or None, "source": r["source"] or None,
                    "sanctions_note": ("'sanctioned' here is the MBAL dataset's own category: unverified intelligence, not a match "
                                       "against an official sanctions list") if "sanctioned" in cats else None})
    return out
