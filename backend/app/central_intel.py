"""AMLPro Central Intelligence Database (owner request 2026-12-19 11:15).

One lookup layer over the data AMLPro already stores. Nothing is copied into a new database: every function reads the
existing tables (address_labels, sanctions_addresses, mbal_labels, bitcoinheist_observed, workspace tables).

Evidence is kept in separate layers and never mixed:
- official_sanctions: exact matches against official government lists (OFAC SDN, UK Sanctions List);
- attributed_labels: labels with a recorded source and classification (GraphSense, BitcoinHeist, curated packs, analysts);
- unverified_intelligence: research labels whose rights or provenance are unverified (MBAL), never a sanctions match;
- technical_classification: the contract type, read from the code of the address (address_index), never an owner;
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

from app import address_index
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
    "AWS Public Blockchain Data": {"layer": "technical_classification", "investigator_search": "exact address", "export": True,
                                   "commercial_use": "allowed", "licence": "MIT No Attribution"},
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
           "technical_classification": [], "research_observations": [], "workspace": {}}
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
    if typed := address_index.find(network, a):
        out["technical_classification"] = [{**typed, "licence": typed["source"]["licence"], "exportable": True}]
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
                      "contract_type": out["technical_classification"][0]["title"] if out["technical_classification"] else None,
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


TARGET, STRETCH = 250_000_000, 1_000_000_000  # owner's targets: classified addresses, and observed ones for research
ILLICIT = ("sanctioned", "mixer", "scam", "ransomware", "darknet", "hack", "law-enforcement-seizure")
ORDINARY = ("exchange", "bridge", "defi", "custodian", "merchant")
TIERS = (  # every observed address is either classified or unknown; the others are parts of "classified" and are never added to it
    ("observed", "Observed", None, "Every network and address once, whatever is known about it. Nothing is said about its owner."),
    ("unknown", "Unknown", "observed", "Observed, and no record names a category. Unknown does not mean safe, suspicious or criminal."),
    ("classified", "Classified", "observed", "At least one record names a category."),
    ("classified_usable", "Classified by an approved label", "classified", "The category comes from an approved shared label with a recorded source."),
    ("classified_by_code", "Contract type read from its code", "classified", "The address is a contract, and its type was read from the code in open blockchain data. It is a technical fact, not an owner. Some of these addresses also hold a label."),
    ("classified_research_only", "Classified in research data only", "classified", "Only the MBAL research set names a category. Its rights and sources are not verified, so it is a lead."),
    ("entity_attributed", "Linked to a named entity", "classified_usable", "An approved label names the exchange, protocol, person or group."),
    ("evidence_verified", "Entity verified with a reference", "entity_attributed", "The label is officially confirmed or independently verified and holds a source with a reference."),
)


def _union_sql(tables: set, mbal_named: str = "0", mbal_entity: str = "0") -> str:
    """One row per record: layer, strength of its reference, and whether it names a category (named), an entity, or is only inferred (guess).
    bad and good: an illicit or an ordinary business category. mbal_named and mbal_entity are conditions on the coded MBAL columns."""
    parts = []
    if "address_labels" in tables:
        marks = lambda names: ",".join(f"'{x}'" for x in names)  # noqa: E731
        parts.append(f"""SELECT network AS n, address AS a, 'labels' AS layer,
            CASE WHEN classification IN ('OFFICIALLY CONFIRMED','INDEPENDENTLY VERIFIED')
                 THEN CASE WHEN trim(source)<>'' AND (trim(evidence_reference)<>'' OR trim(source_url)<>'')
                           THEN 2 ELSE 1 END
                 ELSE 0 END AS verified,
            category NOT IN ('other','') AS named, trim(entity)<>'' AS entity, classification='HEURISTIC' AS guess,
            category IN ({marks(ILLICIT)}) AS bad, category IN ({marks(ORDINARY)}) AS good
            FROM ({SHARED_LABELS})""")
    if "mbal_labels" in tables:
        parts.append("SELECT CASE net WHEN 1 THEN 'ethereum' WHEN 2 THEN 'bitcoin' WHEN 3 THEN 'bnb-smart-chain' WHEN 4 THEN 'polygon' "
                     "WHEN 5 THEN 'avalanche-c' END, CASE WHEN typeof(address)='blob' THEN '0x'||lower(hex(address)) ELSE address END, "
                     f"'unverified', 0, {mbal_named}, {mbal_entity}, 0, 0, 0 FROM mbal_labels")
    if "bitcoinheist_observed" in tables:
        parts.append("SELECT 'bitcoin', CASE WHEN address LIKE 'bc1%' THEN lower(address) ELSE address END, "
                     "'research', 0, 0, 0, 0, 0, 0 FROM bitcoinheist_observed")
    return " UNION ALL ".join(parts)


def _mbal_conditions(db, tables: set) -> tuple[str, str]:
    """MBAL keeps its texts in a dictionary. An entry without a category or a name is no classification."""
    if "mbal_dict" not in tables:
        return "0", "0"
    from app.intel.mbal_import import _categories
    empty = {"", "none", "unknown", "other", "null", "nan", "unlabeled", "unlabelled"}
    named = [r[0] for r in db.execute("SELECT id, value FROM mbal_dict WHERE kind='cat'") if {c.lower() for c in _categories(r[1])} - empty]
    nameless = [r[0] for r in db.execute("SELECT id, value FROM mbal_dict WHERE kind='ent'") if str(r[1]).strip().lower() in empty]
    return f"cat IN ({','.join(map(str, named)) or 'NULL'})", f"ent NOT IN ({','.join(map(str, nameless)) or -1})"


def _tiers(db, tables: set, observed: int, counts: dict, sanctions: dict, typed: dict) -> dict:
    """The counts of the owner's tiers, with what each is a part of, and the records that are in none of them.

    typed: contracts of the address index, and how many of the addresses in the database are among them (all, with a category, with an approved label)."""
    classified = counts["classified"] + typed["records"] - typed["classified"]
    usable = counts["classified_usable"] + typed["records"] - typed["classified_usable"]
    values = {"observed": observed, "unknown": observed - classified, "classified": classified, "classified_usable": counts["classified_usable"], "classified_by_code": typed["records"],
              "classified_research_only": classified - usable, "entity_attributed": counts["entity_attributed"], "evidence_verified": counts["evidence_verified"]}
    one = lambda sql: db.execute(sql).fetchone()[0]  # noqa: E731
    beside = {"heuristic_only": counts["heuristic_only"], "conflicting": counts["conflicting"], "research_only": counts["research_only"],
              "quarantined_records": one("SELECT COUNT(*) FROM mbal_quarantine") if "mbal_quarantine" in tables else 0,
              "expired_or_withdrawn_labels": one(f"SELECT COUNT(*) FROM address_labels WHERE tenant_id IS NULL AND NOT ({CURRENT_LABEL})") if "address_labels" in tables else 0,
              "official_sanctions_matches": sum(sanctions.values())}
    return {"tiers": [{"id": k, "name": name, "part_of": part, "meaning": meaning, "addresses": values[k]} for k, name, part, meaning in TIERS], "beside": beside,
            "code_index": {"editions": typed["editions"], "addresses": typed["records"], "without_use": typed["without_use"], "sampled": typed["sampled"]},
            "target": {"classified": TARGET, "reached_percent": round(100 * classified / TARGET, 2), "usable_percent": round(100 * usable / TARGET, 2), "observed_research": STRETCH},
            "note": "Classified and unknown together are all observed addresses. Every other row is a part of the row that it names; adding them up would count addresses twice. Records are counted, not owners."
                    + (f" How many contracts are also in the database was read from one in {typed['sampled']} addresses, so the totals are close, not exact." if typed["sampled"] > 1 else "")}


SAMPLE_ROWS = 300_000   # addresses of the database that are looked up in the index at a recount


def _index_overlap(db, tables: set, indexes: dict):
    """An SQL function that says whether an address of the database is in the address index. In a large database it looks at one address in N and counts it N times."""
    rows = sum(db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("address_labels", "mbal_labels") if t in tables) if indexes else 0
    every = max(1, rows // SAMPLE_ROWS)

    def typed(network, address):
        index = indexes.get(network)
        if index is None or not address_index.ADDRESS.match(address or "") or (every > 1 and address_index.key_of(address) % every):
            return 0
        return every if index.has(address) else 0
    db.create_function("in_index", 2, typed, deterministic=True)
    return every


def compute() -> dict:
    t0 = time.time()
    with connect() as db:
        ensure_schema(db)
    with connect() as db:
        db.execute("PRAGMA temp_store=FILE")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        union = _union_sql(tables, *_mbal_conditions(db, tables))
        indexes = address_index.load()
        index_info = {name: index.summary() for name, index in indexes.items()}
        typed = {"sampled": _index_overlap(db, tables, indexes), "records": sum(i["addresses"] for i in index_info.values()), "all": 0, "classified": 0, "classified_usable": 0,
                 "editions": {name: i["as_of"] for name, i in index_info.items()},
                 "without_use": sum(k["addresses"] for i in index_info.values() for k in i["kinds"] if k["kind"] in ("empty", "gas-storage"))}
        counts = dict.fromkeys(("classified", "classified_usable", "entity_attributed", "evidence_verified", "heuristic_only", "conflicting", "research_only"), 0)
        per_net = {}
        layers_per_net = {}
        verified = referenced = label_rows = overlap = 0
        if union:
            # One grouping of the union replaces two disk sorts. A pair may occur in many layers
            # or carry several classifications, but has only one strongest reference status.
            query = f"""WITH records(n, a, layer, verified, named, entity, guess, bad, good) AS ({union}),
                pairs AS (
                    SELECT n, a, SUM(layer='labels') AS labels, MAX(layer='unverified') AS unverified,
                           MAX(layer='research') AS research, MAX(verified) AS strongest,
                           MAX(named) AS named, MAX(named AND layer='labels') AS usable, MAX(named AND entity AND layer='labels') AS owned,
                           MAX(named AND entity AND verified=2) AS proven, MIN(CASE WHEN layer='labels' THEN guess END) AS guessed, MAX(bad)=1 AND MAX(good)=1 AS disputed,
                           in_index(n, a) AS typed
                    FROM records WHERE n IS NOT NULL AND a IS NOT NULL AND a<>''
                    GROUP BY n, a
                )
                SELECT n, COUNT(*), SUM(labels>0), SUM(unverified), SUM(research), SUM(labels),
                       SUM(strongest>0), SUM(strongest=2), SUM((labels>0)+unverified+research>1),
                       SUM(named), SUM(usable), SUM(owned), SUM(proven), SUM(COALESCE(guessed, 0) AND NOT unverified), SUM(disputed), SUM(labels=0),
                       SUM(typed), SUM(named*typed), SUM(usable*typed)
                FROM pairs GROUP BY n ORDER BY 2 DESC, n"""
            for network, total, labelled, unverified, research, rows, strong, cited, shared, *parts in db.execute(query):
                per_net[network] = total
                *parts, both, both_named, both_usable = parts
                for name, value in zip(counts, parts):
                    counts[name] += value or 0
                per_net[network] -= both or 0
                typed["all"] += both or 0
                typed["classified"] += both_named or 0
                typed["classified_usable"] += both_usable or 0
                layers = {"labels": labelled, "unverified": unverified, "research": research}
                layers_per_net[network] = {k: v for k, v in layers.items() if v}
                label_rows += rows
                verified += strong
                referenced += cited
                overlap += shared
        for name, info in index_info.items():
            per_net[name] = per_net.get(name, 0) + info["addresses"]
            layers_per_net.setdefault(name, {})["code"] = info["addresses"]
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
                "tiers": _tiers(db, tables, sum(per_net.values()), counts, sanc, typed),
                "note": "Each network and address counts once across current approved shared labels, MBAL, research and the index of contract types. "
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


def index_counted(snapshot: dict | None) -> bool:
    """Whether a count holds the same editions of the address index as the ones that are loaded now."""
    counted = (((snapshot or {}).get("tiers") or {}).get("code_index") or {}).get("editions", {})
    return counted == {name: index.as_of for name, index in address_index.load().items()}


def index_ready(pause=time.sleep) -> None:
    """Count again when the address index holds another edition than the last count. A count that was already running began without it, so its end is waited for."""
    while recount_running():
        pause(5)
    with connect() as db:
        last = latest(db)
    if last and not index_counted(last):
        recount_background()
