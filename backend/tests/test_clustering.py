"""Tests for bounded, evidence-led UTXO co-spend clustering."""
from app.intel.clustering import build_utxo_cluster

SEED = "bc1qseed"
PEER_A = "bc1qpeer-a"
PEER_B = "bc1qpeer-b"
TX1 = "a" * 64
TX2 = "b" * 64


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
            {"tx_hash": TX2, "status": "confirmed"},
        ],
        source="fixture", complete_history=None, next_cursor=None, coverage_note=None,
    )
    assert result["candidate_count"] == 0


def test_cluster_bounds_candidates_and_evidence():
    rows = []
    for index in range(30):
        peer = f"bc1qpeer{index:02d}"
        rows.append({"tx_hash": f"{index:064x}", "status": "confirmed",
                     "input_addresses": [SEED, peer]})
    result = build_utxo_cluster(
        "bitcoin", SEED, rows, source="fixture", complete_history=False,
        next_cursor="older", coverage_note="partial",
    )
    assert result["candidate_count"] == 30
    assert len(result["candidates"]) == 30
    assert all(row["confidence"] == "low" for row in result["candidates"])


def test_cluster_reports_total_count_when_candidate_list_is_capped():
    rows = [
        {"tx_hash": f"{index:064x}", "status": "confirmed",
         "input_addresses": [SEED, f"bc1qpeer{index:03d}"]}
        for index in range(125)
    ]
    result = build_utxo_cluster(
        "bitcoin", SEED, rows, source="fixture", complete_history=False,
        next_cursor="older", coverage_note="partial",
    )
    assert result["candidate_count"] == 125
    assert len(result["candidates"]) == 100
    assert result["candidates_truncated"] is True


def test_transitive_cluster_follows_bounded_co_spend_paths_without_claiming_ownership():
    from app.intel.clustering import build_utxo_cluster_graph

    result = build_utxo_cluster_graph(
        "bitcoin", SEED,
        {
            SEED: {"source": "fixture", "items": [
                {"tx_hash": TX1, "status": "confirmed", "input_addresses": [SEED, PEER_A]},
            ]},
            PEER_A: {"source": "fixture", "items": [
                {"tx_hash": TX2, "status": "confirmed", "input_addresses": [PEER_A, PEER_B]},
            ]},
            PEER_B: {"source": "fixture", "items": []},
        },
        max_hops=2, max_addresses=10,
    )
    by_address = {row["address"]: row for row in result["candidates"]}
    assert by_address[PEER_A]["hop"] == 1
    assert by_address[PEER_B]["hop"] == 2
    assert by_address[PEER_B]["relationship"] == "TRANSITIVE_CO_SPEND"
    assert by_address[PEER_B]["confidence"] == "low"
    assert "do not prove" in by_address[PEER_B]["warning"]


def test_transitive_cluster_respects_hop_and_address_bounds():
    from app.intel.clustering import build_utxo_cluster_graph

    result = build_utxo_cluster_graph(
        "bitcoin", SEED,
        {
            SEED: {"items": [{"tx_hash": TX1, "status": "confirmed", "input_addresses": [SEED, PEER_A]}]},
            PEER_A: {"items": [{"tx_hash": TX2, "status": "confirmed", "input_addresses": [PEER_A, PEER_B]}]},
        },
        max_hops=1, max_addresses=2,
    )
    assert [row["address"] for row in result["candidates"]] == [PEER_A]


def _bitcoin_rows(outputs, inputs=None):
    from app.chains.utxo import Bitcoin, utxo_transfers

    return utxo_transfers(Bitcoin(), TX1, inputs or [(SEED, 80), (PEER_A, 30)],
                          outputs, SEED, status="confirmed")


def test_bitcoin_profile_replays_corrections_without_expanding_change():
    import pytest
    from app.intel.clustering import build_utxo_cluster_graph

    rows = _bitcoin_rows([(SEED, 10), ("merchant", 95)])
    pages = {SEED: {"items": rows}, PEER_A: {"items": [
        {"status": "confirmed", "tx_hash": TX2, "input_addresses": [PEER_A, PEER_B]}]}}

    def profile(*corrections):
        return build_utxo_cluster_graph("bitcoin", SEED, pages, max_hops=2, max_addresses=5,
                                        corrections=corrections)["entity_profile"]

    first = profile()
    assert first["candidate_addresses"] == [PEER_A, PEER_B]
    assert first["possible_change"][0]["address"] == SEED
    reject = dict(version=1, tx_hash=TX1, action="exclude", reason="collaborative spend")
    restore = dict(version=2, tx_hash=TX1, action="restore", reason="reviewed")
    assert profile(reject)["candidate_addresses"] == []
    assert profile(reject)["possible_change"] == []
    restored = profile(reject, restore)
    assert restored["correction_version"] == 2
    assert restored["corrections"] == [reject, restore]
    assert restored["candidate_addresses"] == first["candidate_addresses"]
    with pytest.raises(ValueError):
        profile(restore)
    rows.extend(_bitcoin_rows([("x", 50), ("y", 50)]))
    assert profile(reject, restore)["candidate_addresses"] == []
    assert profile()["negative_evidence"] == {TX1: "possible_coinjoin"}


def test_incomplete_bitcoin_inputs_suppress_common_input_links():
    rows = _bitcoin_rows([("x", 90)], [(SEED, 80), (PEER_A, 30), (None, None)])
    result = build_utxo_cluster("bitcoin", SEED, rows, source="fixture", complete_history=False,
                                next_cursor="older", coverage_note=None)
    assert result["negative_evidence"] == {TX1: "incomplete_transaction"}
    assert result["candidates"] == []
    assert result["next_cursor"] == "older"


def test_coinjoin_does_not_trigger_peer_history_requests(monkeypatch):
    import asyncio
    from app.intel import routes

    class Fixture:
        family = "UTXO"
        validate = staticmethod(str)

        async def history(self, address, limit):
            assert address == SEED
            return {"items": _bitcoin_rows([("x", 50), ("y", 50)])}

    monkeypatch.setattr(routes, "get_adapter", lambda network: Fixture())
    result = asyncio.run(routes._utxo_cluster("bitcoin", SEED, 10, 2, 5))
    assert result["expanded_addresses"] == 1
    assert result["candidates"] == []
    assert result["entity_profile"]["negative_evidence"] == {TX1: "possible_coinjoin"}
