"""S6.16 rule versioning and backtesting. TEST FIXTURE transfers and labels; no provider calls."""
import asyncio

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import risk_rules, screening
from app.intel.labels import add_label
from app.main import app
from test_risk_rules import Fake

MIXER = {"name": "Mixer inflow", "categories": ["mixer"], "direction": "in", "severity": "high"}


def test_every_change_is_an_append_only_version():
    client = TestClient(app)  # default test user is the Super Admin
    rid = client.post("/api/v1/risk-rules", json=MIXER).json()["id"]
    client.put(f"/api/v1/risk-rules/{rid}", json={**MIXER, "min_amount": "2", "severity": "critical"})
    client.delete(f"/api/v1/risk-rules/{rid}")
    versions = client.get(f"/api/v1/risk-rules/{rid}/versions").json()["versions"]
    assert [(v["version"], v["change"]) for v in versions] == [(1, "added"), (2, "updated"), (3, "deleted")]
    assert versions[1]["rule"]["min_amount"] == "2" and versions[1]["rule"]["severity"] == "critical"
    with connect() as db:
        try:
            db.execute("UPDATE risk_rule_versions SET change='x'")
            raise AssertionError("versions must be append-only")
        except Exception as exc:  # noqa: BLE001
            assert "append-only" in str(exc)


def test_unknown_rule_has_no_versions():
    assert TestClient(app).get("/api/v1/risk-rules/nope/versions").status_code == 404


def test_screening_records_a_sample_and_a_draft_rule_can_be_backtested():
    with connect() as db:
        add_label(db, network="bitcoin", address="tb1-rr-mixer", label="Mixer (test)", category="mixer",
                  classification="PUBLICLY REPORTED", source="TEST FIXTURE", source_url="https://example.test", tenant_id="default")
    for who in ("tb1-a", "tb1-b", "tb1-c"):
        asyncio.run(screening.screen_one("bitcoin", who, Fake(), check_exposure=True))
    client = TestClient(app)
    result = client.post("/api/v1/risk-rules/backtest", json={"rule": MIXER}).json()
    draft = result["draft"]
    assert draft["addresses_in_sample"] == 3 and draft["addresses_flagged"] == 3 and draft["hits_by_severity"]["high"] == 3
    assert draft["sample_since"] and "not on all activity" in draft["note"]
    assert result["active_rules"]["addresses_flagged"] == 0          # no active rule yet
    stricter = client.post("/api/v1/risk-rules/backtest", json={"rule": {**MIXER, "min_amount": "5"}}).json()["draft"]
    assert stricter["addresses_flagged"] == 0
    other = client.post("/api/v1/risk-rules/backtest", json={"rule": {**MIXER, "categories": ["gambling"]}}).json()["draft"]
    assert other["addresses_flagged"] == 0


def test_sample_keeps_only_categorised_counterparties_and_is_tenant_scoped():
    with connect() as db:
        kept = risk_rules.record_sample(db, "default", "bitcoin", "tb1-x", [
            {"tx_hash": "h1", "direction": "in", "from_address": "tb1-cat", "to_address": "tb1-x", "amount": "1", "asset": "BTC"},
            {"tx_hash": "h2", "direction": "in", "from_address": "tb1-plain", "to_address": "tb1-x", "amount": "1", "asset": "BTC"},
            {"tx_hash": "h3", "direction": "in", "from_address": "tb1-cat", "to_address": "tb1-x", "amount": "1", "flags": ["dust_token"]},
        ], {"tb1-cat": {"scam"}})
        assert kept == 1
        assert risk_rules.backtest(db, "tenant-b", [{"id": "d", "name": "d", "categories": ["scam"], "direction": "in",
                                                     "severity": "low"}])["addresses_in_sample"] == 0


def test_only_the_super_admin_can_backtest():
    from app.auth import get_current_user
    before = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {"id": "inv", "email": "i@example.test", "role": "investigator",
                                                          "tenant_id": "default", "is_active": True}
    try:
        assert TestClient(app).post("/api/v1/risk-rules/backtest", json={"rule": MIXER}).status_code == 403
    finally:
        app.dependency_overrides[get_current_user] = before
