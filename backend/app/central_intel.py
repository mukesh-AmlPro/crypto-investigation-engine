"""AMLPro Central Intelligence Database (owner request 2026-12-19 11:15).

One lookup layer over the data AMLPro already stores. Nothing is copied into a new database: every function reads the
existing tables (address_labels, sanctions_addresses, mbal_labels, bitcoinheist_observed, workspace tables).

Evidence is kept in separate layers and never mixed:
- official_sanctions: exact matches against official government lists (OFAC SDN, UK Sanctions List);
- attributed_labels: labels with a recorded source and classification (GraphSense, BitcoinHeist, curated packs, analysts);
- unverified_intelligence: research labels whose rights or provenance are unverified (MBAL), never a sanctions match;
- research_observations: an address seen in a study, with no label (BitcoinHeist observations, SolRPDS Solana tokens);
- workspace: the caller's own private tiers and entity groups.

Network-aware deduplication: EVM addresses compare case-insensitively (stored lowercase or as 20 raw bytes), other
networks use their own exact form. Each dataset carries a policy: who may search it, whether results may leave
AMLPro in exports, and its commercial-use status. Investigators only ever see one exact address; the Super Admin
workspace adds overview, browsing and data-management views.
"""
import json
import os
import threading
import time
from datetime import datetime, timezone

from app.chains.evm_config import EVM_CONFIG
from app.db import connect
from app.intel.labels import CURRENT_LABEL

EVM_NETS = {"ethereum", "bnb-smart-chain", "polygon", "avalanche-c", "arbitrum-one", "optimism", "base"}
STRONG = {"OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED"}

# Dataset policy: one row per dataset AMLPro holds. 'export' False keeps results out of downloads, reports and sharing.
POLICY = {
    "OFAC SDN List": {"layer": "official_sanctions", "investigator_search": "exact address", "export": True,
                      "commercial_use": "allowed", "licence": "Public domain (U.S. Government work)"},
    "UK Sanctions List": {"layer": "official_sanctions", "investigator_search": "exact address", "export": True,
                          "commercial_use": "allowed", "licence": "Open Government Licence v3.0"},
    "Ransomwhere": {"layer": "attributed_labels", "investigator_search": "exact address", "export": True,
                    "commercial_use": "allowed (CC BY 4.0, credit required)", "licence": "CC BY 4.0"},
    "GraphSense TagPacks": {"layer": "attributed_labels", "investigator_search": "exact address", "export": True,
                            "commercial_use": "allowed", "licence": "MIT licence (Iknaio Cryptoasset Analytics GmbH)"},
    "BitcoinHeist (UCI, Akcora et al.)": {"layer": "attributed_labels", "investigator_search": "exact address", "export": False,
                                          "commercial_use": "pending permission (Padua, Princeton)",
                                          "licence": "Montreal labels CC BY 4.0; Padua and Princeton labels: permission requested"},
    "MBAL": {"layer": "unverified_intelligence", "investigator_search": "exact address", "export": False,
             "commercial_use": "pending (no licence published)", "licence": "Not stated by the publisher; rights unverified"},
    "BitcoinHeist observations": {"layer": "research_observations", "investigator_search": "exact address", "export": False,
                                  "commercial_use": "allowed (CC BY 4.0)", "licence": "CC BY 4.0"},
    "SolRPDS study": {"layer": "research_observations", "investigator_search": "exact address", "export": False,
                      "commercial_use": "allowed (CC BY 4.0, credit required)", "licence": "CC BY 4.0"},
    "Analyst and curated labels": {"layer": "attributed_labels", "investigator_search": "exact address", "export": True,
                                   "commercial_use": "allowed", "licence": "Recorded per label"},
}


def policy_for(source: str) -> dict:
    if source in POLICY:
        return POLICY[source]
    if source.startswith("BitcoinHeist"):
        return POLICY["BitcoinHeist (UCI, Akcora et al.)"]
    return POLICY["Analyst and curated labels"]


def confidence(classification: str | None, conf: str | None) -> str:
    if classification in STRONG:
        return "high"
    if classification in ("PUBLICLY REPORTED",) and conf in ("high", "medium"):
        return "medium"
    if classification in ("PUBLICLY REPORTED", "COMMUNITY LABEL"):
        return "medium" if conf == "high" else "low"
    return "low"


def norm(network: str, address: str) -> str:
    a = address.strip()
    return a.lower() if network in EVM_NETS or a.lower().startswith(("0x", "bc1", "tb1")) else a


