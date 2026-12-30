"""Synthetic clustering goldens; these fixtures are not real wallets or attribution."""
import json
from pathlib import Path

import pytest

from app.intel.account_clustering import build_evm_account_cluster

FIXTURES = json.loads((Path(__file__).parent / "golden" / "clustering_cases.json").read_text(encoding="utf-8"))


def _row(item):
    return {
        "tx_hash": item["tx"], "amount": item.get("amount", "1"), "from_address": item["from"], "to_address": item["to"],
        "status": item.get("status", "success"), "asset": item.get("asset", "ETH"),
        "kind": item.get("kind", "native"), "contract": item.get("contract"),
        "block": 100, "timestamp": "2026-01-01T00:00:00Z",
    }


def _page(items, complete, next_cursor=None):
    return {
        "items": [_row(item) for item in items],
        "source": "SYNTHETIC TEST FIXTURE",
        "source_url": "https://example.test/fixture-history",
        "retrieved_at": "2026-01-02T00:00:00Z",
        "complete_history": complete,
        "next_cursor": next_cursor,
    }


@pytest.mark.parametrize("case", FIXTURES, ids=lambda case: case["id"])
def test_clustering_matches_synthetic_golden_expectations(case):
    seed_page = _page(case["seed_transfers"], case["seed_complete"])
    funder_page = _page(case["funder_transfers"], case["funder_complete"], case.get("funder_next_cursor"))
    result = build_evm_account_cluster(
        case["network"], case["seed"], case["symbol"], seed_page,
        {case["funder"]: {"page": funder_page}},
    )

    observed = [{
        "address": item["address"],
        "confidence": item["confidence"],
        "classification": item["classification"],
        "shared_funder_count": item["shared_funder_count"],
        "evidence_count": item["evidence_count"],
    } for item in result["candidates"]]
    assert observed == case["expected"], case["id"]
    assert result["coverage_status"] == case["expected_coverage"]
    for item in result["candidates"]:
        assert item["relationship"] == "COMMON_EOA_NATIVE_FUNDER"
        assert "does not prove" in item["warning"]
