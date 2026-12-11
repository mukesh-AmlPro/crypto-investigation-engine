import asyncio
import json

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import ChainAdapter, transfer
from app.db import connect
from app.intel import risk_rules, screening
from app.intel.labels import add_label
from app.main import app

INV = {"id": "inv-rr", "email": "inv-rr@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


def items():
    rows = [("t1", "tb1-mixer", "tb1-me", "0.4", "in"), ("t2", "tb1-mixer", "tb1-me", "0.7", "in"),
            ("t3", "tb1-me", "tb1-casino", "2", "out"), ("t4", "tb1-plain", "tb1-me", "5", "in")]
    return [{**transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC", source="TEST", address="tb1-me"),
             "direction": d} for h, f, t, a, d in rows]


def rule(**kw):
    base = {"id": "r1", "name": "Mixer inflow", "categories": ["mixer"], "direction": "in", "min_amount": None, "asset": "", "severity": "high"}
    return {**base, **kw}


def test_evaluate_sums_per_counterparty_and_respects_direction_and_minimum():
    cats = {"tb1-mixer": {"mixer"}, "tb1-casino": {"gambling"}}
    hits = risk_rules.evaluate([rule()], items(), cats)
    assert len(hits) == 1 and hits[0]["amount"] == "1.1" and hits[0]["transactions"] == ["t1", "t2"]
    assert hits[0]["direction"] == "received from"
    assert risk_rules.evaluate([rule(min_amount="2")], items(), cats) == []
    assert risk_rules.evaluate([rule(direction="out")], items(), cats) == []
    assert risk_rules.evaluate([rule(asset="ETH")], items(), cats) == []
    both = risk_rules.evaluate([rule(), rule(id="r2", name="Gambling", categories=["gambling"], direction="both", severity="medium")], items(), cats)
    assert [h["severity"] for h in both] == ["high", "medium"]


class Fake(ChainAdapter):
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test"}]

    def validate(self, a):
        return a

    async def history(self, address, limit=50, cursor=None):
        return self.history_result(address, [transfer("bitcoin", "h1", from_address="tb1-rr-mixer", to_address=address, amount="1",
                                                      asset="BTC", source="TEST FIXTURE", address=address)], complete=True)


def test_screening_flags_rule_hits_and_api_roles():
    with connect() as db:
        risk_rules.ensure_schema(db)
        db.execute("""INSERT INTO risk_rules (id,tenant_id,name,categories,direction,min_amount,asset,severity,enabled,created_by,created_at)
                      VALUES ('rr1','default','Mixer inflow',?,'in',NULL,'','high',1,'t','now')""", (json.dumps(["mixer"]),))
        add_label(db, network="bitcoin", address="tb1-rr-mixer", label="Mixer (test)", category="mixer",
                  classification="PUBLICLY REPORTED", source="TEST FIXTURE", source_url="https://example.test", tenant_id="default")
    r = asyncio.run(screening.screen_one("bitcoin", "tb1-rr-me", Fake(), check_exposure=True))
    assert r["rule_hits"] and r["rule_hits"][0]["rule"] == "Mixer inflow"
    assert r["status"] in ("Suspicious / Under Review", "High-Risk Exposure", "Verified Illicit Attribution")
    assert any("risk rule" in x for x in r["reasons"]) or r["status"] != "Suspicious / Under Review"

    client = TestClient(app)
    bad = client.post("/api/v1/risk-rules", json={"name": "Bad", "categories": ["nope"], "direction": "in", "severity": "high"})
    assert bad.status_code == 422
    made = client.post("/api/v1/risk-rules", json={"name": "Scam out", "categories": ["scam"], "direction": "out",
                                                   "min_amount": "0.5", "asset": "btc", "severity": "critical"})
    assert made.status_code == 201 and made.json()["asset"] == "BTC"
    listed = client.get("/api/v1/risk-rules").json()
    assert listed["can_edit"] and listed["templates"] and len(listed["items"]) == 2
    rid = made.json()["id"]
    upd = client.put(f"/api/v1/risk-rules/{rid}", json={"name": "Scam out", "categories": ["scam"], "direction": "out",
                                                         "severity": "high", "enabled": False})
    assert upd.json()["enabled"] is False
    before = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: INV
    try:
        assert client.get("/api/v1/risk-rules").json()["can_edit"] is False
        assert client.delete(f"/api/v1/risk-rules/{rid}").status_code == 403
    finally:
        app.dependency_overrides[get_current_user] = before
    assert client.delete(f"/api/v1/risk-rules/{rid}").status_code == 204
