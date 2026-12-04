"""Address screening statuses (section 15). All data is TEST FIXTURE data."""
import json

import pytest
from fastapi.testclient import TestClient

from app.chains.base import ChainAdapter, ChainError, transfer
from app.chains.validation import InvalidAddress
from app.db import connect
from app.intel import sanctions, screening
from app.intel.labels import add_label
from app.main import app

SANCTIONED, SCAMMER, REPORTED, CLEAN, PEER, BROKEN = "tb1-sanctioned", "tb1-scammer", "tb1-reported", "tb1-clean", "tb1-peer", "tb1-broken"


class Fake(ChainAdapter):
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test"}]

    def validate(self, a):
        if not a.startswith("tb1-"):
            raise InvalidAddress("Not a valid Bitcoin address")
        return a

    async def history(self, address, limit=50, cursor=None):
        if address == BROKEN:
            raise ChainError("TEST FIXTURE outage")
        rows = {PEER: [("p1", PEER, SANCTIONED, "1")], CLEAN: [("c1", "tb1-nobody", CLEAN, "1")]}.get(address, [])
        return self.history_result(address, [transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC",
                                                      timestamp="2026-01-01T00:00:00+00:00", source="TEST FIXTURE", address=address)
                                             for h, f, t, a in rows], complete=True)


def load_dataset(with_data=True):
    with connect() as db:
        sanctions.ensure_schema(db)
        if not with_data:
            return
        db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,publish_date,status) VALUES "
                   "('v1','OFAC','test://','2026-12-02T00:00:00+00:00','12/02/2026','success')")
        db.execute("INSERT INTO sanctions_addresses (id,source,address,address_key,currency_code,networks,entity_name,programs,"
                   "first_version,last_version) VALUES ('s1','OFAC',?,?,'XBT',?, 'TEST FIXTURE ENTITY','[]','v1','v1')",
                   (SANCTIONED, sanctions.key_for(SANCTIONED), json.dumps(["bitcoin"])))
        add_label(db, network="bitcoin", address=SCAMMER, label="Scam (test)", category="scam", classification="INDEPENDENTLY VERIFIED",
                  source="TEST FIXTURE", source_url="https://example.test", tenant_id="default")
        add_label(db, network="bitcoin", address=REPORTED, label="Reported scam (test)", category="scam",
                  classification="COMMUNITY LABEL", source="TEST FIXTURE", source_url="https://example.test", tenant_id="default")


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(screening, "get_adapter", lambda n: Fake())


def screen(addresses, **kw):
    r = TestClient(app).post("/api/v1/intel/screen", json={"network": "bitcoin", "addresses": addresses, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_each_status_in_priority_order():
    load_dataset()
    d = screen([SANCTIONED, SCAMMER, PEER, REPORTED, CLEAN, BROKEN, "0xnot-bitcoin", CLEAN])
    status = {r["address"]: r["status"] for r in d["results"]}
    assert status == {SANCTIONED: "Official Sanctions Match", SCAMMER: "Verified Illicit Attribution",
                      PEER: "High-Risk Exposure", REPORTED: "Suspicious / Under Review",
                      CLEAN: "No Direct Match Found", BROKEN: "Insufficient Data"}
    assert d["invalid"][0]["address"] == "0xnot-bitcoin"
    assert len(d["results"]) == 6  # duplicate removed
    peer = next(r for r in d["results"] if r["address"] == PEER)
    assert peer["direct_exposure"][0]["address"] == SANCTIONED and peer["direct_exposure"][0]["transactions"] == ["p1"]
    clean = next(r for r in d["results"] if r["address"] == CLEAN)
    assert "not mean low risk" in clean["note"]
    assert d["counts"]["No Direct Match Found"] == 1


def test_missing_sanctions_dataset_gives_insufficient_data():
    load_dataset(with_data=False)
    r = screen([CLEAN])["results"][0]
    assert r["status"] == "Insufficient Data" and any("No sanctions dataset" in g for g in r["data_gaps"])


def test_matching_is_exact_never_fuzzy():
    load_dataset()
    near = SANCTIONED + "x"
    assert screen([near], check_exposure=False)["results"][0]["status"] == "No Direct Match Found"


def test_labels_show_provenance():
    load_dataset()
    lab = screen([SCAMMER], check_exposure=False)["results"][0]["labels"][0]
    assert lab["source"] == "TEST FIXTURE" and lab["classification"] == "INDEPENDENTLY VERIFIED" and lab["source_url"]
