import pytest

from scripts.network_matrix import classify, history_sample, pagination_sample


def page(items, cursor=None):
    return {"items": items, "next_cursor": cursor}


TRANSFER = {"network": "ethereum", "tx_hash": "sample", "amount": "1", "asset": "ETH"}


@pytest.mark.parametrize(("first", "second", "expected"), [
    (page([TRANSFER], "next"), page([TRANSFER]), "partial: overlapping transfer evidence"),
    (page([TRANSFER], "next"), page([{**TRANSFER, "amount": "2"}]), "ok"),
    (page([{**TRANSFER, "log_index": 0}], "next"), page([{**TRANSFER, "log_index": 1}]), "ok"),
    (page([TRANSFER], "next"), page([{**TRANSFER, "amount": "2"}], "next"), "partial: cursor did not advance"),
    (page([], "next"), page([TRANSFER]), "unverified: both pages need transfer samples"),
    (page([TRANSFER], "next"), page([]), "unverified: both pages need transfer samples"),
    (page([TRANSFER], "next"), page([{"amount": "2"}]), "unverified: a sample lacks a transaction identifier"),
])
def test_pagination_sample(first, second, expected):
    status, detail = pagination_sample(first, second)
    assert status == expected
    assert f"page 2: {len(second['items'])} transfers" in detail


@pytest.mark.parametrize(("sample", "expected"), [
    ({"items": []}, "unverified: no transfers in sample"),
    ({"items": [{"asset": "ETH"}]}, "partial: sample includes transfers without transaction identifiers"),
    ({"items": [TRANSFER]}, "partial: sample has no source provenance"),
    ({"items": [TRANSFER], "source": "Fixture", "retrieved_at": "2026-12-08T00:00:00Z", "partial_source": True},
     "partial: transfers observed through a limited history source"),
    ({"items": [TRANSFER], "source": "Fixture", "retrieved_at": "2026-12-08T00:00:00Z"}, "ok"),
])
def test_history_sample_separates_transfer_evidence_from_reachability(sample, expected):
    checks = dict.fromkeys(("status", "balance", "history", "transaction"), "ok")
    checks["history_sample"] = history_sample(sample)
    assert checks["history_sample"] == expected
    assert classify("ethereum", checks) == "LIVE"
