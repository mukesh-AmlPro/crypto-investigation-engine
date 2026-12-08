import pytest

from scripts.network_matrix import pagination_sample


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
