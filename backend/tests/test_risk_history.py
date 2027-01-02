"""Wallet risk history stores immutable, tenant-scoped explainable assessments."""
import asyncio
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import audit
from app.auth import get_current_user
from app.db import connect
from app.intel import profile, risk_history
from app.main import app

client = TestClient(app)
ADDRESS = "0x00000000000000000000000000000000000000a1"


def assessment(score, band, factor_score, version="risk-test-1"):
    return {"score": score, "band": band, "methodology_version": version,
            "factors": [{"factor": "source_reliability", "score": factor_score, "weight": 10,
                         "contribution": factor_score / 10, "available": True,
                         "explanation": "Synthetic regression factor.", "evidence": []}],
            "overrides": [], "floors": []}


def test_profile_build_persists_history_and_factor_level_diff(monkeypatch):
    class FixtureAdapter:
        name = "Ethereum fixture"
        family, symbol, decimals = "EVM", "ETH", 18
        sources = [{"name": "test fixture"}]
        async def balance(self, address):
            return {"balance": "0", "source": "TEST FIXTURE", "retrieved_at": "2026-12-13T00:00:00+00:00"}
        def validate(self, address):
            return address

    async def empty_history(adapter, address, pages):
        return [], {"pages_fetched": 1, "complete_history": True, "more_available": False,
                    "coverage_note": "TEST FIXTURE", "source_retrievals": []}

    monkeypatch.setattr(profile, "get_adapter", lambda _network: FixtureAdapter())
    monkeypatch.setattr(profile, "collect_history", empty_history)
    monkeypatch.setattr(profile, "summarise", lambda _items, _address: {
        "counterparties": [], "first_seen_in_sample": None, "last_seen_in_sample": None, "total_received": "0",
        "total_sent": "0", "transaction_count": 0})
    monkeypatch.setattr(profile, "labels_for", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(profile.sanctions, "dataset_available", lambda _db: False)
    monkeypatch.setattr(profile.sanctions, "screen_address", lambda *_args, **_kwargs: {
        "classification": "No direct match", "confirmed": [], "potential": []})
    monkeypatch.setattr(profile.sanctions, "list_info", lambda _db: {})
    monkeypatch.setattr(profile.incidents, "accepted_for_address", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(profile.incidents, "accepted_for_addresses", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(profile.behaviour, "analyse", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(profile.assistant, "analyse", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(profile, "defi_exposure", lambda _counterparties: {"protocols": []})
    outputs = iter([assessment(20, "Low", 10), assessment(65, "High", 80, "risk-test-2")])
    monkeypatch.setattr(profile.risk, "wallet_risk", lambda **_kwargs: next(outputs))

    async def run_two():
        await profile.build_profile("ethereum", ADDRESS, pages=1, tenant_id="default")
        await profile.build_profile("ethereum", ADDRESS, pages=1, tenant_id="default")
    asyncio.run(run_two())

    response = client.get(f"/api/v1/risk-rules/history/ethereum/{ADDRESS}?limit=1")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["has_more"] is True
    latest = data["items"][0]
    assert latest["score"] == 65
    assert latest["methodology_version"] == "risk-test-2"
    changes = latest["changes_from_previous"]
    assert changes["score_changes"] == {"score": {"from": 20.0, "to": 65.0},
                                        "band": {"from": "Low", "to": "High"},
                                        "methodology_version": {"from": "risk-test-1", "to": "risk-test-2"}}
    assert changes["factor_changes"][0]["factor"] == "source_reliability"
    assert changes["factor_changes"][0]["changes"]["score"] == {"from": 10, "to": 80}

    with connect() as db:
        assert audit.verify_chain(db)["valid"] is True
        try:
            db.execute("UPDATE wallet_risk_assessments SET band='Critical'")
        except Exception as exc:
            assert "append-only" in str(exc)
        else:
            raise AssertionError("risk assessment update was not rejected")
        try:
            db.execute("DELETE FROM wallet_risk_assessments")
        except Exception as exc:
            assert "append-only" in str(exc)
        else:
            raise AssertionError("risk assessment deletion was not rejected")


def test_history_is_tenant_scoped_and_invalid_addresses_are_rejected(make_user):
    risk_history.record_assessment("ethereum", ADDRESS, "default", assessment(30, "Medium", 40))
    analyst = make_user("risk-history-other", "risk-history@example.test",
                        "A-Strong-Password-2026", tenant_id="tenant-other")
    app.dependency_overrides[get_current_user] = lambda: analyst
    try:
        hidden = client.get(f"/api/v1/risk-rules/history/ethereum/{ADDRESS}")
        invalid = client.get("/api/v1/risk-rules/history/ethereum/not-an-address")
        unsupported = client.get(f"/api/v1/risk-rules/history/unknown-chain/{ADDRESS}")
        assert hidden.status_code == 200 and hidden.json()["items"] == []
        assert invalid.status_code == 422
        assert unsupported.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_recorded_history_keeps_missing_scores_and_explanation_data_explicit():
    risk_history.record_assessment("ethereum", ADDRESS, "default",
                                   {"score": None, "band": "Insufficient data",
                                    "methodology_version": "risk-test-1", "factors": [],
                                    "overrides": ["Unavailable sanctions snapshot"], "floors": []})
    response = client.get(f"/api/v1/risk-rules/history/ethereum/{ADDRESS}")
    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["score"] is None
    assert item["band"] == "Insufficient data"
    assert item["overrides"] == ["Unavailable sanctions snapshot"]


def test_transaction_risk_history_is_scoped_deduplicated_and_reports_reason_changes(make_user):
    txid = "0x" + "a" * 64
    first = {"score": 0, "band": "Low", "methodology_version": "risk-test-1",
             "flagged_parties": [], "parties_screened": 2}
    first_id = risk_history.record_assessment("ethereum", txid, "default", first, scope="transaction")
    assert risk_history.record_assessment("ethereum", txid.upper().replace("0X", "0x"),
                                          "default", first, scope="transaction") == first_id
    second = {"score": 95, "band": "Critical", "methodology_version": "risk-test-1",
              "flagged_parties": [{"address": ADDRESS, "classification": "Confirmed sanctions address match"}],
              "parties_screened": 2}
    risk_history.record_assessment("ethereum", txid, "default", second, scope="transaction")

    response = client.get(f"/api/v1/risk-rules/history/ethereum/{txid}?scope=transaction&limit=1")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["scope"] == "transaction" and data["has_more"] is True
    latest = data["items"][0]
    assert latest["score"] == 95 and latest["flagged_parties"] == second["flagged_parties"]
    assert latest["changes_from_previous"]["score_changes"]["score"] == {"from": 0, "to": 95}
    assert latest["changes_from_previous"]["details_changes"] == [
        {"field": "flagged_parties", "from": [], "to": second["flagged_parties"]}]

    other = make_user("transaction-history-other", "transaction-history@example.test",
                      "A-Strong-Password-2026", tenant_id="tenant-other")
    app.dependency_overrides[get_current_user] = lambda: other
    try:
        hidden = client.get(f"/api/v1/risk-rules/history/ethereum/{txid}?scope=transaction")
        invalid = client.get("/api/v1/risk-rules/history/ethereum/not-a-valid-tx?scope=transaction")
        assert hidden.status_code == 200 and hidden.json()["items"] == []
        assert invalid.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_transaction_investigation_records_current_risk_history(monkeypatch):
    from app.intel import routes, sanctions

    class FixtureAdapter:
        async def transaction(self, tx_hash):
            return {"hash": tx_hash, "from": ADDRESS, "to": None, "transfers": []}

    monkeypatch.setattr(routes, "get_adapter", lambda _network: FixtureAdapter())
    monkeypatch.setattr(sanctions, "dataset_available", lambda _db: False)
    txid = "0x" + "b" * 64
    response = client.get(f"/api/v1/intel/tx/ethereum/{txid}")
    assert response.status_code == 200, response.text
    assert response.json()["risk_history"]["status"] == "recorded"
    history = client.get(f"/api/v1/risk-rules/history/ethereum/{txid}?scope=transaction")
    assert history.status_code == 200 and history.json()["items"][0]["band"] == "Insufficient data"


def test_legacy_wallet_history_schema_migrates_without_losing_rows():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        db.execute("""CREATE TABLE wallet_risk_assessments (
            id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, network TEXT NOT NULL,
            address TEXT NOT NULL, address_key TEXT NOT NULL,
            methodology_version TEXT NOT NULL, score REAL, band TEXT NOT NULL,
            assessment_json TEXT NOT NULL, created_at TEXT NOT NULL
        )""")
        db.execute("""INSERT INTO wallet_risk_assessments VALUES
                    ('legacy-1','default','ethereum',?,?, 'risk-v1',10,'Low','{}','2026-01-01')""",
                   (ADDRESS, ADDRESS.lower()))
        risk_history.ensure_schema(db)
        row = db.execute("SELECT id,assessment_scope FROM wallet_risk_assessments").fetchone()
        assert tuple(row) == ("legacy-1", "wallet")
    finally:
        db.close()


def test_case_history_groups_only_assessments_linked_to_an_authorized_case(make_user):
    txid = "0x" + "c" * 64
    risk_history.record_assessment("ethereum", ADDRESS, "default", assessment(35, "Medium", 40))
    risk_history.record_assessment("ethereum", txid, "default",
                                   {"score": 70, "band": "High", "methodology_version": "risk-test-1"},
                                   scope="transaction")
    case_response = client.post("/api/v1/cases", json={"title": "Risk history review"})
    assert case_response.status_code == 201, case_response.text
    case_id = case_response.json()["id"]
    for kind, reference in (("wallet", ADDRESS), ("transaction", txid)):
        linked = client.post(f"/api/v1/cases/{case_id}/links", json={
            "kind": kind, "network": "ethereum", "reference": reference,
        })
        assert linked.status_code == 201, linked.text

    response = client.get(f"/api/v1/risk-rules/history/case/{case_id}/history")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["scope"] == "case-linked" and len(result["items"]) == 2
    by_kind = {item["link_kind"]: item["history"] for item in result["items"]}
    assert by_kind["wallet"]["items"][0]["score"] == 35
    assert by_kind["transaction"]["items"][0]["score"] == 70
    assert "does not calculate a composite case risk score" in result["note"]

    other = make_user("case-history-other", "case-history@example.test",
                      "A-Strong-Password-2026", tenant_id="tenant-other")
    app.dependency_overrides[get_current_user] = lambda: other
    try:
        denied = client.get(f"/api/v1/risk-rules/history/case/{case_id}/history")
        assert denied.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_equal_timestamps_compare_in_save_order_across_the_page_boundary(monkeypatch):
    from types import SimpleNamespace

    # Deliberately reverse lexical ID order relative to insertion order.
    ids = iter(["z-first", "m-second", "a-last"])
    monkeypatch.setattr(risk_history, "uuid", SimpleNamespace(uuid4=lambda: next(ids)))
    monkeypatch.setattr(risk_history, "now_iso", lambda: "2026-12-13T00:00:00+00:00")
    for score in (20, 35, 25):
        risk_history.record_assessment("ethereum", ADDRESS, "default", assessment(score, "Medium", score))

    response = client.get(f"/api/v1/risk-rules/history/ethereum/{ADDRESS}?limit=2")
    assert response.status_code == 200
    history = response.json()
    assert history["has_more"] is True
    assert [item["id"] for item in history["items"]] == ["a-last", "m-second"]
    changes = [item["changes_from_previous"]["score_changes"]["score"] for item in history["items"]]
    assert changes == [{"from": 35, "to": 25}, {"from": 20, "to": 35}]
