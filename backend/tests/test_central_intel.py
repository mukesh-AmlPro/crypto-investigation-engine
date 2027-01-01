"""Central Intelligence Database: layered lookup, policies, Super Admin tabs and consolidated counts (TEST FIXTURE data)."""
import zipfile

from app import central_intel as ci
from app.auth import get_current_user
from app.db import connect
from app.intel import mbal_import as mi
from app.intel.labels import add_label
from app.main import app
from test_case_management import client  # noqa: F401

ETH = "0x" + "ab" * 20
INV = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}


def _seed(tmp_path, monkeypatch):
    p = tmp_path / "m.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("dataset_10m_ads.csv", f"chain,address,categories,entity,source\nethereum_mainnet,{ETH},sanctioned,TEST FIXTURE E,external\n"
                                           "bitcoin_mainnet,1boatslrhtknngkdxeeobr76b53lettpyt,cex,,external\n")
    monkeypatch.setattr(mi, "EXPECTED_ROWS", 2)
    mi.run(p)
    with connect() as db:
        add_label(db, network="ethereum", address=ETH, label="TEST FIXTURE Exchange", category="exchange", classification="INDEPENDENTLY VERIFIED",
                  source="GraphSense TagPacks", evidence_reference="x", origin="graphsense", entity="TEST FIXTURE Ex")
        add_label(db, network="ethereum", address=ETH, label="TEST FIXTURE ransom", category="ransomware", classification="PUBLICLY REPORTED",
                  source="BitcoinHeist (UCI, Akcora et al.)", evidence_reference="x", origin="bitcoinheist")


def test_layers_policy_and_shared_lookup(client, tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    with connect() as db:
        r = ci.lookup(db, "ethereum", ETH.upper().replace("0X", "0x"), "default")
        e = ci.lookup(db, "ethereum", ETH, "default", for_export=True)
    assert r["official_sanctions"] == [] and r["summary"]["unverified_labels"] == 1
    assert r["unverified_intelligence"][0]["sanctions_note"] and r["summary"]["highest_confidence"] == "high"
    assert {x["source"] for x in r["attributed_labels"]} == {"GraphSense TagPacks", "BitcoinHeist (UCI, Akcora et al.)"}
    assert [x["source"] for x in e["attributed_labels"]] == ["GraphSense TagPacks"] and e["unverified_intelligence"] == []
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: INV)
    s = client.get(f"/api/v1/intel/central/ethereum/{ETH}").json()
    assert s["summary"]["attributed_labels"] == 2
    assert client.post("/api/v1/intel/central/summaries/ethereum", json=[ETH]).json()["items"][ETH]["unverified_categories"] == ["sanctioned"]
    assert client.get("/api/v1/admin/central-intel/overview").status_code == 403