def lookup(db, network: str, address: str, tenant: str | None = None, *, for_export: bool = False) -> dict:
    """Every layer of evidence for one exact address. for_export drops datasets whose policy forbids export."""
    from app.intel import sanctions
    from app.intel.labels import labels_for
    a = norm(network, address)
    out = {"network": network, "address": a, "official_sanctions": [], "attributed_labels": [], "unverified_intelligence": [],
           "research_observations": [], "workspace": {}}
    sc = sanctions.screen_address(db, network, a)
    if sc.get("classification") in ("Confirmed sanctions address match", "Potential match"):
        out["official_sanctions"] = [{"list": m.get("source"), "entity": m.get("entity_name"), "programs": m.get("programs"),
                                      "source_url": m.get("source_url"), "classification": kind}
                                     for kind, ms in (("Confirmed sanctions address match", sc.get("confirmed") or []),
                                                      ("Potential match", sc.get("potential") or [])) for m in ms][:10]
    for l in labels_for(db, network, [a], tenant or "default").get(a, []):
        pol = policy_for(str(l.get("source") or ""))
        if l.get("classification") == "USER-ADDED NOTE" or (for_export and not pol["export"]):
            continue
        out["attributed_labels"].append({"label": l.get("label"), "category": l.get("category"), "entity": l.get("entity") or None,
                                         "source": l.get("source"), "source_url": l.get("source_url"),
                                         "classification": l.get("classification"),
                                         "confidence": confidence(l.get("classification"), l.get("confidence")),
                                         "licence": pol["licence"], "exportable": pol["export"]})
    if not for_export:
        from app.intel.mbal_import import lookup as mbal_lookup
        for m in mbal_lookup(db, network, a):
            out["unverified_intelligence"].append({**m, "dataset": "MBAL", "confidence": "unverified", "licence": POLICY["MBAL"]["licence"],
                                                   "exportable": False})
        if network == "solana":
            from app.intel.open_lists import solana_token
            token = solana_token(a)
            if token:
                out["research_observations"].append({**token, "exportable": False})
        if network == "bitcoin":
            try:
                from app.intel.bitcoinheist import observed_for
                o = observed_for(db, a)
                if o:
                    out["research_observations"].append({**o, "dataset": "BitcoinHeist observations", "exportable": False})
            except Exception:
                pass
    if tenant:
        from app.intel.entity_groups import groups_for
        from app.intel.risk_tiers import tiers_for
        out["workspace"] = {"risk_tier": (tiers_for(db, tenant, network, [a]).get(a) or {}).get("tier"),
                            "entity_groups": [g["name"] for g in groups_for(db, tenant, network, a)]}
    out["summary"] = {"official_sanctions_match": bool(out["official_sanctions"]),
                      "attributed_labels": len(out["attributed_labels"]),
                      "unverified_labels": len(out["unverified_intelligence"]),
                      "research_observations": len(out["research_observations"]),
                      "highest_confidence": next((c for c in ("high", "medium", "low") if any(x["confidence"] == c for x in out["attributed_labels"])), None)}
    out["note"] = ("Layers are kept apart: only official_sanctions are sanctions matches. Labels are leads, not proof; "
                   "no result does not mean safe.")
    return out


def summary_for(db, network: str, addresses: list[str], tenant: str | None = None) -> dict:
    """Compact per-address intelligence for list views in every tool (trace nodes, screening rows, case wallets...)."""
    out = {}
    for a in addresses[:200]:
        try:
            r = lookup(db, network, a, tenant)
            out[a] = r["summary"] | {"top_labels": [x["label"] for x in r["attributed_labels"][:3]],
                                     "unverified_categories": sorted({c for u in r["unverified_intelligence"] for c in u["categories"]})[:5]}
        except Exception:
            out[a] = None
    return out


