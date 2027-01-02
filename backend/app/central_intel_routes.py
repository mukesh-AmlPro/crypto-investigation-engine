"""Routes for the Central Intelligence Database (Super Admin workspace) and the shared address lookup used by every tool."""
import time

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app import address_index, central_intel as ci, count_cache
from app.auth import get_current_user, require_roles
from app.chains.base import ChainError
from app.chains.registry import ORDER
from app.chains.validation import InvalidAddress, validate
from app.db import connect
from app.intel import licence_policy, open_lists
from app.roles import SUPER_ADMIN

admin = APIRouter(prefix="/api/v1/admin/central-intel", tags=["Central intelligence"])
shared = APIRouter(prefix="/api/v1/intel/central", tags=["Central intelligence"])
SA = Depends(require_roles(SUPER_ADMIN))
_cache = count_cache.memory


def _tables(db):
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


# ---- shared lookup: every AMLPro tool calls this for one exact address ------------------------------------------------
@shared.get("/{network}/{address}")
def central_lookup(network: str = Path(..., max_length=40), address: str = Path(..., min_length=2, max_length=130),
                   user=Depends(get_current_user)):
    if network not in ORDER:
        raise HTTPException(status_code=422, detail="Unsupported network")
    try:
        address = validate(network, address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with connect() as db:
        return ci.lookup(db, network, address, user.get("tenant_id", "default"))


@shared.get("/{network}/{address}/code")
async def contract_type(network: str = Path(..., max_length=40), address: str = Path(..., min_length=2, max_length=130), user=Depends(get_current_user)):
    """The contract type of one address from the index, compared with the code that is there now."""
    from app.chains.registry import get_adapter
    if network not in ORDER:
        raise HTTPException(status_code=422, detail="Unsupported network")
    try:
        address = validate(network, address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    found = address_index.find(network, address)
    if found is None:
        covered = network in address_index.load()
        return {"found": None, "covered": covered, "note": address_index.SWEPT if covered else "No index of contract types is loaded for this network, so nothing can be said about the type here."}
    try:
        code = await get_adapter(network).rpc("eth_getCode", [address, "latest"], cache=False)
    except (ChainError, AttributeError):
        code = None
    return {"found": found, "covered": True, "live": address_index.same_program(found, code if isinstance(code, str) else None), "note": found["limits"]}


@shared.post("/summaries/{network}")
def central_summaries(addresses: list[str], network: str = Path(..., max_length=40), user=Depends(get_current_user)):
    if network not in ORDER:
        raise HTTPException(status_code=422, detail="Unsupported network")
    if len(addresses) > 200:
        raise HTTPException(status_code=422, detail="At most 200 addresses per request")
    with connect() as db:
        return {"items": ci.summary_for(db, network, [str(a)[:130] for a in addresses], user.get("tenant_id", "default"))}


# ---- Super Admin workspace --------------------------------------------------------------------------------------------
@admin.get("/overview")
def overview(user=SA):
    with connect() as db:
        snap = ci.latest(db)
    quick = count_cache.cached("central:live", 120, _live_counts)
    if snap is None and not ci.recount_running():
        ci.recount_background()
    index = address_index.status()
    return {"snapshot": snap, "recount_running": ci.recount_running(), "live": quick,
            "index": {"addresses": index["addresses"], "counted": ci.index_counted(snap), "files": index["files"], "enabled": index["enabled"]},
            "note": "Consolidated counts come from the latest recount (time shown); record counts are refreshed in the background when the page is opened."}


def _live_counts():
    with connect() as db:
        t = _tables(db)
        return {
            "label_records": db.execute(f"SELECT COUNT(*) FROM ({ci.SHARED_LABELS})").fetchone()[0] if "address_labels" in t else 0,
            "mbal_records": db.execute("SELECT COUNT(*) FROM mbal_labels").fetchone()[0] if "mbal_labels" in t else 0,
            "research_observations": db.execute("SELECT COUNT(*) FROM bitcoinheist_observed").fetchone()[0] if "bitcoinheist_observed" in t else 0,
            "quarantined": db.execute("SELECT COUNT(*) FROM mbal_quarantine").fetchone()[0] if "mbal_quarantine" in t else 0,
            "official_sanctions_addresses": db.execute("SELECT COUNT(DISTINCT address_key) FROM sanctions_addresses WHERE active=1").fetchone()[0]
            if "sanctions_addresses" in t else 0,
        }


@admin.post("/recount")
def recount(user=SA):
    return {"started": ci.recount_background(), "running": ci.recount_running()}


@admin.get("/search")
def master_search(network: str = Query(..., max_length=40), address: str = Query(..., min_length=2, max_length=130), user=SA):
    if network not in ORDER:
        raise HTTPException(status_code=422, detail="Unsupported network")
    try:
        address = validate(network, address)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with connect() as db:
        main = ci.lookup(db, network, address, user.get("tenant_id", "default"))
        others = {}
        if network in ci.EVM_NETS:
            for n in sorted(ci.EVM_NETS - {network}):
                if n in ORDER:
                    r = ci.lookup(db, n, address)
                    s = r["summary"]
                    if s["official_sanctions_match"] or s["attributed_labels"] or s["unverified_labels"]:
                        others[n] = s
    return main | {"same_address_on_other_evm_networks": others}


@admin.get("/entities")
def entities(q: str = Query(..., min_length=2, max_length=80), user=SA):
    like = f"%{q.strip()}%"
    with connect() as db:
        t = _tables(db)
        labelled = [dict(r) for r in db.execute(
            f"""SELECT CASE WHEN entity<>'' THEN entity ELSE label END AS entity, source, network, category, COUNT(*) AS labels,
                      COUNT(DISTINCT address) AS addresses FROM ({ci.SHARED_LABELS})
                      WHERE (entity LIKE ? OR label LIKE ?) GROUP BY 1, source, network, category ORDER BY labels DESC LIMIT 60""",
            (like, like))] if "address_labels" in t else []
        mbal = []
        if "mbal_dict" in t:
            ids = db.execute("SELECT id, value FROM mbal_dict WHERE kind='ent' AND value LIKE ? LIMIT 40", (like,)).fetchall()
            for r in ids:
                nets = {}
                for x in db.execute("SELECT net, COUNT(*) FROM mbal_labels WHERE ent=? GROUP BY net", (r["id"],)):
                    nets[__import__("app.intel.mbal_import", fromlist=["x"]).NET_NAME.get(x[0])] = x[1]
                mbal.append({"entity": r["value"], "dataset": "MBAL (unverified)", "by_network": nets, "addresses": sum(nets.values())})
            mbal.sort(key=lambda x: -x["addresses"])
    return {"query": q, "attributed": labelled, "unverified_mbal": mbal,
            "note": "Entity names as each source published them. Matching names across sources is not proof they are the same entity."}


@admin.get("/categories")
def categories(user=SA):
    from app.intel.mbal_import import _categories
    from app.intel.risk import HIGH_RISK_CATEGORIES, SERVICE_CATEGORIES

    def build():
        with connect() as db:
            t = _tables(db)
            labelled, totals = {}, {}
            if "address_labels" in t:
                # Classifications overlap. The category total is a separate distinct count.
                for category, classification, total in db.execute(f"""
                    WITH labels AS (SELECT category, classification, network || ':' || address AS pair
                                    FROM ({ci.SHARED_LABELS}))
                    SELECT category, classification, COUNT(DISTINCT pair) FROM labels GROUP BY category, classification
                    UNION ALL
                    SELECT category, NULL, COUNT(DISTINCT pair) FROM labels GROUP BY category"""):
                    if classification is None:
                        totals[category] = total
                    else:
                        labelled.setdefault(category, {})[classification] = total
            mb = {}
            if "mbal_labels" in t:
                for r in db.execute("SELECT d.value, COUNT(*) FROM mbal_labels m JOIN mbal_dict d ON d.kind='cat' AND d.id=m.cat GROUP BY m.cat"):
                    for c in _categories(r[0]) or ["(none)"]:
                        mb[c] = mb.get(c, 0) + r[1]
        rows = []
        for c in sorted(set(labelled) | set(mb)):
            rows.append({"category": c, "risk_weight": HIGH_RISK_CATEGORIES.get(c), "service": c in SERVICE_CATEGORIES,
                         "attributed_by_classification": labelled.get(c, {}), "attributed_addresses": totals.get(c, 0),
                         "unverified_mbal_records": mb.get(c, 0)})
        rows.sort(key=lambda r: -(r["attributed_addresses"] + r["unverified_mbal_records"]))
        return {"categories": rows, "computed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "note": "risk_weight is set only for categories that raise the AMLPro risk score; MBAL categories never do."}
    return count_cache.cached("central:categories", 600, build)


@admin.get("/sanctions")
def official_sanctions(user=SA):
    from app.intel import sanctions
    with connect() as db:
        sanctions.ensure_schema(db)
        lists = [dict(r) for r in db.execute("""SELECT source, COUNT(*) AS active_rows, COUNT(DISTINCT address_key) AS unique_addresses,
                                                COUNT(DISTINCT entity_uid) AS entities FROM sanctions_addresses WHERE active=1 GROUP BY source""")]
        removed = {r[0]: r[1] for r in db.execute("SELECT source, COUNT(*) FROM sanctions_addresses WHERE active=0 GROUP BY source")}
        versions = [dict(r) for r in db.execute("""SELECT source, retrieved_at, publish_date, status, address_count, added, removed, amended
                                                   FROM sanctions_versions ORDER BY retrieved_at DESC LIMIT 12""")]
    for x in lists:
        x["historical_rows"] = removed.get(x["source"], 0)
        x["licence"] = ci.policy_for(x["source"])["licence"]
    return {"lists": lists, "recent_updates": versions, "status": sanctions.status(),
            "note": "Only these official lists produce sanctions matches. MBAL's 'sanctioned' category is never one."}


@admin.get("/coverage")
def coverage(user=SA):
    with connect() as db:
        snap = ci.latest(db)
    audit = None
    if snap and "referenced_verified_addresses" in snap:
        audit = {k: snap[k] for k in ("shared_label_records", "verified_label_addresses",
                                      "referenced_verified_addresses", "multi_layer_addresses")}
        audit["labelled_addresses"] = snap["unique_addresses_by_layer"].get("labels", 0)
    return {"snapshot_at": (snap or {}).get("computed_at"), "layers_by_network": (snap or {}).get("layers_by_network", {}),
            "by_network": (snap or {}).get("by_network", {}), "supported_networks": len(ORDER), "label_audit": audit}


@admin.get("/tiers")
def tiers(user=SA):
    """What is known about the addresses, tier by tier, from the last recount, and which targets the volume can hold."""
    from app import storage_plan
    with connect() as db:
        snap = ci.latest(db)
    found = (snap or {}).get("tiers")
    stored = ((snap or {}).get("consolidated_unique_addresses") or 0) - ((found or {}).get("code_index") or {}).get("addresses", 0)   # the index takes no room in the database
    return {"snapshot_at": (snap or {}).get("computed_at"), "tiers": found, "recount_needed": snap is not None and found is None,
            "index": address_index.status(),
            "storage": count_cache.cached("central:storage_plan", 3600, lambda: storage_plan.plan(max(0, stored)))}


@admin.get("/sources")
def sources(user=SA):
    def build():
        with connect() as db:
            t = _tables(db)
            counts = {}
            if "address_labels" in t:
                # Combine aliases before counting. Summing distinct counts by source double-counts overlaps.
                known = tuple(ci.POLICY)
                marks = ",".join("?" for _ in known)
                query = f"""SELECT CASE WHEN source GLOB 'BitcoinHeist*' THEN 'BitcoinHeist (UCI, Akcora et al.)'
                                     WHEN source IN ({marks}) THEN source ELSE 'Analyst and curated labels' END AS dataset,
                                   COUNT(*), COUNT(DISTINCT network || ':' || address)
                            FROM ({ci.SHARED_LABELS}) GROUP BY dataset"""
                counts = {row[0]: (row[1], row[2]) for row in db.execute(query, known)}
            mbal = db.execute("SELECT COUNT(*) FROM mbal_labels").fetchone()[0] if "mbal_labels" in t else 0
            obs = db.execute("SELECT COUNT(*) FROM bitcoinheist_observed").fetchone()[0] if "bitcoinheist_observed" in t else 0
        items = []
        for name, pol in ci.POLICY.items():
            if name == "MBAL":
                rec = (mbal, None)
            elif name == "BitcoinHeist observations":
                rec = (obs, obs)
            elif name == "AWS Public Blockchain Data":
                rec = (address_index.status()["addresses"],) * 2
            elif name == "SolRPDS study":
                rec = (open_lists.solana_meta()["tokens"],) * 2
            else:
                rec = counts.get(name, (0, 0))
            items.append({"dataset": name, **pol, "class": licence_policy.classify(f"{pol['licence']} {pol['commercial_use']}"),
                          "records": rec[0], "unique_addresses": rec[1]})
        with connect() as db:
            bundled, fresh = licence_policy.bundled(db), licence_policy.freshness(db)
        return {"datasets": items, "bundled": bundled, "freshness": fresh, "licence_policy": licence_policy.policy()["classes"],
                "register": open_lists.register(), "note": "Search: investigators only ever see one exact address. Export false: kept out of downloads, "
                                            "reports and STIX sharing."}
    return count_cache.cached("central:sources", 300, build)


@admin.get("/imports")
def imports(user=SA):
    from app.intel import mbal_import
    with connect() as db:
        t = _tables(db)
        packs = [dict(r) for r in db.execute("SELECT source, version, rows, added, removed, published_at FROM attribution_pack_versions "
                                              "ORDER BY published_at DESC LIMIT 20")] if "attribution_pack_versions" in t else []
        audit = [dict(r) for r in db.execute("""SELECT action, created_at, actor_email, details_json FROM audit_log
                                                WHERE action LIKE 'dataset.%' ORDER BY created_at DESC LIMIT 30""")] if "audit_log" in t else []
    st = mbal_import.state()
    return {"mbal": {k: st.get(k) for k in ("status", "rows_done", "started_at", "finished_at", "error", "verification", "finalized")},
            "attribution_pack_versions": packs, "dataset_audit": audit}


@admin.get("/quarantine")
def quarantine(reason: str | None = Query(default=None, max_length=200), offset: int = Query(default=0, ge=0, le=10_000_000),
               limit: int = Query(default=50, ge=1, le=200), user=SA):
    with connect() as db:
        if "mbal_quarantine" not in _tables(db):
            return {"reasons": {}, "rows": [], "total": 0}
        reasons = {r[0]: r[1] for r in db.execute("SELECT reason, COUNT(*) FROM mbal_quarantine GROUP BY reason ORDER BY 2 DESC")}
        q, args = "SELECT * FROM mbal_quarantine", []
        if reason:
            q, args = q + " WHERE reason=?", [reason]
        rows = [dict(r) for r in db.execute(q + " ORDER BY row_no LIMIT ? OFFSET ?", (*args, limit, offset))]
    return {"reasons": reasons, "total": sum(reasons.values()), "rows": rows, "offset": offset,
            "note": "Rows that failed address validation, kept exactly as published with the reason. Never used in lookups."}


@admin.get("/quality")
def quality(user=SA):
    def build():
        with connect() as db:
            t = _tables(db)
            checks = []

            def add(name, value, ok, detail):
                checks.append({"check": name, "value": value, "status": "ok" if ok else "review", "detail": detail})
            if "address_labels" in t:
                no_src = db.execute("SELECT COUNT(*) FROM address_labels WHERE active=1 AND tenant_id IS NULL AND (source IS NULL OR trim(source)='')").fetchone()[0]
                add("Labels without a source", no_src, no_src == 0, "Every label must name its source.")
                pending = db.execute("SELECT COUNT(*) FROM address_labels WHERE tenant_id IS NULL AND active=1 AND review_status='pending'").fetchone()[0]
                add("Labels waiting for review", pending, pending < 100, "Submitted or imported labels not yet reviewed.")
                conflict = db.execute(f"""SELECT COUNT(*) FROM (SELECT network, address FROM ({ci.SHARED_LABELS})
                                         GROUP BY network, address HAVING SUM(category IN ('exchange','custodian'))>0
                                         AND SUM(category IN ('scam','ransomware','hack','darknet','mixer','sanctioned'))>0)""").fetchone()[0]
                add("Addresses labelled both as a service and as illicit", conflict, conflict == 0,
                    "Often a deposit address reused by a criminal; review which label is right.")
            from app.intel import sanctions
            st = sanctions.status()
            add("Official sanctions data is current", "stale" if st.get("stale") else "current", not st.get("stale"),
                "OFAC is refreshed on schedule; stale data is flagged on every screening result.")
            if "mbal_quarantine" in t and "mbal_labels" in t:
                q = db.execute("SELECT COUNT(*) FROM mbal_quarantine").fetchone()[0]
                m = db.execute("SELECT COUNT(*) FROM mbal_labels").fetchone()[0]
                add("MBAL rows quarantined", q, True, f"{round(100 * q / max(1, q + m), 1)}% of MBAL rows failed validation and are kept aside.")
            from app.intel import mbal_import
            mv = (mbal_import.state().get("verification") or {})
            add("MBAL import verification", "passed" if mv.get("passed") else "not passed", bool(mv.get("passed")),
                "Recount of every stored row against the import counters.")
            integ = db.execute("PRAGMA quick_check").fetchone()[0]
            add("Database integrity (quick check)", integ, integ == "ok", "SQLite structural check of the live database.")
        return {"checks": checks, "computed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    return count_cache.cached("central:quality", 600, build)


@admin.get("/backup")
def backup_status(user=SA):
    from app import backup_ops
    items = backup_ops.backups()
    return {"latest_backup": items[0].name if items else None, "backups": len(items),
            "backups_bytes": sum(backup_ops.size_bytes(p) for p in items), "limit_bytes": backup_ops.max_total_bytes(),
            "last_drill": backup_ops.last_drill(), "last_error": backup_ops.last_error(),
            "encryption_key_fingerprint": __import__("app.backup_crypto", fromlist=["x"]).key_fingerprint(),
            "note": "Backups are encrypted with AMLPRO_BACKUP_ENCRYPTION_KEY; a missing key stops every backup."}
