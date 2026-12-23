"""Database Intelligence: live figures read from the production database (Super Admin, owner request 2026-12-19 10:10).

Every number here is computed by SQL against the live database (or the volume) when the page asks, never typed in.
Counts run in the background (app.count_cache), at most every CACHE_SECONDS or when the admin asks; the page shows when the figures
were computed.
Licence lines are the rights notes recorded with each importer, not counts.
"""
import shutil
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query

from app import count_cache
from app.auth import require_roles
from app.db import connect, database_path
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin/database-intelligence", tags=["Data transparency"])
CACHE_SECONDS = 6 * 3600      # the count reads the whole database file, so it runs rarely

LICENCES = {
    "Ransomwhere": "CC BY 4.0 (Jack Cable, doi:10.5281/zenodo.13999026)",
    "GraphSense TagPacks": "MIT licence (Iknaio Cryptoasset Analytics GmbH)",
    "BitcoinHeist (UCI, Akcora et al.)": "Montreal labels CC BY 4.0; Padua and Princeton labels: licence not confirmed, permission requested",
    "OFAC SDN List": "Public domain (U.S. Government work)",
    "UK Sanctions List": "Open Government Licence v3.0",
}


def _tables(db) -> set:
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _label_datasets(db) -> list[dict]:
    out = []
    rows = db.execute("""SELECT source, origin, COUNT(*) AS labels, COUNT(DISTINCT network || ':' || address) AS unique_addresses,
                                SUM(CASE WHEN review_status='approved' THEN 1 ELSE 0 END) AS approved
                         FROM address_labels WHERE active=1 GROUP BY source, origin ORDER BY labels DESC LIMIT 200""").fetchall()
    for r in rows:
        nets = {x[0]: x[1] for x in db.execute("SELECT network, COUNT(*) FROM address_labels WHERE active=1 AND source=? AND origin=? "
                                              "GROUP BY network ORDER BY 2 DESC", (r["source"], r["origin"]))}
        cats = {x[0]: x[1] for x in db.execute("SELECT category, COUNT(*) FROM address_labels WHERE active=1 AND source=? AND origin=? "
                                              "GROUP BY category ORDER BY 2 DESC LIMIT 40", (r["source"], r["origin"]))}
        out.append({"dataset": r["source"], "origin": r["origin"], "labels": r["labels"], "unique_addresses": r["unique_addresses"],
                    "duplicate_labels": r["labels"] - r["unique_addresses"], "approved": r["approved"],
                    "by_network": nets, "by_category": cats,
                    "licence": LICENCES.get(r["source"], "Recorded per label (source URL and evidence)")})
    return out


def _mbal(db, tables) -> dict | None:
    if "mbal_labels" not in tables:
        return None
    from app.intel import mbal_import as mi
    st = mi.state(db)
    stored = db.execute("SELECT COUNT(*) FROM mbal_labels").fetchone()[0]
    per_net = {}
    for r in db.execute("SELECT net, COUNT(*) FROM mbal_labels GROUP BY net"):
        per_net[mi.NET_NAME.get(r[0], str(r[0]))] = {"records": r[1]}
    for r in db.execute("SELECT net, COUNT(*) FROM (SELECT DISTINCT net, address FROM mbal_labels) GROUP BY net"):
        per_net.setdefault(mi.NET_NAME.get(r[0], str(r[0])), {})["unique_addresses"] = r[1]
    cats: dict[str, int] = {}
    for r in db.execute("""SELECT d.value, COUNT(*) FROM mbal_labels m JOIN mbal_dict d ON d.kind='cat' AND d.id=m.cat GROUP BY m.cat"""):
        for c in mi._categories(r[0]) or ["(none)"]:
            cats[c] = cats.get(c, 0) + r[1]
    quarantine = {r[0]: r[1] for r in db.execute("SELECT reason, COUNT(*) FROM mbal_quarantine GROUP BY reason")} \
        if "mbal_quarantine" in tables else {}
    c = st.get("counters") or {}
    return {"dataset": mi.SOURCE_INFO["name"], "licence": mi.SOURCE_INFO["licence"], "stored_records": stored,
            "unique_addresses": sum(v.get("unique_addresses", 0) for v in per_net.values()),
            "duplicate_records_skipped": c.get("duplicates"), "quarantined_records": sum(quarantine.values()),
            "quarantine_reasons": quarantine, "by_network": per_net,
            "by_category": dict(sorted(cats.items(), key=lambda kv: -kv[1])),
            "import": {"status": st["status"], "rows_done": st.get("rows_done"), "expected_rows": mi.EXPECTED_ROWS,
                       "progress_pct": round(100 * (st.get("rows_done") or 0) / mi.EXPECTED_ROWS, 2), "started_at": st.get("started_at"),
                       "updated_at": st.get("updated_at"), "finished_at": st.get("finished_at"), "error": st.get("error"),
                       "verification_passed": (st.get("verification") or {}).get("passed"), "finalized": st.get("finalized")}}


