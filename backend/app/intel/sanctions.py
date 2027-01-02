"""Independent sanctions address ingestion (OFAC SDN) with versioning and change detection.

Only blockchain addresses that OFAC explicitly publishes (idType
"Digital Currency Address - <CODE>") are ingested. Addresses are never
inferred from names. A failed update is recorded as failed and the previous
dataset stays in force.

    python -m app.intel.sanctions update            # download from OFAC
    python -m app.intel.sanctions update --file SDN.XML
"""
from app.chains.evm_config import EVM_CONFIG
import hashlib
import json
import os
import sys
import uuid
import xml.etree.ElementTree as ET  # element types only; parsing goes through defusedxml

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring as safe_fromstring
from datetime import datetime, timedelta, timezone

import httpx

from app.chains.base import USER_AGENT
from app.chains.validation import InvalidAddress, detect, validate
from app.db import connect
from app.intel.labels import CASE_INSENSITIVE, ensure_schema as ensure_label_schema, norm

OFAC_URL = os.getenv("AMLPRO_OFAC_SDN_URL", "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.XML")
SOURCE = "OFAC SDN List"
SOURCE_PAGE = "https://sanctionslist.ofac.treas.gov/Home/SdnList"
UK_SOURCE = "UK Sanctions List"  # ingested by app.intel.uk_sanctions; kept out of OFAC status
SOURCE_PAGES = {SOURCE: SOURCE_PAGE, UK_SOURCE: "https://www.gov.uk/government/publications/the-uk-sanctions-list"}

