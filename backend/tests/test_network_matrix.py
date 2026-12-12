import pytest

from scripts.network_matrix import classify, history_sample, pagination_sample


def page(items, cursor=None):
    return {
        "items": items,
        "next_cursor": cursor,
        "source": "Fixture",
        "retrieved_at": "2026-12-08T00:00:00Z",
    }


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


def test_pagination_requires_provenance_for_both_pages():
    first = page([TRANSFER], "next")
    second = {"items": [{**TRANSFER, "amount": "2"}], "next_cursor": None}
    status, _ = pagination_sample(first, second)
    assert status == "unverified: a page lacks source provenance"


@pytest.mark.parametrize(("sample", "expected_sample", "expected_status"), [
    ({"items": []}, "unverified: no transfers in sample", "PARTIAL"),
    ({"items": [{"asset": "ETH"}]}, "partial: sample includes transfers without transaction identifiers", "PARTIAL"),
    ({"items": [TRANSFER]}, "partial: sample has no source provenance", "PARTIAL"),
    ({"items": [TRANSFER], "source": "Fixture", "retrieved_at": "2026-12-08T00:00:00Z", "partial_source": True},
     "partial: transfers observed through a limited history source", "PARTIAL"),
    ({"items": [TRANSFER], "source": "Fixture", "retrieved_at": "2026-12-08T00:00:00Z"}, "ok", "LIVE"),
])
def test_live_requires_attributable_sample_evidence(sample, expected_sample, expected_status):
    checks = dict.fromkeys(("status", "balance", "history", "transaction"), "ok")
    checks.update({
        "history_sample": history_sample(sample),
        "pagination": "single page (provider reported no further page)",
    })
    assert checks["history_sample"] == expected_sample
    assert classify("ethereum", checks) == expected_status


@pytest.mark.parametrize("missing_evidence", [
    {"history_sample": "unverified: no transfers in sample"},
    {"balance": "ok (no provenance!)"},
    {"history": "ok (no provenance!)"},
    {"transaction": "ok (no provenance!)"},
    {"pagination": "partial: cursor did not advance"},
])
def test_unverified_or_incomplete_evidence_cannot_be_classified_live(missing_evidence):
    checks = {
        "status": "ok",
        "balance": "ok",
        "history": "ok",
        "transaction": "ok",
        "history_sample": "ok",
        "pagination": "ok",
    }
    checks.update(missing_evidence)
    assert classify("ethereum", checks) == "PARTIAL"
