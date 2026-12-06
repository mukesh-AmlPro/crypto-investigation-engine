from app.intel.account_clustering import build_evm_account_cluster

SEED = "0x" + "1" * 40
FUNDER = "0x" + "2" * 40
PEER = "0x" + "3" * 40
TX_SEED = "0x" + "a" * 64
TX_PEER = "0x" + "b" * 64


def transfer(tx_hash, sender, recipient, **extra):
    return {
        "tx_hash": tx_hash, "status": "confirmed", "from_address": sender,
        "to_address": recipient, "asset": "ETH", "kind": "native",
        "timestamp": "2026-01-01T00:00:00+00:00", **extra,
    }


def test_common_eoa_funding_is_reported_as_weak_evidence_with_provenance():
    result = build_evm_account_cluster(
        "ethereum", SEED, "ETH",
        {"items": [transfer(TX_SEED, FUNDER, SEED)], "source": "seed-source",
         "source_url": "https://example.test/seed", "retrieved_at": "now",
         "complete_history": True},
        {FUNDER: {"seed_funding": [], "page": {
            "items": [transfer(TX_PEER, FUNDER, PEER)], "source": "funder-source",
            "source_url": "https://example.test/funder", "retrieved_at": "now",
            "complete_history": True,
        }}},
    )
    assert result["coverage_status"] == "COMPLETE"
    assert result["method"] == "BOUNDED_EVM_COMMON_EOA_NATIVE_FUNDER_HEURISTIC"
    assert result["classification"] == "HEURISTIC"
    assert result["confidence"] == "low"
    assert result["candidates"][0]["address"] == PEER.lower()
    assert result["candidates"][0]["relationship"] == "COMMON_EOA_NATIVE_FUNDER"
    assert result["candidates"][0]["evidence"][0]["seed_funding_tx_hash"] == TX_SEED
    assert result["candidates"][0]["evidence"][0]["peer_funding_tx_hash"] == TX_PEER
    assert result["candidates"][0]["evidence"][0]["source_url"] == "https://example.test/funder"
    assert "does not prove" in result["candidates"][0]["warning"]


def test_account_clustering_excludes_tokens_pending_and_unrelated_funders():
    token = transfer("0x" + "c" * 64, FUNDER, SEED, contract="0x" + "4" * 40, kind="token")
    pending = transfer("0x" + "d" * 64, FUNDER, SEED, status="pending")
    result = build_evm_account_cluster(
        "ethereum", SEED, "ETH",
        {"items": [token, pending, transfer(TX_SEED, FUNDER, SEED)],
         "complete_history": False, "next_cursor": "older"},
        {FUNDER: {"page": {
            "items": [transfer(TX_PEER, FUNDER, PEER)], "complete_history": True,
        }}},
    )
    assert result["candidate_count"] == 1
    assert result["coverage_status"] == "PARTIAL"
    assert result["candidates"][0]["evidence_count"] == 1


def test_account_clustering_does_not_link_contract_or_token_funding():
    contract_funder = "0x" + "5" * 40
    contract_peer = "0x" + "6" * 40
    result = build_evm_account_cluster(
        "ethereum", SEED, "ETH",
        {"items": [transfer(TX_SEED, contract_funder, SEED)], "complete_history": True},
        {contract_funder: {"page": {"items": [
            transfer(TX_PEER, contract_funder, contract_peer, contract="0x" + "7" * 40, kind="token"),
        ], "complete_history": True}}},
    )
    assert result["candidate_count"] == 0
