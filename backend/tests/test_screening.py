"""Address screening statuses (section 15). All data is TEST FIXTURE data."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.chains.base import ChainAdapter, ChainError, transfer
from app.chains.validation import InvalidAddress
from app.db import connect
from app.intel import sanctions, screening
from app.intel.labels import add_label
from app.main import app

SANCTIONED, SCAMMER, REPORTED, CLEAN, PEER, BROKEN = "tb1-sanctioned", "tb1-scammer", "tb1-reported", "tb1-clean", "tb1-peer", "tb1-broken"


UNAVAILABLE = "0f" * 32  # the source does not answer for this one
ANOTHER = "1e" * 32  # the source answers with a different transaction
REFUSED = "bad0" * 16  # a transaction id of the right form that the source refuses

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

    async def transaction(self, tx_hash):
        if tx_hash == UNAVAILABLE:
            raise ChainError("TEST FIXTURE provider outage")
        if tx_hash == REFUSED:
            raise ValueError("TEST FIXTURE invalid transaction hash")
        return self.tx_result("2d" * 32 if tx_hash == ANOTHER else tx_hash, transfers=[
            transfer("bitcoin", tx_hash, from_address=CLEAN, to_address=SANCTIONED,
                     amount="1", asset="BTC", source="TEST FIXTURE"),
            transfer("bitcoin", tx_hash, from_address=SCAMMER, to_address=REPORTED,
                     amount="0.5", asset="BTC", source="TEST FIXTURE"),
        ], extra={"from_address": CLEAN, "to_address": SANCTIONED, "source": "TEST FIXTURE"})


def load_dataset(with_data=True):
    with connect() as db:
        sanctions.ensure_schema(db)
        if not with_data:
            return
        db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,publish_date,status) VALUES "
                   "('v1','OFAC','test://',?,'12/02/2026','success')", (sanctions.now(),))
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
    assert r["status"] == "Insufficient Data" and any("No OFAC SDN snapshot" in g for g in r["data_gaps"])
    assert r["sanctions"]["dataset_stale"] is None


def test_screening_results_include_sync_freshness_and_failure_warning():
    load_dataset()
    loaded = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    with connect() as db:
        db.execute("UPDATE sanctions_versions SET retrieved_at=? WHERE id='v1'", (loaded,))
    result = screen([CLEAN], check_exposure=False)["results"][0]["sanctions"]["sync_status"]
    assert result["source"] == sanctions.SOURCE
    assert result["version_id"] == "v1"
    assert result["last_successful_sync"] == loaded
    assert result["warning"] is None

    failed_at = sanctions.now()
    with connect() as db:
        db.execute(
            "INSERT INTO sanctions_versions (id,source,url,retrieved_at,status,error) VALUES "
            "('v-fail','OFAC','test://',?,'failed','TEST FIXTURE error')",
            (failed_at,),
        )
    result = screen([CLEAN], check_exposure=False)["results"][0]["sanctions"]["sync_status"]
    assert result["last_failed_sync"] == failed_at
    assert result["warning"] == "The latest sync attempt failed; results use the previous successful version."
    assert "TEST FIXTURE error" not in str(result)

    old = (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()
    with connect() as db:
        db.execute("DELETE FROM sanctions_versions WHERE status='failed'")
        db.execute("UPDATE sanctions_versions SET retrieved_at=? WHERE id='v1'", (old,))
    result = screen([CLEAN], check_exposure=False)["results"][0]["sanctions"]["sync_status"]
    assert result["last_successful_sync"] == old
    assert "more than 48 h" in result["warning"]


def test_screening_without_dataset_reports_sync_warning():
    load_dataset(with_data=False)
    result = screen([CLEAN], check_exposure=False)["results"][0]["sanctions"]["sync_status"]
    assert result["last_successful_sync"] is None
    assert result["warning"] == "No OFAC SDN snapshot is available. OFAC screening could not run."


def test_last_success_stays_visible_after_many_failed_refreshes():
    load_dataset()
    loaded = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    with connect() as db:
        db.execute("UPDATE sanctions_versions SET retrieved_at=? WHERE id='v1'", (loaded,))
        db.executemany(
            "INSERT INTO sanctions_versions (id, source, url, retrieved_at, status) VALUES (?, 'OFAC', 'test://', ?, 'failed')",
            [(f"failed-{i}", sanctions.now()) for i in range(21)],
        )
    status = sanctions.status()
    assert len(status["versions"]) == 20
    assert all(row["status"] == "failed" for row in status["versions"])
    assert status["last_successful_update"]["id"] == "v1"
    assert status["stale"] is False
    result = screen([CLEAN], check_exposure=False)["results"][0]
    assert result["sanctions"]["dataset_version"]["id"] == "v1"
    assert result["status"] == "No Direct Match Found"


def test_old_sanctions_snapshot_retains_exact_matches_and_limits_negative_results():
    load_dataset()
    old = (datetime.now(timezone.utc) - timedelta(days=7, minutes=1)).isoformat()
    with connect() as db:
        db.execute("UPDATE sanctions_versions SET retrieved_at=? WHERE id='v1'", (old,))
    rows = {row["address"]: row for row in screen([CLEAN, SANCTIONED], check_exposure=False)["results"]}
    assert rows[CLEAN]["status"] == "Insufficient Data"
    assert rows[CLEAN]["sanctions"]["classification"] == "Insufficient data"
    assert rows[SANCTIONED]["status"] == "Official Sanctions Match"
    for row in rows.values():
        assert row["sanctions"]["dataset_stale"] is True
        assert any("over seven days old" in gap for gap in row["data_gaps"])
    client = TestClient(app)
    clean = client.get(f"/api/v1/intel/sanctions/screen/bitcoin/{CLEAN}")
    matched = client.get(f"/api/v1/intel/sanctions/screen/bitcoin/{SANCTIONED}")
    assert clean.status_code == matched.status_code == 200
    assert clean.json()["classification"] == "Insufficient data"
    assert matched.json()["classification"] == "Confirmed sanctions address match"
    assert matched.json()["dataset_stale"] is True
    assert matched.json()["dataset_version"]["id"] == "v1"


def test_matching_is_exact_never_fuzzy():
    load_dataset()
    near = SANCTIONED + "x"
    assert screen([near], check_exposure=False)["results"][0]["status"] == "No Direct Match Found"


def test_labels_show_provenance():
    load_dataset()
    lab = screen([SCAMMER], check_exposure=False)["results"][0]["labels"][0]
    assert lab["source"] == "TEST FIXTURE" and lab["classification"] == "INDEPENDENTLY VERIFIED" and lab["source_url"]


def test_transaction_screening_checks_all_distinct_participants():
    load_dataset()
    response = TestClient(app).post("/api/v1/intel/screen/transaction", json={
        "network": "bitcoin", "tx_hash": "test-transaction-hash-001"
    })
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["addresses_screened"] == 4
    status = {item["address"]: item["status"] for item in data["results"]}
    assert status[SANCTIONED] == "Official Sanctions Match"
    assert status[SCAMMER] == "Verified Illicit Attribution"
    assert status[REPORTED] == "Suspicious / Under Review"
    assert status[CLEAN] == "No Direct Match Found"
    assert all(item["sanctions"]["sync_status"]["version_id"] == "v1" for item in data["results"])
    with connect() as db:
        usage = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1' ORDER BY id"
        ).fetchall()
    assert [(row["metric"], row["status"]) for row in usage] == [("transaction_searches", "consumed")]


def test_address_screening_charges_each_unique_wallet_and_releases_provider_failure():
    load_dataset()
    data = screen([CLEAN, PEER, CLEAN, BROKEN, "not-a-bitcoin-address"])
    assert len(data["results"]) == 3
    with connect() as db:
        rows = [tuple(row) for row in db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1' ORDER BY id"
        )]
    assert rows == [
        ("wallet_searches", "consumed"),
        ("wallet_searches", "consumed"),
        ("wallet_searches", "released"),
    ]


def test_transaction_screening_releases_quota_when_provider_fails():
    response = TestClient(app).post("/api/v1/intel/screen/transaction", json={
        "network": "bitcoin", "tx_hash": UNAVAILABLE
    })
    assert response.status_code == 502
    with connect() as db:
        row = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (row["metric"], row["status"]) == ("transaction_searches", "released")


def test_invalid_and_duplicate_screening_addresses_do_not_overcharge():
    load_dataset()
    data = screen(["not-a-bitcoin-address", CLEAN, CLEAN], check_exposure=False)
    assert len(data["invalid"]) == 1 and len(data["results"]) == 1
    with connect() as db:
        rows = [tuple(row) for row in db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        )]
    assert rows == [("wallet_searches", "consumed")]


def test_address_screening_batch_rolls_back_reservations_when_quota_is_insufficient():
    from app.entitlements import ensure_schema
    load_dataset()
    with connect() as db:
        ensure_schema(db)
        db.execute("UPDATE plan_entitlements SET wallet_searches=1 WHERE plan='free'")
    from app.auth import get_current_user
    previous = app.dependency_overrides[get_current_user]
    # Quotas apply to investigators; Super Admins are recorded but never blocked.
    app.dependency_overrides[get_current_user] = lambda: {**previous(), "role": "investigator"}
    try:
        response = TestClient(app).post("/api/v1/intel/screen", json={
            "network": "bitcoin", "addresses": [CLEAN, PEER], "check_exposure": False
        })
    finally:
        app.dependency_overrides[get_current_user] = previous
    assert response.status_code == 429
    with connect() as db:
        rows = [tuple(row) for row in db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        )]
    assert rows == [("wallet_searches", "released")]


def test_transaction_screening_releases_quota_for_invalid_hash():
    response = TestClient(app).post("/api/v1/intel/screen/transaction", json={
        "network": "bitcoin", "tx_hash": REFUSED
    })
    assert response.status_code == 422
    with connect() as db:
        row = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (row["metric"], row["status"]) == ("transaction_searches", "released")



def test_transaction_investigation_includes_top_level_parties_in_risk(monkeypatch):
    load_dataset()

    class TopLevelOnlyAdapter(Fake):
        async def transaction(self, tx_hash):
            return self.tx_result(
                tx_hash,
                transfers=[],
                extra={"from": CLEAN, "to": SANCTIONED, "source": "TEST FIXTURE"},
            )

    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: TopLevelOnlyAdapter())
    response = TestClient(app).get("/api/v1/intel/tx/bitcoin/" + "a2" * 32)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert {item["address"] for item in payload["parties"]} == {CLEAN, SANCTIONED}
    assert payload["risk"]["parties_screened"] == 2
    assert payload["risk"]["band"] == "Critical"
    assert [item["address"] for item in payload["risk"]["flagged_parties"]] == [SANCTIONED]
    assert payload["assistant"]["status"] == "ok"
    assert payload["assistant"]["evidence"][0]["tx_hash"] == "a2" * 32
    assert payload["assistant"]["evidence"][0]["source"] == "TEST FIXTURE"
    assert payload["assistant"]["findings"][0]["evidence_ids"] == ["E1"]
    with connect() as db:
        row = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (row["metric"], row["status"]) == ("transaction_searches", "consumed")


def test_transaction_investigation_releases_quota_when_provider_fails(monkeypatch):
    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: Fake())
    response = TestClient(app).get(
        "/api/v1/intel/tx/bitcoin/" + UNAVAILABLE
    )
    assert response.status_code == 502
    with connect() as db:
        row = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (row["metric"], row["status"]) == ("transaction_searches", "released")


def test_an_answer_for_another_transaction_is_refused_and_costs_nothing(monkeypatch):
    """S2.7: both routes compare the id of the answer with the id that was asked for."""
    from app.chains import routes as chain_routes
    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: Fake())
    monkeypatch.setattr(chain_routes, "get_adapter", lambda network: Fake())
    for url in ("/api/v1/intel/tx/bitcoin/", "/api/v1/chains/bitcoin/tx/"):
        response = TestClient(app).get(url + ANOTHER)
        assert response.status_code == 502 and "another transaction" in response.text, url
    assert TestClient(app).get("/api/v1/chains/bitcoin/tx/nonsense-nonsense-nonsense").status_code == 422
    with connect() as db:
        assert {r["status"] for r in db.execute("SELECT status FROM search_usage WHERE user_id='admin-1'")} == {"released"}


def test_transaction_investigation_releases_quota_for_invalid_hash(monkeypatch):
    monkeypatch.setattr("app.intel.routes.get_adapter", lambda network: Fake())
    response = TestClient(app).get(
        "/api/v1/intel/tx/bitcoin/" + REFUSED
    )
    assert response.status_code == 422
    with connect() as db:
        row = db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        ).fetchone()
    assert (row["metric"], row["status"]) == ("transaction_searches", "released")



def test_sanctions_sync_freshness_does_not_change_screening_decision():
    load_dataset()

    def decision():
        result = screen([SANCTIONED], check_exposure=False)["results"][0]
        return result, {
            "status": result["status"],
            "classification": result["sanctions"]["classification"],
            "confirmed": result["sanctions"]["confirmed"],
            "potential": result["sanctions"]["potential"],
        }

    fresh, expected_decision = decision()
    assert fresh["status"] == "Official Sanctions Match"
    assert fresh["sanctions"]["sync_status"]["warning"] is None

    failed_at = sanctions.now()
    with connect() as db:
        db.execute(
            "INSERT INTO sanctions_versions (id,source,url,retrieved_at,status,error) VALUES "
            "('v-fail','OFAC','test://',?,'failed','TEST FIXTURE error')",
            (failed_at,),
        )
    failed, failed_decision = decision()
    assert failed["sanctions"]["sync_status"]["last_failed_sync"] == failed_at
    assert failed["sanctions"]["sync_status"]["warning"] is not None

    stale_at = (datetime.now(timezone.utc) - timedelta(hours=49)).isoformat()
    with connect() as db:
        db.execute("DELETE FROM sanctions_versions WHERE status='failed'")
        db.execute("UPDATE sanctions_versions SET retrieved_at=? WHERE id='v1'", (stale_at,))
    stale, stale_decision = decision()
    assert stale["sanctions"]["sync_status"]["warning"] is not None

    assert failed_decision == stale_decision == expected_decision


def test_history_evidence_distinguishes_skipped_failed_and_empty():
    load_dataset()
    skipped = screen([CLEAN], check_exposure=False)["results"][0]
    assert skipped["history_evidence"] == {"status": "NOT_REQUESTED"}
    rows = {r["address"]: r["history_evidence"] for r in screen([BROKEN, SANCTIONED])["results"]}
    assert rows[BROKEN] == {"status": "UNAVAILABLE"}
    assert rows[SANCTIONED]["status"] == "PROVIDER_REPORTED_COMPLETE"
    assert rows[SANCTIONED]["transfer_count"] == 0


@pytest.mark.parametrize("complete,cursor,status", [
    (False, "fixture-cursor", "PARTIAL"),
    (True, "fixture-cursor", "CONFLICTING_METADATA"),
    (None, None, "UNVERIFIED"),
])
def test_history_evidence_preserves_page_time_and_excludes_raw_cursor(monkeypatch, complete, cursor, status):
    load_dataset()

    async def history(self, address, limit):
        return {"items": [], "source": "fixture", "retrieved_at": "2026-01-01T00:00:00Z",
                "next_cursor": cursor, "complete_history": complete, "source_url": "private-url"}

    monkeypatch.setattr(Fake, "history", history)
    result = screen([CLEAN, PEER])["results"][0]                                  # a list reads one page for each address
    assert result["history_evidence"] == {"status": status, "source": "fixture",
                                          "retrieved_at": "2026-01-01T00:00:00Z", "transfer_count": 0}
    assert "fixture-cursor" not in str(result) and "private-url" not in str(result)


def test_transfer_rule_outcome_is_independent_of_sanctions_and_page_availability(monkeypatch):
    load_dataset()
    assert screen([CLEAN])["results"][0]["rule_status"] == "NO_ACTIVE_RULES"
    rule = dict(id="synthetic", name="Flagged counterparty", categories=["sanctioned", "scam"],
                direction="both", severity="high")
    monkeypatch.setattr(screening.risk_rules, "active_rules", lambda db, tenant_id: [rule])
    rows = {r["address"]: r for r in screen([PEER, SANCTIONED, CLEAN, BROKEN])["results"]}
    assert rows[PEER]["rule_status"] == "MATCHED"
    assert rows[PEER]["sanctions"]["classification"] == "No match found"
    assert rows[CLEAN]["rule_status"] == "NO_HITS_ON_PAGE"
    assert rows[BROKEN]["rule_status"] == "UNAVAILABLE"
    assert rows[SANCTIONED]["rule_status"] == "EMPTY_PAGE"
    assert rows[SANCTIONED]["status"] == "Official Sanctions Match"
    assert screen([CLEAN], check_exposure=False)["results"][0]["rule_status"] == "NOT_REQUESTED"

    async def with_hit(self, address, limit, cursor=None):
        item = transfer("bitcoin", "fixture", from_address=SCAMMER, to_address=address, amount="1",
                        asset="BTC", source="TEST FIXTURE", address=address)
        return self.history_result(address, [item], complete=True)

    monkeypatch.setattr(Fake, "history", with_hit)
    both = screen([SANCTIONED])["results"][0]
    assert both["status"] == "Official Sanctions Match"
    assert both["rule_status"] == "MATCHED" and both["rule_hits"][0]["rule_id"] == "synthetic"


def test_source_and_use_of_funds_by_category_only_when_transactions_were_read(monkeypatch):
    """S7.21.01: wallet KYT shows where sampled funds came from and went to; nothing is shown without transactions."""
    load_dataset()

    async def history(self, address, limit=50, cursor=None):
        if address == BROKEN:
            raise ChainError("TEST FIXTURE outage")
        rows = [("a1", SCAMMER, CLEAN, "3"), ("a2", "tb1-nobody", CLEAN, "1"), ("a3", CLEAN, SANCTIONED, "2")]
        return self.history_result(address, [transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC",
                                                      timestamp="2026-01-01T00:00:00+00:00", source="TEST FIXTURE", address=address)
                                             for h, f, t, a in rows], complete=True)

    monkeypatch.setattr(Fake, "history", history)
    result = screen([CLEAN])["results"][0]
    flows = result["source_use"]
    source, use = flows["source_of_funds"]["BTC"], flows["use_of_funds"]["BTC"]
    assert source["total"] == 4.0 and source["transfers"] == 2
    assert source["by_category"]["scam"]["share_pct"] == 75.0 and source["by_category"]["unknown"]["share_pct"] == 25.0
    assert source["unknown_share_pct"] == 25.0
    assert use["by_category"] == {"sanctioned": {"value": 2.0, "value_exact": "2", "transfers": 1, "transactions": ["a3"], "share_pct": 100.0}}
    assert flows["exchange_reduces_risk"] is False and "not clean" in flows["note"]
    # The breakdown explains the result; it does not change the status rule.
    assert result["status"] == "High-Risk Exposure"

    assert screen([CLEAN], check_exposure=False)["results"][0]["source_use"] is None
    assert screen([BROKEN])["results"][0]["source_use"] is None


def test_source_and_use_of_funds_uses_workspace_tiers_without_lowering_categories(monkeypatch):
    load_dataset()
    from app.intel import risk_tiers

    async def history(self, address, limit=50, cursor=None):
        rows = [("w1", "tb1-tiered", CLEAN, "1"), ("w2", SCAMMER, CLEAN, "1")]
        return self.history_result(address, [transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC",
                                                      timestamp="2026-01-01T00:00:00+00:00", source="TEST FIXTURE", address=address)
                                             for h, f, t, a in rows], complete=True)

    monkeypatch.setattr(Fake, "history", history)
    monkeypatch.setattr(risk_tiers, "tiers_for", lambda db, tenant, network, addresses: {
        a: {"tier": "high", "reason": "TEST FIXTURE", "id": "t"} for a in addresses if a in ("tb1-tiered", SCAMMER)})
    cats = screen([CLEAN])["results"][0]["source_use"]["source_of_funds"]["BTC"]["by_category"]
    assert set(cats) == {"workspace-high", "scam"}
