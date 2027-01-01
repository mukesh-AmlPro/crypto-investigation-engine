"""S13.12 GraphSense TagPack import: synthetic TEST FIXTURE packs in the published YAML format."""
import io
import tarfile

import httpx
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import graphsense
from app.main import app

BTC, ETH = "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2", "0x" + "ab" * 20
PACK_A = f"""title: Test exchange pack
label: Test Exchange
category: exchange
source: https://example.test/exchange
confidence: ownership
tags:
- address: '{BTC}'
  currency: BTC
- address: '{ETH}'
  currency: ETH
- address: 'notvalid'
  currency: BTC
- address: '44AFFq5kSiGBoZ4NMDwYtN18obc8AemS33DBLWs3H7otXft3XjrpDtQGv7SqSsaBYBb98uNbr2VBBEt7f2wfn3RVGQBEP3A'
  currency: XMR
"""
PACK_B = f"""title: Test scam pack
label: Test scam
abuse: sextortion
source: https://example.test/scam
tags:
- address: '{BTC}'
  currency: BTC
"""


def _tar():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, text in (("repo-x/packs/a.yaml", PACK_A), ("repo-x/packs/b.yaml", PACK_B), ("repo-x/README.md", "x")):
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_parse_and_import_abuse_first_with_cap(monkeypatch):
    tags, stats = graphsense.parse_archive(_tar())
    assert stats == {"packs": 2, "unsupported_network": 1, "invalid": 1, "private_pack": 0}
    data = _tar()
    real = httpx.Client
    monkeypatch.setattr(graphsense.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=data)), **kw))
    c = TestClient(app)
    r = c.post("/api/v1/admin/datasets/graphsense/import", json={"max_tags": 1}).json()
    assert r["unique_labels_stored"] == 1 and r["abuse_labels"] == 1 and r["capped"]
    r = c.post("/api/v1/admin/datasets/graphsense/import", json={}).json()
    assert r["unique_labels_stored"] == 3 and r["unique_addresses"] == 2 and r["by_category"] == {"scam": 1, "exchange": 2}
    with connect() as db:
        row = db.execute("SELECT label, classification, source_url, evidence_reference FROM address_labels "
                         "WHERE origin='graphsense' AND active=1 AND category='scam'").fetchone()
    assert row[0] == "Test scam (sextortion)" and row[1] == "PUBLICLY REPORTED" and row[2] == "https://example.test/scam"
    assert "MIT" in row[3]
    assert c.get("/api/v1/admin/datasets/graphsense").json()["active_labels"] == 3


def test_import_refuses_when_disk_would_be_too_full(monkeypatch):
    import shutil
    from collections import namedtuple
    U = namedtuple("U", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda p: U(500 * 1048576, 400 * 1048576, 100 * 1048576))
    r = TestClient(app).post("/api/v1/admin/datasets/graphsense/import", json={"max_tags": 300000})
    assert r.status_code == 507 and "Nothing imported" in r.json()["detail"]


def test_etherscan_market_pack_is_not_darknet_and_stored_rows_are_corrected():
    """S7.16.01 (2027-01-01): Etherscan's "market" label page is not a list of darknet markets. TEST FIXTURE data."""
    bridge, shop = "0x" + "1a" * 20, "0x" + "2b" * 20
    pack = f"""title: Etherscan market labels
category: market
source: https://etherscan.io/accounts/label/market
tags:
- address: '{bridge}'
  currency: ETH
  label: Test bridge
- address: '{shop}'
  currency: ETH
  label: Test darknet shop
  source: https://example.test/darknet
- address: '{shop}'
  currency: ETH
  label: Test dark market concept
  category: dark_market
"""
    tags, _ = graphsense.parse_pack("p.yaml", pack)
    assert [(t["label"], t["category"]) for t in tags] == [("Test bridge", "other"), ("Test darknet shop", "darknet"),
                                                            ("Test dark market concept", "darknet")]
    from app.intel.labels import add_label
    with connect() as db:
        old = add_label(db, network="ethereum", address=bridge, label="Old bridge", category="darknet", classification="PUBLICLY REPORTED",
                        source=graphsense.SOURCE, source_url="https://etherscan.io/accounts/label/market", origin="graphsense")
        keep = add_label(db, network="ethereum", address=shop, label="Old shop", category="darknet", classification="PUBLICLY REPORTED",
                         source=graphsense.SOURCE, source_url="https://example.test/darknet", origin="graphsense")
        assert graphsense.correct_stored_categories(db) == 1
        assert graphsense.correct_stored_categories(db) == 0
        cats = dict(db.execute("SELECT id, category FROM address_labels WHERE id IN (?,?)", (old["id"], keep["id"])).fetchall())
        audited = db.execute("SELECT COUNT(*) FROM audit_log WHERE action='dataset.graphsense_category_corrected'").fetchone()[0]
    assert cats == {old["id"]: "other", keep["id"]: "darknet"} and audited >= 1
