"""Wallets that Tether and Circle froze, from the events of their own contracts on TRON and Ethereum (roadmap S7.18.03, S2.13).

The contracts write these events themselves, so every row can be checked by its transaction. TRON: a copy of all events since June 2020 is part
of the app; once a day the newer ones are read from TronGrid (no key needed, one or two questions). Ethereum: the event logs are read from the
explorer interfaces that AMLPro already uses, the first time whole and then only the new blocks. Without an explorer that answers, the Ethereum
part stays empty and the status says so.

What a freeze means: the issuer decided to block the address, often after a request of an authority. It is no court finding and no sanctions
listing. It is shown as a label with its date and transaction. Since risk-0.6 (owner decision 2026-12-25) a frozen wallet is at least High, and having dealt
with one raises a score a little. An address that is not in the list is not
shown to be clean: other networks and other coins are not in it. Whether an address is blocked at this moment is asked from the contract
itself (stablecoin_freeze.py).
"""
from __future__ import annotations

import gzip
import hashlib
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.chains.abi import keccak256

NETWORK, TOKEN, ISSUER = "tron", "USDT", "Tether"
CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
EVENTS = ("AddedBlackList", "RemovedBlackList", "DestroyedBlackFunds")
CATEGORY, ORIGIN = "issuer-freeze", "issuer_freeze"
COLUMNS = ("address", "frozen_at", "frozen_tx", "released_at", "released_tx", "destroyed_at", "destroyed_tx", "destroyed_units")
BUNDLE = Path(__file__).parent / "open_lists" / "tron_usdt_freezes.tsv.gz"
def _topic(signature: str) -> str:
    return "0x" + keccak256(signature.encode()).hex()


_TETHER = {"AddedBlackList": _topic("AddedBlackList(address)"), "RemovedBlackList": _topic("RemovedBlackList(address)"), "DestroyedBlackFunds": _topic("DestroyedBlackFunds(address,uint256)")}
_CIRCLE = {"AddedBlackList": _topic("Blacklisted(address)"), "RemovedBlackList": _topic("UnBlacklisted(address)")}
SOURCES = [
    {"network": NETWORK, "token": TOKEN, "issuer": ISSUER, "contract": CONTRACT, "topics": None},
    {"network": "ethereum", "token": "USDT", "issuer": "Tether", "contract": "0xdac17f958d2ee523a2206206994597c13d831ec7", "topics": _TETHER},
    {"network": "ethereum", "token": "USDC", "issuer": "Circle", "contract": "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48", "topics": _CIRCLE},
    {"network": "ethereum", "token": "EURC", "issuer": "Circle", "contract": "0x1abaea1f7c830bd89acc67ec4af516284b1bc33c", "topics": _CIRCLE},
]
NETWORKS = frozenset(x["network"] for x in SOURCES)
_ISSUERS = {(x["network"], x["token"]): x["issuer"] for x in SOURCES}
TX_PAGES = {"tron": "https://tronscan.org/#/transaction/", "ethereum": "https://etherscan.io/tx/"}
LOGS_PER_PAGE = 1000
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


def _hex(value) -> int | None:
    try:
        return int(value, 16) if isinstance(value, str) and value.startswith("0x") else int(value)
    except (TypeError, ValueError):
        return None


def decode_log(log: dict) -> list | None:
    """[address, time in ms, transaction, units] of one event log. Circle writes the address as a topic, Tether as data."""
    topics, data = log.get("topics") or [], str(log.get("data") or "0x")[2:]
    word = topics[1][2:] if len(topics) > 1 and topics[1] else data[:64]
    at = _hex(log.get("timeStamp") or log.get("blockTimestamp"))
    if len(word) != 64 or word[:24] != "0" * 24 or not at or not log.get("transactionHash"):
        return None
    return ["0x" + word[24:].lower(), at * 1000, log["transactionHash"], str(int(data[64:128], 16)) if len(data) >= 128 else None]