# OFAC currency code -> networks the address can belong to (format decides among them).
CURRENCY_NETWORKS = {
    "XBT": ["bitcoin"], "BTC": ["bitcoin"], "ETH": ["ethereum"], "USDT": ["ethereum", "tron"], "USDC": ["ethereum", "tron", "solana"],
    "XMR": ["monero"], "LTC": ["litecoin"], "BCH": ["bitcoin-cash"], "TRX": ["tron"], "XRP": ["xrp-ledger"],
    "BSC": ["bnb-smart-chain"], "ARB": ["arbitrum-one"], "SOL": ["solana"], "ETC": [], "ZEC": [], "DASH": [],
    "BSV": [], "BTG": [], "XVG": [],
}
EVM = list(EVM_CONFIG)
NO_MATCH_NOTE = ("No match found in the ingested official lists. No match does not mean an address is safe: "
                 "lists cover only explicitly published addresses.")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS sanctions_versions (
        id TEXT PRIMARY KEY, source TEXT NOT NULL, url TEXT NOT NULL, retrieved_at TEXT NOT NULL,
        publish_date TEXT, sha256 TEXT, record_count INTEGER, address_count INTEGER, status TEXT NOT NULL,
        error TEXT, added INTEGER DEFAULT 0, removed INTEGER DEFAULT 0, amended INTEGER DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS sanctions_addresses (
        id TEXT PRIMARY KEY, source TEXT NOT NULL, address TEXT NOT NULL, address_key TEXT NOT NULL,
        currency_code TEXT NOT NULL, networks TEXT NOT NULL, entity_uid TEXT, entity_name TEXT, entity_type TEXT,
        programs TEXT, first_version TEXT NOT NULL, last_version TEXT NOT NULL, removed_version TEXT,
        active INTEGER NOT NULL DEFAULT 1, UNIQUE(source, address_key, currency_code))""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_sanctions_key ON sanctions_addresses(address_key, active)")
    db.execute("""CREATE TABLE IF NOT EXISTS sanctions_changes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, version_id TEXT NOT NULL, change TEXT NOT NULL,
        address TEXT NOT NULL, currency_code TEXT, entity_name TEXT, detail TEXT)""")


def key_for(address: str) -> str:
    """Case-folding key: EVM/bech32 style addresses are case-insensitive; base58 is not."""
    a = address.strip()
    return a.lower() if a.lower().startswith(("0x", "bc1", "ltc1", "bitcoincash:", "cosmos1", "addr1")) else a


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_sdn_xml(data: bytes) -> dict:
    root = safe_fromstring(data)  # refuses entity expansion (XML bombs) and external entities
    publish_date, entries, total = None, [], 0
    for el in root.iter():
        if _local(el.tag) == "Publish_Date":
            publish_date = (el.text or "").strip()
            break
    for entry in root:
        if _local(entry.tag) != "sdnEntry":
            continue
        total += 1
        fields = {_local(c.tag): c for c in entry}
        name = " ".join(x for x in [(fields.get("firstName").text if fields.get("firstName") is not None else None),
                                    (fields.get("lastName").text if fields.get("lastName") is not None else None)] if x)
        programs = [p.text for p in (fields["programList"] if "programList" in fields else []) if p.text]
        for id_el in (fields["idList"] if "idList" in fields else []):
            parts = {_local(c.tag): (c.text or "").strip() for c in id_el}
            id_type = parts.get("idType", "")
            if not id_type.startswith("Digital Currency Address"):
                continue
            code = id_type.split("-")[-1].strip().upper()
            address = parts.get("idNumber", "").strip()
            if address:
                entries.append({"address": address, "currency_code": code, "entity_uid": (fields.get("uid").text if fields.get("uid") is not None else None),
                                "entity_name": name, "entity_type": fields.get("sdnType").text if fields.get("sdnType") is not None else None,
                                "programs": programs})
    return {"publish_date": publish_date, "records": total, "addresses": entries}


def networks_for(address: str, code: str) -> list[str]:
    candidates = CURRENCY_NETWORKS.get(code, [])
    valid = [n for n in candidates if _valid(n, address)]
    if valid:
        return valid
    return [n for n in detect(address) if n not in ("bitcoin-cash",) or code == "BCH"][:3]


def _valid(network: str, address: str) -> bool:
    try:
        validate(network, address)
        return True
    except InvalidAddress:
        return False


def ingest(data: bytes, url: str = OFAC_URL) -> dict:
    version_id = str(uuid.uuid4())
    digest = hashlib.sha256(data).hexdigest()
    try:
        parsed = parse_sdn_xml(data)
    except (ET.ParseError, DefusedXmlException) as exc:
        _record_failure(version_id, url, f"Invalid XML: {exc}", digest)
        raise
    if parsed["records"] == 0:
        _record_failure(version_id, url, "File contained no SDN entries; previous dataset kept", digest)
        raise ValueError("SDN file contained no entries")
    with connect() as db:
        ensure_schema(db)
        ensure_label_schema(db)
        previous = db.execute("SELECT sha256 FROM sanctions_versions WHERE status='success' AND source<>? ORDER BY retrieved_at DESC LIMIT 1",
                              (UK_SOURCE,)).fetchone()
        current = {(key_for(e["address"]), e["currency_code"]): e for e in parsed["addresses"]}
        existing = {(r["address_key"], r["currency_code"]): r for r in
                    db.execute("SELECT * FROM sanctions_addresses WHERE source=?", (SOURCE,)).fetchall()}
        added = removed = amended = 0
        for k, e in current.items():
            nets = networks_for(e["address"], e["currency_code"])
            row = existing.get(k)
            if row is None:
                db.execute("""INSERT INTO sanctions_addresses (id,source,address,address_key,currency_code,networks,entity_uid,
                              entity_name,entity_type,programs,first_version,last_version,active) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                           (str(uuid.uuid4()), SOURCE, e["address"], k[0], e["currency_code"], json.dumps(nets), e["entity_uid"],
                            e["entity_name"], e["entity_type"], json.dumps(e["programs"]), version_id, version_id))
                added += 1
                db.execute("INSERT INTO sanctions_changes (version_id,change,address,currency_code,entity_name) VALUES (?,?,?,?,?)",
                           (version_id, "added", e["address"], e["currency_code"], e["entity_name"]))
            else:
                changed = row["entity_name"] != e["entity_name"] or json.loads(row["programs"] or "[]") != e["programs"] or not row["active"]
                db.execute("""UPDATE sanctions_addresses SET entity_name=?, entity_uid=?, entity_type=?, programs=?, networks=?,
                              last_version=?, removed_version=NULL, active=1 WHERE id=?""",
                           (e["entity_name"], e["entity_uid"], e["entity_type"], json.dumps(e["programs"]), json.dumps(nets), version_id, row["id"]))
                if changed:
                    amended += 1
                    db.execute("INSERT INTO sanctions_changes (version_id,change,address,currency_code,entity_name,detail) VALUES (?,?,?,?,?,?)",
                               (version_id, "relisted" if not row["active"] else "amended", e["address"], e["currency_code"], e["entity_name"],
                                json.dumps({"previous_name": row["entity_name"], "previous_programs": json.loads(row["programs"] or "[]")})))
        for k, row in existing.items():
            if k not in current and row["active"]:
                db.execute("UPDATE sanctions_addresses SET active=0, removed_version=? WHERE id=?", (version_id, row["id"]))
                removed += 1
                db.execute("INSERT INTO sanctions_changes (version_id,change,address,currency_code,entity_name) VALUES (?,?,?,?,?)",
                           (version_id, "removed", row["address"], row["currency_code"], row["entity_name"]))
        from app.intel.sanctions_asof import keep
        keep(db, version_id, parsed["addresses"])
        # Mirror active entries as OFFICIALLY CONFIRMED labels (rebuilt each version).
        db.execute("UPDATE address_labels SET active=0 WHERE origin='ofac'")
        for k, e in current.items():
            for net in networks_for(e["address"], e["currency_code"]):
                db.execute("""INSERT INTO address_labels (id,network,address,label,category,classification,source,source_url,
                              publication_date,retrieved_at,evidence_reference,confidence,last_reviewed,created_by,tenant_id,origin,active)
                              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,'ofac',1)""",
                           (str(uuid.uuid4()), net, norm(net, e["address"]), f"OFAC SDN: {e['entity_name']}"[:200], "sanctioned",
                            "OFFICIALLY CONFIRMED", SOURCE, SOURCE_PAGE, parsed["publish_date"], now(),
                            f"SDN uid {e['entity_uid']}; programs {', '.join(e['programs'])}; idType Digital Currency Address - {e['currency_code']}",
                            "high", now(), "system:ofac"))
        db.execute("""INSERT INTO sanctions_versions (id,source,url,retrieved_at,publish_date,sha256,record_count,address_count,status,added,removed,amended)
                      VALUES (?,?,?,?,?,?,?,?,'success',?,?,?)""",
                   (version_id, SOURCE, url, now(), parsed["publish_date"], digest, parsed["records"], len(current), added, removed, amended))
        from app import audit
        audit.record(db, "sanctions.updated", actor={"email": "system:sanctions"}, target_type="dataset", target_id=version_id,
                     details={"publish_date": parsed["publish_date"], "addresses": len(current), "added": added,
                              "removed": removed, "amended": amended, "sha256": digest,
                              "unchanged_file": bool(previous and previous["sha256"] == digest)})
    result = {"version_id": version_id, "publish_date": parsed["publish_date"], "records": parsed["records"],
              "addresses": len(current), "added": added, "removed": removed, "amended": amended, "sha256": digest}
    try:
        from app.intel.workspace import rescreen_watchlists
        result["watchlist_rescreen"] = rescreen_watchlists()
    except Exception as exc:  # watchlist module optional during ingestion
        result["watchlist_rescreen"] = {"error": str(exc)[:200]}
    if added:
        try:
            from app.intel.monitoring import rescreen_after_sanctions_update
            result["kyt_rescreen"] = rescreen_after_sanctions_update(version_id)
        except Exception as exc:  # the dataset update itself has already succeeded
            result["kyt_rescreen"] = {"error": type(exc).__name__}
    return result


def _record_failure(version_id: str, url: str, error: str, digest: str | None = None) -> None:
    with connect() as db:
        ensure_schema(db)
        db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,sha256,status,error) VALUES (?,?,?,?,?,'failed',?)",
                   (version_id, SOURCE, url, now(), digest, error[:500]))
        from app import audit
        audit.record(db, "sanctions.update_failed", actor={"email": "system:sanctions"}, outcome="failure",
                     target_type="dataset", target_id=version_id, details={"error": error[:300]})


def download(url: str = OFAC_URL) -> bytes:
    try:
        with httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            response = client.get(url)
            response.raise_for_status()
            return response.content
    except httpx.HTTPError as exc:
        _record_failure(str(uuid.uuid4()), url, f"Download failed: {type(exc).__name__}: {exc}")
        raise


def update_from_source(url: str = OFAC_URL) -> dict:
    return ingest(download(url), url)


def snapshot_state(db) -> dict:
    ensure_schema(db)
    row = db.execute("SELECT * FROM sanctions_versions WHERE status='success' AND source<>? ORDER BY retrieved_at DESC LIMIT 1",
                     (UK_SOURCE,)).fetchone()
    return {
        "last_successful_update": dict(row) if row else None,
        "stale": row is None or datetime.now(timezone.utc) - datetime.fromisoformat(row["retrieved_at"]) > timedelta(days=7),
    }


WARN_HOURS = 48  # results say so when the last successful list sync is older than this


def list_info(db, now: datetime | None = None) -> dict:
    """Which sanctions list version a screening result rests on: source, when AMLPro last synced it successfully,
    OFAC's own publication date, and a plain warning when the sync is old or the latest attempt failed."""
    ensure_schema(db)
    ok = db.execute("SELECT * FROM sanctions_versions WHERE status='success' AND source<>? ORDER BY retrieved_at DESC LIMIT 1",
                    (UK_SOURCE,)).fetchone()
    failed = db.execute("SELECT retrieved_at FROM sanctions_versions WHERE status='failed' AND source<>? ORDER BY retrieved_at DESC LIMIT 1",
                        (UK_SOURCE,)).fetchone()
    info = {"source": SOURCE, "source_url": SOURCE_PAGE, "version_id": None, "last_successful_sync": None,
            "publication_date": None, "addresses": None, "age_hours": None, "last_failed_sync": None, "warning": None}
    if ok is None:
        info["warning"] = "No OFAC SDN snapshot is available. OFAC screening could not run."
        if failed is not None:
            info["last_failed_sync"] = failed["retrieved_at"]
            info["warning"] += " The latest sync attempt failed."
        return info
    age = (now or datetime.now(timezone.utc)) - datetime.fromisoformat(ok["retrieved_at"])
    info.update(version_id=ok["id"], last_successful_sync=ok["retrieved_at"], publication_date=ok["publish_date"],
                addresses=ok["address_count"], age_hours=round(age.total_seconds() / 3600, 1))
    if failed is not None and failed["retrieved_at"] > ok["retrieved_at"]:
        info["last_failed_sync"] = failed["retrieved_at"]
    if age > timedelta(hours=WARN_HOURS):
        info["warning"] = (f"The sanctions list was last synced {int(age.total_seconds() // 3600)} hours ago "
                           f"(more than {WARN_HOURS} h). Results reflect that version.")
    if info["last_failed_sync"]:
        failure = "The latest sync attempt failed; results use the previous successful version."
        info["warning"] = f"{info['warning']} {failure}" if info["warning"] else failure
    return info


def delays(db) -> dict:
    """R05-04: from the publication of a list to the moment AMLPro had it. The source names a day, not a time, so the day counts from 00:00 UTC. The first version is left out:
    it was published before AMLPro read any list."""
    ensure_schema(db)
    seen: dict[str, float] = {}
    for i, r in enumerate(db.execute("SELECT publish_date, MIN(retrieved_at) AS at FROM sanctions_versions WHERE status='success' AND source=? GROUP BY publish_date ORDER BY at", (SOURCE,)).fetchall()):
        for form in ("%m/%d/%Y", "%Y-%m-%d"):
            try:
                day = datetime.strptime(r["publish_date"] or "", form).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            hours = (datetime.fromisoformat(r["at"]) - day).total_seconds() / 3600
            if i and hours >= 0:
                seen[r["publish_date"]] = round(hours, 1)
            break
    ordered = sorted(seen.values())
    middle = len(ordered) // 2
    return {"versions": len(ordered), "median_hours": (ordered[middle] if len(ordered) % 2 else round((ordered[middle - 1] + ordered[middle]) / 2, 1)) if ordered else None,
            "longest_hours": ordered[-1] if ordered else None, "note": "From 00:00 UTC of the day that OFAC names on the list to AMLPro's first successful import of it."}


def failures_in_a_row(db) -> int:
    ensure_schema(db)
    last = db.execute("SELECT MAX(retrieved_at) FROM sanctions_versions WHERE status='success' AND source=?", (SOURCE,)).fetchone()[0] or ""
    return db.execute("SELECT COUNT(*) FROM sanctions_versions WHERE status='failed' AND source=? AND retrieved_at>?", (SOURCE, last)).fetchone()[0]


def status() -> dict:
    with connect() as db:
        snapshot = snapshot_state(db)
        versions = [dict(r) for r in db.execute("SELECT * FROM sanctions_versions ORDER BY retrieved_at DESC LIMIT 20")]
        active = db.execute("SELECT COUNT(*) FROM sanctions_addresses WHERE active=1").fetchone()[0]
    with connect() as db:
        current, late = list_info(db), delays(db)
    return {"source": SOURCE, "import_delay": late, "source_url": OFAC_URL, "active_addresses": active, **snapshot, "versions": versions, "list": current,
            "other_lists": "The UK Sanctions List is read separately. It has no field for wallets, so the whole text of each entry is searched and "
                           "an address is taken when its own checksum proves it. The UN list named no wallet address when it was checked on "
                           "25 December 2026. The EU list is not read yet. Names are never converted to addresses."}


def screen_address(db, network: str, address: str, *, snapshot: dict | None = None) -> dict:
    """Exact screening of one address. Returns classification and matches."""
    ensure_schema(db)
    k = key_for(address)
    rows = db.execute("SELECT * FROM sanctions_addresses WHERE address_key=?", (k,)).fetchall()
    confirmed, potential, historical = [], [], []
    for r in rows:
        nets = json.loads(r["networks"] or "[]")
        item = {"source": r["source"], "last_version": r["last_version"], "address": r["address"], "currency_code": r["currency_code"], "entity_name": r["entity_name"],
                "entity_uid": r["entity_uid"], "programs": json.loads(r["programs"] or "[]"), "listed_networks": nets,
                "source_url": SOURCE_PAGES.get(r["source"], SOURCE_PAGE)}
        if not r["active"]:
            historical.append({**item, "removed_version": r["removed_version"]})
        elif network in nets:
            confirmed.append(item)
        elif network in EVM and any(n in EVM for n in nets):
            potential.append({**item, "reason": "Same EVM address is listed for another EVM chain; the same key controls it on every EVM chain, "
                                                "but the listing names a different chain."})
    if confirmed:
        cls = "Confirmed sanctions address match"
    elif potential:
        cls = "Potential match"
    elif historical:
        cls = "Historical exposure"
    else:
        cls = "No match found"
    note = NO_MATCH_NOTE if cls == "No match found" else None
    if snapshot is not None and snapshot["stale"]:
        note = ("The OFAC SDN snapshot is over seven days old. Verify OFAC matches against the latest list."
                if snapshot["last_successful_update"] else "No OFAC SDN snapshot is available. OFAC screening could not run.")
        if cls == "No match found":
            cls = "Insufficient data"
    return {"network": network, "address": address, "classification": cls, "confirmed": confirmed,
            "potential": potential, "historical": historical, "note": note}


def match_sources(screen: dict) -> list[str]:
    """Distinct list versions supporting matches, without duplicating entity data."""
    return sorted({f"{kind}: {m['source']} (last listed in {m.get('last_version') or 'unknown version'})"
                   for kind in ("confirmed", "potential", "historical")
                   for m in screen.get(kind) or [] if m.get("source")})


def dataset_available(db) -> bool:
    ensure_schema(db)
    return db.execute("SELECT 1 FROM sanctions_versions WHERE status='success' LIMIT 1").fetchone() is not None


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "update":
        if "--file" in argv:
            path = argv[argv.index("--file") + 1]
            with open(path, "rb") as handle:
                result = ingest(handle.read(), f"file:{os.path.basename(path)}")
        else:
            result = update_from_source()
        print(json.dumps(result, indent=2))
        return 0
    print(json.dumps(status(), indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))


# ------------------------------------------------------------------ scheduled refresh
def refresh_hours() -> float:
    """Hours between automatic OFAC refreshes (AMLPRO_SANCTIONS_REFRESH_HOURS, default 24; 0 turns it off)."""
    try:
        return max(0.0, float(os.getenv("AMLPRO_SANCTIONS_REFRESH_HOURS", "24")))
    except ValueError:
        return 24.0


def refresh_due(now: datetime | None = None) -> bool:
    """True when no dataset was ever ingested or the last successful one is older than the refresh interval."""
    hours = refresh_hours()
    if hours <= 0:
        return False
    with connect() as db:
        last = snapshot_state(db)["last_successful_update"]
    if not last:
        return True
    age = (now or datetime.now(timezone.utc)) - datetime.fromisoformat(last["retrieved_at"])
    return age >= timedelta(hours=hours)


async def background_loop(first_delay: float = 60, tick_minutes: float = 30) -> None:
    """Keeps the OFAC dataset current without anyone pressing Update: loads it on first start, then refreshes it on
    the interval. A failed download keeps the previous dataset (ingest is all-or-nothing) and is retried next tick."""
    import asyncio
    import logging
    from app import audit
    log = logging.getLogger("amlpro.sanctions")
    if refresh_hours() <= 0:
        return
    await asyncio.sleep(first_delay)
    while True:
        try:
            if refresh_due():
                result = await asyncio.to_thread(update_from_source)
                log.info("OFAC refresh: %s addresses (+%s / -%s)", result.get("addresses"), result.get("added"), result.get("removed"))
                audit.record_standalone("sanctions.auto_update", actor={"email": "system:sanctions"},
                                        details={k: result.get(k) for k in ("addresses", "added", "removed", "amended")})
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # keep the previous dataset; try again on the next tick
            log.warning("OFAC refresh failed: %s: %s", type(exc).__name__, str(exc)[:200])
        try:  # R05-04: one e-mail when two refreshes in a row failed, and one when the list is current again
            from app import operator_notice
            await asyncio.to_thread(operator_notice.sanctions_list)
        except Exception as exc:
            log.warning("sanctions notice failed: %s", type(exc).__name__)
        try:  # S7.9: UK Sanctions List on the same interval, independent of OFAC
            from app.intel import uk_sanctions
            if uk_sanctions.refresh_due():
                await asyncio.to_thread(uk_sanctions.update_from_source)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("UK sanctions refresh failed: %s", type(exc).__name__)
        try:  # S7.18.03: wallets that Tether and Circle froze, from the contracts' own events
            from app.intel import issuer_freezes
            if issuer_freezes.refresh_due():
                await issuer_freezes.refresh()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Freeze list refresh failed: %s", type(exc).__name__)
        await asyncio.sleep(tick_minutes * 60)
