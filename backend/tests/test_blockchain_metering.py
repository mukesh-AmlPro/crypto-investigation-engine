"""Quota metering for the legacy blockchain route families."""
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from app.blockchain.metering import metric_for_path


def test_metric_mapping_covers_provider_searches_not_metadata():
    assert metric_for_path("/api/v1/bitcoin/transaction/" + "a" * 64, "GET") == "transaction_searches"
    assert metric_for_path("/api/v1/chains/ethereum/address/0xabc/balance", "GET") == "wallet_searches"
    assert metric_for_path("/api/v1/solana/address/abc/transactions", "GET") == "wallet_searches"
    assert metric_for_path("/api/v1/investigations/bitcoin/fund-flow", "POST") == "wallet_searches"
    assert metric_for_path("/api/v1/evm/base/index/next", "POST") == "transaction_searches"
    assert metric_for_path("/api/v1/bitcoin/validate/abc", "GET") is None
    assert metric_for_path("/api/v1/blockchain/catalog", "GET") is None


def test_legacy_blockchain_routes_consume_success_and_release_provider_failure(monkeypatch):
    monkeypatch.delenv("ETHEREUM_RPC_URL", raising=False)
    client = TestClient(app)
    seed, child = "a" * 64, "b" * 64
    success = client.post("/api/v1/investigations/bitcoin/fund-flow", json={
        "seed_tx_hash": seed,
        "max_hops": 2,
        "transactions": [
            {"network": "bitcoin", "tx_hash": seed, "status": "confirmed",
             "outputs": [{"output_index": 0, "amount": "1.0", "asset": "BTC"}]},
            {"network": "bitcoin", "tx_hash": child, "status": "confirmed",
             "inputs": [{"prev_tx_hash": seed, "output_index": 0, "amount": "1.0", "asset": "BTC"}],
             "outputs": [{"output_index": 0, "amount": "0.9", "asset": "BTC"}]},
        ],
    })
    assert success.status_code == 200

    failed = client.get("/api/v1/ethereum/transaction/0x" + "a" * 64)
    assert failed.status_code == 503

    with connect() as db:
        rows = [tuple(r) for r in db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1' ORDER BY id")]
    assert rows == [("wallet_searches", "consumed"), ("transaction_searches", "released")]


def test_invalid_transaction_hash_releases_quota_without_consuming(monkeypatch):
    monkeypatch.delenv("ETHEREUM_RPC_URL", raising=False)
    client = TestClient(app)
    response = client.get("/api/v1/ethereum/transaction/not-a-hash")
    assert response.status_code == 400
    with connect() as db:
        rows = [tuple(r) for r in db.execute(
            "SELECT metric,status FROM search_usage WHERE user_id='admin-1'"
        )]
    assert rows == [("transaction_searches", "released")]



def test_network_qualified_block_lookups_consume_transaction_quota():
    assert metric_for_path("/api/v1/chains/ethereum/block/19000000", "GET") == "transaction_searches"
    assert metric_for_path("/api/v1/chains/bitcoin/block/800000", "GET") == "transaction_searches"
    assert metric_for_path("/api/v1/chains/ethereum/block/19000000", "POST") is None
    assert metric_for_path("/api/v1/chains/ethereum/block/19000000/extra", "GET") is None
    assert metric_for_path("/api/v1/unrelated/block/19000000", "GET") is None


def test_unrelated_or_unclassified_provider_routes_keep_existing_mapping():
    assert metric_for_path("/api/v1/chains/ethereum/health", "GET") is None
    # Network verification and admin fan-out do not represent a wallet or transaction
    # search in the two existing buckets; they remain explicit S1.16 gaps.
    assert metric_for_path("/api/v1/evm/1/verify", "GET") is None
    assert metric_for_path("/api/v1/chains/health/check", "POST") is None
