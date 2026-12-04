"""Tests for bounded, evidence-led UTXO co-spend clustering."""
from app.chains.utxo import Bitcoin, utxo_transfers
from app.intel.clustering import build_utxo_cluster


SEED = "bc1qseed"
PEER_A = "bc1qpeer-a"
PEER_B = "bc1qpeer-b"
TX1 = "a" * 64
TX2 = "b" * 64


def test_utxo_sender_history_preserves_co_spent_inputs():
    adapter = Bitcoin()
    rows = utxo_transfers(
        adapter, TX1,
        [(SEED, 150000), (PEER_A, 250000)],
        [(SEED, 50000), (PEER_B, 340000)],
        SEED, status="confirmed",
    )
    assert rows
    assert all(row["input_addresses"] == [PEER_A, SEED] for row in rows)


def test_cluster_only_links_confirmed_transactions_with_seed_input():
    result = build_utxo_cluster(
        "bitcoin", SEED,
        [
            {"tx_hash": TX1, "status": "confirmed", "input_addresses": [SEED, PEER_A],
             "timestamp": "2026-01-01T00:00:00+00:00", "source": "fixture"},
            {"tx_hash": TX2, "status": "pending", "input_addresses": [SEED, PEER_B]},
            {"tx_hash": "c" * 64, "status": "confirmed", "input_addresses": [PEER_A, PEER_B]},
        ],
        source="fixture", complete_history=False, next_cursor="older", coverage_note="fixture page",
    )
    assert result["candidate_count"] == 1
    candidate = result["candidates"][0]
    assert candidate["address"] == PEER_A
    assert candidate["classification"] == "HEURISTIC"
    assert candidate["confidence"] == "low"
    assert candidate["evidence"][0]["tx_hash"] == TX1
    assert result["skipped_pending_transactions"] == 1
    assert result["complete_history"] is False
    assert result["next_cursor"] == "older"
    assert any("do not prove" in text for text in result["limitations"])


def test_cluster_deduplicates_repeated_transfer_rows_for_same_transaction():
    result = build_utxo_cluster(
        "litecoin", SEED,
        [
            {"tx_hash": TX1, "status": "confirmed", "input_addresses": [SEED, PEER_A]},
            {"tx_hash": TX1, "status": "confirmed", "input_addresses": [SEED, PEER_A]},
        ],
        source="fixture", complete_history=True, next_cursor=None, coverage_note=None,
    )
    assert result["candidate_count"] == 1
    assert result["candidates"][0]["shared_input_transaction_count"] == 1


def test_cluster_ignores_missing_and_single_input_evidence():
    result = build_utxo_cluster(
        "bitcoin", SEED,
        [
            {"tx_hash": TX1, "status": "confirmed", "input_addresses": [SEED]},
            {"status": "confirmed", "input_addresses": [SEED, PEER_A]},
            {"tx_hash": TX2, "status": "confirmed", "input_addresses": None},
        ],
        source="fixture", complete_history=True, next_cursor=None, coverage_note=None,
    )
    assert result["candidate_count"] == 0
