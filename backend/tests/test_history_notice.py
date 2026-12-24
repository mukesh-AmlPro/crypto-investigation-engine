"""S7.15.08 new-wallet uncertainty: a notice beside the score, never a change to it."""
from datetime import datetime, timedelta, timezone

import pytest

from app.intel.history_notice import assess

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


def ago(days):
    return (NOW - timedelta(days=days)).isoformat()


def level(transfers, first, last, complete):
    r = assess(transfers=transfers, first_seen=first, last_seen=last, complete_history=complete, now=NOW)
    return r and r["level"]


@pytest.mark.parametrize("args,expected", [
    ((40, ago(400), ago(1), True), None), ((40, ago(30), ago(1), True), None), ((40, ago(29), ago(1), True), "new_or_little_used"),
    ((4, ago(900), ago(800), True), "new_or_little_used"), ((3, None, None, True), "new_or_little_used"), ((0, None, None, True), "unused"),
    ((0, None, None, False), "no_history"), ((0, None, None, None), "no_history"),
    ((100, ago(5), ago(0), False), "age_unknown"), ((100, ago(5), ago(0), None), "age_unknown"), ((3, ago(500), ago(0), False), "age_unknown"),
    ((50, None, None, False), "age_unknown"), ((100, ago(200), ago(0), False), None), ((100, "not a date", ago(0), False), "age_unknown")])
def test_levels(args, expected):
    assert level(*args) == expected


def test_a_partly_read_wallet_is_never_called_new():
    text = assess(transfers=100, first_seen=ago(2), last_seen=ago(1), complete_history=False, now=NOW)["text"]
    assert "age is unknown" in text and "older history may exist" in text and "first" not in text


def test_wording_is_grammatical_and_does_not_reassure():
    r = assess(transfers=1, first_seen=ago(1), last_seen=ago(1), complete_history=True, now=NOW)
    assert r["text"] == "The full history is only 1 transfer, the first 1 day ago. A low score here means little is known, not that the wallet is safe."