async def read_logs(adapter, contract: str, topic: str, first_block: int) -> list[list]:
    """Every log of one event from ``first_block`` on, through the first explorer that answers. Half a list is no list, so a gap raises."""
    from app.intel.approvals import explorer_apis
    problems = []
    for name, url, extra in explorer_apis(adapter):
        seen, start = {}, first_block
        try:
            for _ in range(MAX_PAGES):
                d = await adapter.request("GET", url, params={"module": "logs", "action": "getLogs", "address": contract, "topic0": topic, "fromBlock": start, "toBlock": "latest",
                                                              "page": 1, "offset": LOGS_PER_PAGE, **extra}, source=name, cache=False)
                rows = d.get("result") if isinstance(d, dict) else None
                if not isinstance(rows, list) or (not rows and str(d.get("status")) == "0" and not str(d.get("message") or "").lower().startswith("no ")):
                    raise ValueError(f"unexpected answer: {str((d or {}).get('message') or '')[:80]}")
                before = len(seen)
                for row in rows:
                    seen[(row.get("transactionHash"), _hex(row.get("logIndex")) if row.get("logIndex") not in (None, "0x") else 0)] = row
                if len(rows) < LOGS_PER_PAGE:
                    decoded = [decode_log(x) for x in seen.values()]
                    if None in decoded:
                        raise ValueError("an event has an unexpected form")
                    return decoded
                blocks = [_hex(x.get("blockNumber")) for x in rows]
                if None in blocks or len(seen) == before:
                    raise ValueError("the list does not go on")
                start = max(blocks)  # the last block once more: its other events may be on the next page
            raise ValueError("the list is longer than expected")
        except Exception as exc:
            problems.append(f"{name}: {type(exc).__name__}: {str(exc)[:120]}")
    raise ValueError("; ".join(problems) or "no explorer is set up for this network")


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


def apply(db, events: dict[str, list], network: str = NETWORK, token: str = TOKEN) -> dict:
    """Adds newer events to the stored rows. Reading the same events twice changes nothing."""
    ensure_schema(db)
    added = changed = 0
    for address, at, tx, _u in sorted(events.get("AddedBlackList") or [], key=lambda e: e[1]):
        row = db.execute("SELECT frozen_at, released_at FROM issuer_freezes WHERE network=? AND token=? AND address=?", (network, token, address)).fetchone()
        if row is None:
            db.execute("INSERT INTO issuer_freezes (network,token,address,frozen_at,frozen_tx) VALUES (?,?,?,?,?)", (network, token, address, at, tx))
            added += 1
        elif row["released_at"] and at > row["released_at"]:  # frozen once more: it is not released any longer
            db.execute("UPDATE issuer_freezes SET released_at=NULL, released_tx=NULL WHERE network=? AND token=? AND address=?", (network, token, address))
            changed += 1
    for name, column in (("RemovedBlackList", "released"), ("DestroyedBlackFunds", "destroyed")):
        for address, at, tx, units in sorted(events.get(name) or [], key=lambda e: e[1]):
            row = db.execute(f"SELECT frozen_at, {column}_at, destroyed_units FROM issuer_freezes WHERE network=? AND token=? AND address=?", (network, token, address)).fetchone()
            if row is None or at < row["frozen_at"] or (row[f"{column}_at"] or 0) >= at:
                continue
            db.execute(f"UPDATE issuer_freezes SET {column}_at=?, {column}_tx=? WHERE network=? AND token=? AND address=?", (at, tx, network, token, address))
            if column == "destroyed":
                db.execute("UPDATE issuer_freezes SET destroyed_units=? WHERE network=? AND token=? AND address=?",
                           (str(int(row["destroyed_units"] or 0) + int(units or 0)), network, token, address))
            changed += 1
    return {"added": added, "changed": changed}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def day(ms: int | None) -> str | None:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d") if ms else None


def moment(ms: int | None) -> str | None:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat() if ms else None


def issuer(network: str, token: str) -> str:
    return _ISSUERS.get((network, token), "the issuer")


def newest(db, network: str = NETWORK, token: str = TOKEN) -> int:
    ensure_schema(db)
    return db.execute("SELECT MAX(MAX(frozen_at, COALESCE(released_at,0), COALESCE(destroyed_at,0))) FROM issuer_freezes WHERE network=? AND token=?",
                      (network, token)).fetchone()[0] or 0


def _last_good(db, network: str, token: str):
    return db.execute("SELECT read_at, newest_event FROM issuer_freeze_reads WHERE network=? AND token=? AND error IS NULL ORDER BY read_at DESC LIMIT 1", (network, token)).fetchone()


def due(db) -> list[dict]:
    """The sources that have no good reading of the last day."""
    ensure_schema(db)
    out = []
    for source in SOURCES:
        row = _last_good(db, source["network"], source["token"])
        if row is None or _now() - datetime.fromisoformat(row["read_at"]) >= timedelta(hours=REFRESH_HOURS):
            out.append(source)
    return out


def refresh_due() -> bool:
    from app.db import connect
    from app.intel.sanctions import refresh_hours
    if refresh_hours() <= 0:  # the same switch as the sanctions lists: no reading in tests or offline
        return False
    with connect() as db:
        return bool(due(db))


async def _read(source: dict, last) -> tuple[dict, int | None]:
    """(events, position for the next reading). The position is a time on TRON and a block on Ethereum."""
    from app.chains.registry import get_adapter
    adapter = get_adapter(source["network"])
    if source["topics"] is None:
        return {name: await read_events(adapter, name, last or 0) for name in EVENTS}, None
    top = int(await adapter.rpc("eth_blockNumber", [], cache=False), 16)
    return {name: await read_logs(adapter, source["contract"], topic, last or 0) for name, topic in source["topics"].items()}, top - 100  # a block can still be replaced


