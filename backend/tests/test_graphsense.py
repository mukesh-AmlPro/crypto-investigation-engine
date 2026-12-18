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
