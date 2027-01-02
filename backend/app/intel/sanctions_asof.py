"""Historical point-in-time sanctions assessment (roadmap S7.19.02) and the same check against an older list version (final roadmap R01-03, R01-10).

Was an address on the ingested official lists on a given date? Answered from AMLPro's own sync history, version by version: each "added" or "relisted" change opens a
time on the list and each "removed" closes it, so an address that was off the list for a while reads as off for that while. Names and programs are the ones that were
published on that day. This reflects when AMLPro saw the listing, which can be later than the official designation date (shown separately where the source gives one);
before AMLPro's first sync the answer is 'unknown', never 'not listed'.
"""
import hashlib
import json
import zlib

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import get_current_user
from app.chains.registry import ALL_NETWORKS
from app.db import connect
from app.intel import sanctions
from app.intel.sanctions import ensure_schema, key_for

router = APIRouter(prefix="/api/v1/intel/sanctions", tags=["Sanctions"])


# ------------------------------------------------------------------ the entries of every version
def archive_schema(db) -> None:
    db.execute("CREATE TABLE IF NOT EXISTS sanctions_entry_sets (sha256 TEXT PRIMARY KEY, entries BLOB NOT NULL, count INTEGER NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS sanctions_version_entries (version_id TEXT PRIMARY KEY, sha256 TEXT NOT NULL)")