async def refresh() -> dict:
    from app.db import connect
    with connect() as db:
        waiting = [(x, newest(db) if x["topics"] is None else (_last_good(db, x["network"], x["token"]) or {"newest_event": 0})["newest_event"]) for x in due(db)]
    total = {"added": 0, "changed": 0, "errors": []}
    for source, last in waiting:
        network, token, error, events, at = source["network"], source["token"], None, {}, None
        try:
            events, at = await _read(source, last)
        except Exception as exc:  # what is stored stays as it is; the next round tries again
            error = f"{type(exc).__name__}: {str(exc)[:200]}"
            total["errors"].append(f"{network} {token}: {error}")
        with connect() as db:
            done = {"added": 0, "changed": 0} if error else apply(db, events, network, token)
            db.execute("INSERT INTO issuer_freeze_reads (network,token,read_at,newest_event,added,changed,error) VALUES (?,?,?,?,?,?,?)",
                       (network, token, _now().isoformat(), at if at is not None else newest(db, network, token), done["added"], done["changed"], error))
            db.execute("DELETE FROM issuer_freeze_reads WHERE rowid NOT IN (SELECT rowid FROM issuer_freeze_reads ORDER BY read_at DESC LIMIT 800)")
        total["added"] += done["added"]; total["changed"] += done["changed"]
    return total


def lookup(db, network: str, addresses: list[str]) -> dict[str, list[dict]]:
    """address -> its freezes, one row per coin. EVM addresses are kept in small letters."""
    if network not in NETWORKS or not addresses:
        return {}
    ensure_schema(db)
    out: dict[str, list[dict]] = defaultdict(list)
    unique = list(dict.fromkeys(a.lower() if network != NETWORK else a for a in addresses))
    for i in range(0, len(unique), 400):
        part = unique[i:i + 400]
        for r in db.execute(f"SELECT * FROM issuer_freezes WHERE network=? AND address IN ({','.join('?' * len(part))}) ORDER BY frozen_at", (network, *part)):
            out[r["address"]].append(dict(r))
    return dict(out)


def as_label(row: dict) -> dict:
    """The row in the form of an address label, so that every page that shows labels shows it. Made up for the answer, not stored twice."""
    frozen, released = day(row["frozen_at"]), day(row["released_at"])
    burnt = f", {int(row['destroyed_units'] or 0) / 1e6:,.0f} {row['token']} destroyed on {day(row['destroyed_at'])}" if row["destroyed_at"] else ""
    issuer = _ISSUERS.get((row["network"], row["token"]), "the issuer")
    text = f"Frozen by {issuer} ({row['token']}) on {frozen}" + (f", released on {released}" if released else "") + burnt
    return {"id": f"{ORIGIN}:{row['network']}:{row['token']}:{row['address']}", "network": row["network"], "address": row["address"], "label": text, "category": CATEGORY if not released else "other",
            "classification": "INDEPENDENTLY VERIFIED", "source": f"Events of the {row['token']} contract",
            "source_url": TX_PAGES[row["network"]] + row["frozen_tx"], "publication_date": frozen, "retrieved_at": frozen,
            "evidence_reference": f"Transaction {row['frozen_tx']}" + (f"; released in {row['released_tx']}" if released else ""), "confidence": "high",
            "last_reviewed": frozen, "created_by": "system:issuer_freezes", "tenant_id": None, "origin": ORIGIN, "active": 1, "review_status": "approved",
            "entity": "", "first_identified": frozen, "effective_date": frozen, "relationship": "direct",
            "analyst_notes": "The issuer decided to block this address. That is no court finding and no sanctions listing.",
            "reviewed_by": None, "source_last_verified": None, "expires_at": None}


def status(db) -> dict:
    ensure_schema(db)
    out = []
    for x in SOURCES:
        key = (x["network"], x["token"])
        n = db.execute("SELECT COUNT(*) total, COUNT(released_at) released, COUNT(destroyed_at) destroyed, MIN(frozen_at) first FROM issuer_freezes WHERE network=? AND token=?", key).fetchone()
        last = db.execute("SELECT error FROM issuer_freeze_reads WHERE network=? AND token=? ORDER BY read_at DESC LIMIT 1", key).fetchone()
        good = _last_good(db, *key)
        out.append({"network": x["network"], "token": x["token"], "issuer": x["issuer"], "contract": x["contract"], "frozen": n["total"], "released": n["released"],
                    "destroyed": n["destroyed"], "since": day(n["first"]), "newest_event": day(newest(db, *key)), "last_read": good["read_at"] if good else None,
                    "last_error": last["error"] if last else None})
    return {"sources": out, "note": "A freeze is a decision of the issuer, no court finding. Other coins and networks are not in this list."}
