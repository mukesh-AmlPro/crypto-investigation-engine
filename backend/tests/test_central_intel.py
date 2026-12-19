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