# ---- consolidated counts (Super Admin overview) --------------------------------------------------------------------
_state = {"running": False}
_lock = threading.Lock()


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS central_intel_snapshots (id INTEGER PRIMARY KEY AUTOINCREMENT, computed_at TEXT NOT NULL,
                  seconds REAL NOT NULL, data_json TEXT NOT NULL)""")


# Use the same active, approved, unexpired shared rows for the recount and all its breakdowns.
# Fold EVM and Bitcoin Bech32 in SQLite, including older imports. Preserve case in Base58.
_EVM_SQL = ", ".join(f"'{network}'" for network in sorted(EVM_CONFIG))
SHARED_LABELS = f"""SELECT network,
    CASE WHEN network IN ({_EVM_SQL}) OR (network = 'bitcoin' AND address LIKE 'bc1%')
         THEN lower(trim(address)) ELSE trim(address) END AS address,
    label, category, classification, entity, source, evidence_reference, source_url
    FROM address_labels WHERE {CURRENT_LABEL} AND tenant_id IS NULL AND review_status='approved'
    AND classification<>'USER-ADDED NOTE' AND trim(network)<>'' AND trim(address)<>''"""


def _union_sql(tables: set) -> str:
    parts = []
    if "address_labels" in tables:
        parts.append(f"""SELECT network AS n, address AS a, 'labels' AS layer,
            CASE WHEN classification IN ('OFFICIALLY CONFIRMED','INDEPENDENTLY VERIFIED')
                 THEN CASE WHEN trim(source)<>'' AND (trim(evidence_reference)<>'' OR trim(source_url)<>'')
                           THEN 2 ELSE 1 END
                 ELSE 0 END AS verified
            FROM ({SHARED_LABELS})""")
    if "mbal_labels" in tables:
        parts.append("SELECT CASE net WHEN 1 THEN 'ethereum' WHEN 2 THEN 'bitcoin' WHEN 3 THEN 'bnb-smart-chain' WHEN 4 THEN 'polygon' "
                     "WHEN 5 THEN 'avalanche-c' END, CASE WHEN typeof(address)='blob' THEN '0x'||lower(hex(address)) ELSE address END, "
                     "'unverified', 0 FROM mbal_labels")
    if "bitcoinheist_observed" in tables:
        parts.append("SELECT 'bitcoin', CASE WHEN address LIKE 'bc1%' THEN lower(address) ELSE address END, "
                     "'research', 0 FROM bitcoinheist_observed")
    return " UNION ALL ".join(parts)


def compute() -> dict:
    t0 = time.time()
    with connect() as db:
        ensure_schema(db)
    with connect() as db:
        db.execute("PRAGMA temp_store=FILE")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        union = _union_sql(tables)
        per_net = {}
        layers_per_net = {}
        verified = referenced = label_rows = overlap = 0
        if union:
            # One grouping of the union replaces two disk sorts. A pair may occur in many layers
            # or carry several classifications, but has only one strongest reference status.
            query = f"""WITH records(n, a, layer, verified) AS ({union}),
                pairs AS (
                    SELECT n, a, SUM(layer='labels') AS labels, MAX(layer='unverified') AS unverified,
                           MAX(layer='research') AS research, MAX(verified) AS strongest
                    FROM records WHERE n IS NOT NULL AND a IS NOT NULL AND a<>''
                    GROUP BY n, a
                )
                SELECT n, COUNT(*), SUM(labels>0), SUM(unverified), SUM(research), SUM(labels),
                       SUM(strongest>0), SUM(strongest=2), SUM((labels>0)+unverified+research>1)
                FROM pairs GROUP BY n ORDER BY 2 DESC, n"""
            for network, total, labelled, unverified, research, rows, strong, cited, shared in db.execute(query):
                per_net[network] = total
                layers = {"labels": labelled, "unverified": unverified, "research": research}
                layers_per_net[network] = {k: v for k, v in layers.items() if v}
                label_rows += rows
                verified += strong
                referenced += cited
                overlap += shared
        layer_totals = {}
        for net in layers_per_net.values():
            for k, v in net.items():
                layer_totals[k] = layer_totals.get(k, 0) + v
        sanc = {r[0]: r[1] for r in db.execute("SELECT source, COUNT(DISTINCT address_key) FROM sanctions_addresses WHERE active=1 GROUP BY source")} \
            if "sanctions_addresses" in tables else {}
        data = {"consolidated_unique_addresses": sum(per_net.values()), "by_network": per_net, "layers_by_network": layers_per_net,
                "unique_addresses_by_layer": layer_totals, "official_sanctions_unique_addresses": sanc,
                "shared_label_records": label_rows, "multi_layer_addresses": overlap,
                "verified_label_addresses": verified, "referenced_verified_addresses": referenced,
                "note": "Each network and address counts once across current approved shared labels, MBAL and research. "
                        "Addresses can appear in multiple layers. Only confirmed or independently verified shared labels "
                        "count toward the verified subset. A recorded reference does not establish reuse rights."}
        secs = round(time.time() - t0, 1)
        ensure_schema(db)
        db.execute("INSERT INTO central_intel_snapshots (computed_at, seconds, data_json) VALUES (?,?,?)",
                   (datetime.now(timezone.utc).isoformat(), secs, json.dumps(data)))
    return data


def latest(db) -> dict | None:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='central_intel_snapshots'").fetchone():
        return None
    r = db.execute("SELECT * FROM central_intel_snapshots ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    data = json.loads(r["data_json"])
    if "referenced_verified_addresses" not in data:
        # Preserve the historical snapshot on disk. The old verified total included private labels.
        data["verified_label_addresses"] = None
        data["note"] = "This snapshot predates shared label checks. Run a recount before using these totals."
    return {"computed_at": r["computed_at"], "seconds": r["seconds"], **data}


def recount_background() -> bool:
    with _lock:
        if _state["running"]:
            return False
        _state["running"] = True

    def work():
        try:
            compute()
        finally:
            _state["running"] = False
    threading.Thread(target=work, name="central-intel-count", daemon=True).start()
    return True


def recount_running() -> bool:
    return _state["running"]
