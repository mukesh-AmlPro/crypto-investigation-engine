"""Audit coverage for downloadable investigation exports; all rows are TEST FIXTURE data."""

import json

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import routes as intel_routes
from app.main import app


def _fixture_profile(address):
    return {
        "network": "bitcoin",
        "address": address,
        "transfers": [{
            "network": "bitcoin",
            "tx_hash": "fixture-transaction-hash",
            "timestamp": "2026-01-01T00:00:00+00:00",
            "block": 1,
            "direction": "in",
            "from_address": "tb1-source-fixture",
            "to_address": address,
            "asset": "BTC",
            "contract": "",
            "amount": "1",
            "fee": "0",
            "status": "confirmed",
            "kind": "native",
            "source": "TEST FIXTURE",
        }],
    }


def test_wallet_transfers_csv_export_records_actor_target_time_and_digest(monkeypatch):
    async def build_profile(network, address, pages, tenant_id):
        assert network == "bitcoin"
        return _fixture_profile(address)

    monkeypatch.setattr(intel_routes, "build_profile", build_profile)
    monkeypatch.setattr(intel_routes, "reserve_search", lambda user, key: "test-reservation")
    monkeypatch.setattr(intel_routes, "finish_search", lambda reservation, succeeded: None)

    response = TestClient(app).get("/api/v1/intel/wallet/bitcoin/tb1-export-fixture/transfers.csv")
    assert response.status_code == 200
    digest = response.headers["x-content-sha256"]
    assert len(digest) == 64

    with connect() as db:
        row = db.execute(
            """SELECT created_at, actor_user_id, actor_email, actor_role, action, outcome,
                      target_type, target_id, details_json
               FROM audit_log WHERE action='wallet.transfers_csv_exported'"""
        ).fetchone()

    assert row is not None
    assert row["created_at"]
    assert (row["actor_user_id"], row["actor_email"], row["actor_role"]) == (
        "admin-1", "admin@example.test", "super_admin"
    )
    assert row["action"] == "wallet.transfers_csv_exported"
    assert row["outcome"] == "success"
    assert (row["target_type"], row["target_id"]) == ("address", "bitcoin:tb1-export-fixture")
    details = json.loads(row["details_json"])
    assert details == {"content_sha256": digest, "format": "csv", "rows": 1}
    assert "fixture-transaction-hash" not in row["details_json"]
    assert "tb1-source-fixture" not in row["details_json"]