def test_admin_tabs_and_consolidated_counts(client, tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    d = ci.compute()
    assert d["by_network"]["ethereum"] == 1 and d["consolidated_unique_addresses"] == 1
    assert d["unique_addresses_by_layer"] == {"labels": 1, "unverified": 1}
    ov = client.get("/api/v1/admin/central-intel/overview").json()
    assert ov["snapshot"]["consolidated_unique_addresses"] == 1 and ov["live"]["quarantined"] == 1
    s = client.get("/api/v1/admin/central-intel/search", params={"network": "ethereum", "address": ETH}).json()
    assert s["summary"]["unverified_labels"] == 1 and "same_address_on_other_evm_networks" in s
    ent = client.get("/api/v1/admin/central-intel/entities", params={"q": "TEST FIXTURE"}).json()
    assert ent["attributed"] and ent["unverified_mbal"][0]["by_network"] == {"ethereum": 1}
    cats = {c["category"]: c for c in client.get("/api/v1/admin/central-intel/categories").json()["categories"]}
    assert cats["sanctioned"]["unverified_mbal_records"] == 1 and cats["ransomware"]["risk_weight"]
    assert client.get("/api/v1/admin/central-intel/quarantine").json()["total"] == 1
    q = client.get("/api/v1/admin/central-intel/quality").json()["checks"]
    assert any(c["check"].startswith("Addresses labelled both") and c["value"] == 1 for c in q)
    for tab in ("sanctions", "coverage", "sources", "imports", "backup"):
        assert client.get(f"/api/v1/admin/central-intel/{tab}").status_code == 200, tab


def _shared_labels():
    from datetime import datetime, timezone

    with connect() as db:
        def add(address, source="TEST FIXTURE shared A", **changes):
            vals = dict(network="ethereum", address=address, label="TEST FIXTURE indicator", category="scam",
                        classification="INDEPENDENTLY VERIFIED", source=source, evidence_reference="ref", origin="import")
            add_label(db, **{**vals, **changes})

        add(ETH)
        add(ETH, "TEST FIXTURE shared B", classification="PUBLICLY REPORTED")
        db.execute("UPDATE address_labels SET address=? WHERE source='TEST FIXTURE shared B'", (ETH.upper(),))
        add(ETH, network="polygon", evidence_reference="")  # same text on a different network
        for digit, changes in enumerate([
            {"tenant_id": "other-workspace"}, {"review_status": "pending"}, {"review_status": "rejected"},
            {"expires_at": datetime(2001, 1, 1, tzinfo=timezone.utc)}, {"classification": "USER-ADDED NOTE"},
        ]):
            add("0x" + str(digit) * 40, label="TEST FIXTURE withheld", **changes)


def test_shared_recount_never_treats_private_pending_or_expired_labels_as_current(client):
    _shared_labels()
    d = ci.compute()
    assert d["verified_label_addresses"] == 2
    assert d["by_network"] == {"ethereum": 1, "polygon": 1}
    assert d["unique_addresses_by_layer"] == {"labels": 2}
    assert d["shared_label_records"] == 3 and d["referenced_verified_addresses"] == 1
    assert d["multi_layer_addresses"] == 0
    with connect() as db:
        assert ci.latest(db)["referenced_verified_addresses"] == 1


def test_aggregates_deduplicate_across_sources_and_classifications(client, monkeypatch):
    from app import count_cache

    _shared_labels()
    for k in list(count_cache.memory):
        if k.startswith("central:"):
            monkeypatch.delitem(count_cache.memory, k)
    ci.compute()
    base = "/api/v1/admin/central-intel/"
    assert client.get(base + "overview").json()["live"]["label_records"] == 3
    assert client.get(base + "coverage").json()["label_audit"] == {
        "shared_label_records": 3, "labelled_addresses": 2, "verified_label_addresses": 2,
        "referenced_verified_addresses": 1, "multi_layer_addresses": 0,
    }
    assert client.get(base + "entities", params={"q": "withheld"}).json()["attributed"] == []
    rows = client.get(base + "categories").json()["categories"]
    cat = next(c for c in rows if c["category"] == "scam")
    assert cat["attributed_addresses"] == 2
    assert cat["attributed_by_classification"] == {"INDEPENDENTLY VERIFIED": 2, "PUBLICLY REPORTED": 1}
    datasets = client.get(base + "sources").json()["datasets"]
    labels = next(r for r in datasets if r["dataset"] == "Analyst and curated labels")
    assert labels["records"] == 3 and labels["unique_addresses"] == 2


def test_shared_recount_separates_observation_and_unverified_rows_from_referenced_labels(client, tmp_path, monkeypatch):
    from app.intel.bitcoinheist import ensure_observed_schema

    _seed(tmp_path, monkeypatch)
    with connect() as db:
        ensure_observed_schema(db)
        for address in ("1BoatSLRHtKNngkdXEeobR76b53LETtpyT", "1BoatSLRHtKNngkdXEeobR76b53LETtpyt"):
            db.execute("INSERT INTO bitcoinheist_observed VALUES (?, '2020', '2021', 1, 0, 0, 0)", (address,))
    d = ci.compute()
    assert d["consolidated_unique_addresses"] == 3
    assert d["unique_addresses_by_layer"] == {"labels": 1, "unverified": 1, "research": 2}
    assert d["multi_layer_addresses"] == 1
    assert d["verified_label_addresses"] == d["referenced_verified_addresses"] == 1
    assert d["shared_label_records"] == 2

def test_prior_snapshot_remains_on_disk_without_publishing_its_private_total(client):
    import json

    with connect() as db:
        ci.ensure_schema(db)
        data = json.dumps({"by_network": {"bitcoin": 8}, "verified_label_addresses": 17})
        db.execute("INSERT INTO central_intel_snapshots (computed_at, seconds, data_json) VALUES ('2026-12-18', 1, ?)", (data,))
        latest = ci.latest(db)
        assert latest["verified_label_addresses"] is None and latest["by_network"] == {"bitcoin": 8}
        assert db.execute("SELECT data_json FROM central_intel_snapshots ORDER BY id DESC LIMIT 1").fetchone()[0] == data
    assert client.get("/api/v1/admin/central-intel/coverage").json()["label_audit"] is None