def keep(db, version_id: str, entries: list[dict]) -> str:
    """Every entry with a wallet address of this version, compressed under its SHA-256. An unchanged set is stored once. The whole list file is public; AMLPro keeps its hash."""
    archive_schema(db)
    text = json.dumps(sorted(entries, key=lambda e: (e["currency_code"] or "", e["address"], e["entity_uid"] or "")), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    digest = hashlib.sha256(text).hexdigest()
    db.execute("INSERT OR IGNORE INTO sanctions_entry_sets VALUES (?,?,?)", (digest, zlib.compress(text, 9), len(entries)))
    db.execute("INSERT OR REPLACE INTO sanctions_version_entries VALUES (?,?)", (version_id, digest))
    return digest


def entries_of(db, version_id: str) -> tuple[list[dict], str] | None:
    archive_schema(db)
    row = db.execute("SELECT s.sha256, s.entries FROM sanctions_version_entries v JOIN sanctions_entry_sets s ON s.sha256=v.sha256 WHERE v.version_id=?", (version_id,)).fetchone()
    if row is None:
        return None
    text = zlib.decompress(row["entries"])
    if hashlib.sha256(text).hexdigest() != row["sha256"]:
        raise HTTPException(status_code=409, detail="The stored entries of this version do not match their SHA-256")
    return json.loads(text), row["sha256"]


@router.get("/check-version")
def check_version(network: str = Query(max_length=40), address: str = Query(min_length=10, max_length=130), version_id: str = Query(min_length=8, max_length=64), user=Depends(get_current_user)):
    """Screen one address again with the entries of a stored list version, for example the version that a saved screening names."""
    if network not in ALL_NETWORKS:
        raise HTTPException(status_code=422, detail="Unsupported network")
    with connect() as db:
        ensure_schema(db)
        version = db.execute("SELECT * FROM sanctions_versions WHERE id=? AND status='success'", (version_id,)).fetchone()
        stored = entries_of(db, version_id) if version else None
    if version is None:
        raise HTTPException(status_code=404, detail="This list version is not known")
    about = {"id": version["id"], "source": version["source"], "retrieved_at": version["retrieved_at"], "publish_date": version["publish_date"], "file_sha256": version["sha256"]}
    if stored is None:
        return {"network": network, "address": address, "version": about, "classification": None, "matches": [], "note": "The entries of this version were not kept: it is older than the archive."}
    entries, digest = stored
    wanted, found = key_for(address), []
    for e in entries:
        if key_for(e["address"]) == wanted:
            networks = e.get("networks") or sanctions.networks_for(e["address"], e["currency_code"])
            found.append({**e, "listed_networks": networks, "confirmed": network in networks})
    kind = "Confirmed sanctions address match" if any(f["confirmed"] for f in found) else "Potential match" if any(network in sanctions.EVM and set(f["listed_networks"]) & set(sanctions.EVM) for f in found) else "No match found"
    return {"network": network, "address": address, "version": about, "entries_sha256": digest, "entries": len(entries), "classification": kind, "matches": found,
            "note": "Worked out from the stored entries of this version, not from the list of today."}


# ------------------------------------------------------------------ on one day
def _times(row, changes: list) -> list[dict]:
    """The times on the list, oldest first. Without a log (rows from before it) the first and the last version are used."""
    out = [{"from": row["seen_from"], "to": None}]
    for c in changes:
        if c["change"] == "removed" and out[-1]["to"] is None:
            out[-1]["to"] = c["at"]
        elif c["change"] in ("relisted", "added") and out[-1]["to"] is not None:
            out.append({"from": c["at"], "to": None})
    if row["removed_at"] and out[-1]["to"] is None:
        out[-1]["to"] = row["removed_at"]
    return out


def _named(row, changes: list, when: str) -> tuple[str, list]:
    """Name and programs on that day: today's, with every later change taken back."""
    name, programs = row["entity_name"], json.loads(row["programs"] or "[]")
    for c in reversed(changes):
        if c["at"] > when and c["detail"]:
            old = json.loads(c["detail"])
            name, programs = old.get("previous_name", name), old.get("previous_programs", programs)
    return name, programs


@router.get("/as-of")
def as_of(address: str = Query(min_length=10, max_length=130), date: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"),
          user=Depends(get_current_user)):
    when = date + "T23:59:59"
    with connect() as db:
        ensure_schema(db)
        first_sync = db.execute("SELECT MIN(retrieved_at) FROM sanctions_versions WHERE status='success'").fetchone()[0]
        rows = db.execute("""SELECT a.source, a.address, a.currency_code, a.entity_name, a.programs, a.networks, f.retrieved_at AS seen_from,
                                    f.publish_date, r.retrieved_at AS removed_at
                             FROM sanctions_addresses a JOIN sanctions_versions f ON f.id=a.first_version
                             LEFT JOIN sanctions_versions r ON r.id=a.removed_version WHERE a.address_key=?""",
                          (key_for(address.strip()),)).fetchall()
        logs = [db.execute("""SELECT c.change, c.detail, v.retrieved_at AS at FROM sanctions_changes c JOIN sanctions_versions v ON v.id=c.version_id
                              WHERE c.address=? AND c.currency_code IS ? AND v.source=? ORDER BY v.retrieved_at, c.id""", (r["address"], r["currency_code"], r["source"])).fetchall() for r in rows]
    if not first_sync:
        raise HTTPException(status_code=409, detail="No sanctions list has been synced yet")
    matches = []
    for r, log in zip(rows, logs):
        times = _times(r, log)
        listed = any(t["from"] <= when and (t["to"] is None or when < t["to"]) for t in times)
        name, programs = _named(r, log, when)
        past = [t["to"] for t in times if t["to"] and t["to"] <= when]
        matches.append({"source": r["source"], "entity_name": name, "programs": programs, "seen_by_amlpro_from": r["seen_from"], "times_on_the_list": times,
                        "list_publication_date": r["publish_date"], "removed_seen_at": past[-1] if past and not listed else r["removed_at"], "listed_on_date": listed})
    if when < first_sync:
        status = "unknown"
    else:
        status = "listed" if any(m["listed_on_date"] for m in matches) else "not listed in ingested lists"
    return {"address": address, "date": date, "status": status, "matches": matches, "amlpro_first_sync": first_sync,
            "note": "Based on when AMLPro's list syncs saw the entry, which may be later than the official designation date. "
                    "Before the first sync the answer is unknown."}
