"""Golden-case checks for trace path accuracy using synthetic TEST DATA only."""
import asyncio
import json
from pathlib import Path

import pytest

from app.chains.base import ChainAdapter, transfer
from app.intel import trace

FIXTURES = json.loads((Path(__file__).parent / "golden" / "trace_cases.json").read_text(encoding="utf-8"))


class GoldenAdapter(ChainAdapter):
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin fixture", "BTC", 8, "UTXO"
    history_note = "Synthetic golden test fixture"
    base_url = "fixture://synthetic-history"
    sources = [{"name": "SYNTHETIC TEST FIXTURE"}]

    def __init__(self, histories):
        self.histories = histories

    def validate(self, address):
        return address

    async def balance(self, address):
        return self.balance_result(address, "0")

    async def history(self, address, limit=50, cursor=None):
        record = self.histories.get(address, {"complete": True, "items": []})
        items = [transfer("bitcoin", row["tx"], from_address=row["from"], to_address=row["to"],
                          amount=row["amount"], asset="BTC", source="SYNTHETIC TEST FIXTURE", address=address)
                 for row in record["items"]]
        return self.history_result(address, items, next_cursor=record.get("next_cursor"),
                                   complete=record["complete"])


@pytest.mark.parametrize("case", FIXTURES, ids=lambda case: case["id"])
def test_trace_matches_golden_paths_and_coverage(case, monkeypatch):
    adapter = GoldenAdapter(case["histories"])
    monkeypatch.setattr(trace, "get_adapter", lambda _network: adapter)
    result = asyncio.run(trace.trace(case["network"], case["seed"], direction=case.get("direction", "forward"),
                                     max_hops=case["max_hops"], target=case["target"]))
    assert result["target_found"] is case["expected_target_found"]
    assert result["data_coverage"]["status"] == case["expected_coverage"]
    if case["expected_target_found"]:
        assert result["path_to_target"] in case["expected_paths"], case["id"]
        assert len(result["path_to_target"]) - 1 == case["expected_hops"], case["id"]
        assert all(edge["source"] == "SYNTHETIC TEST FIXTURE" for edge in result["edges"])
        assert all(edge["direction"] == ("backward" if case.get("direction") == "backward" else "forward")
                   for edge in result["edges"])
    else:
        assert case["expected_hops"] is None
        assert result["path_to_target"] is None