def _storage(db, tables) -> dict:
    from app import backup_ops
    from app.intel.mbal import staged_path
    path = database_path()
    du = shutil.disk_usage(path.parent)
    page = db.execute("PRAGMA page_size").fetchone()[0]
    pages = db.execute("PRAGMA page_count").fetchone()[0]
    free_pages = db.execute("PRAGMA freelist_count").fetchone()[0]
    per_table = None
    try:
        per_table = {r[0]: r[1] for r in db.execute("SELECT name, SUM(pgsize) FROM dbstat GROUP BY name ORDER BY 2 DESC LIMIT 25")}
    except Exception:
        per_table = None  # dbstat not compiled into this SQLite
    backup_bytes = sum(backup_ops.size_bytes(p) for p in backup_ops.backups())
    zip_path = staged_path()
    return {"database_bytes": path.stat().st_size, "database_pages": pages, "page_size": page, "free_pages": free_pages,
            "volume_total_bytes": du.total, "volume_used_bytes": du.used, "volume_free_bytes": du.free,
            "volume_used_pct": round(100 * du.used / du.total, 1), "backups_bytes": backup_bytes, "backup_limit_bytes": backup_ops.max_total_bytes(),
            "staged_import_bytes": zip_path.stat().st_size if zip_path.exists() else 0, "bytes_by_table": per_table}


def compute() -> dict:
    t0 = time.time()
    with connect() as db:
        tables = _tables(db)
        out = {"computed_at": datetime.now(timezone.utc).isoformat()}
        out["label_datasets"] = _label_datasets(db) if "address_labels" in tables else []
        total = db.execute("SELECT COUNT(*), COUNT(DISTINCT network || ':' || address) FROM address_labels WHERE active=1").fetchone() \
            if "address_labels" in tables else (0, 0)
        out["address_labels_total"] = {"labels": total[0], "unique_addresses": total[1]}
        out["sanctions"] = [{"list": r[0], "active_addresses": r[1], "unique_addresses": r[2], "licence": LICENCES.get(r[0], "see source")}
                            for r in db.execute("""SELECT source, COUNT(*), COUNT(DISTINCT address_key) FROM sanctions_addresses
                                                   WHERE active=1 GROUP BY source""")] if "sanctions_addresses" in tables else []
        out["research_observations"] = {"bitcoinheist_observed_addresses": db.execute("SELECT COUNT(*) FROM bitcoinheist_observed").fetchone()[0]} \
            if "bitcoinheist_observed" in tables else {}
        out["mbal"] = _mbal(db, tables)
        out["storage"] = _storage(db, tables)
    out["compute_seconds"] = round(time.time() - t0, 2)
    out["note"] = "All counts are read from the production database at computed_at. Licence lines are recorded rights notes."
    return out


@router.get("")
def database_intelligence(refresh: bool = Query(default=False), user=Depends(require_roles(SUPER_ADMIN))):
    """Never waits for the count: on the production database it outlasts a web request. ``counting`` says that one is running."""
    data = count_cache.cached("database", CACHE_SECONDS, compute, wait=False)
    if refresh:
        count_cache.start("database", compute)
    counting = "database" in count_cache.refreshing
    if data is None:
        return {"counting": counting, "note": "The first count of the database is running. It can take a few minutes."}
    return data | {"cached": True, "counting": counting}
