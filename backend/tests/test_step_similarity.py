"""S3.18: the same steps in the same order, and what a path through a trace really shows. TEST FIXTURE data only."""
from datetime import datetime, timedelta, timezone

import pytest

from app.intel import step_similarity as ss
from app.intel.path_confidence import annotate, uncertainty
from app.intel.reports import _confidence_text
from test_path_confidence import move, traced

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
PATTERN = [("in", "USDT", 1000), ("out", "TRX", 20), ("out", "USDT", 90), ("in", "TRX", 3), ("out", "USDT", 800), ("in", "USDC", 5), ("out", "TRX", 400)]


def wallet(plan, start=0, gap=30, scale=1, name="a"):
    return [{"direction": d, "asset": a, "contract": None, "amount": str(n * scale), "timestamp": (T0 + timedelta(minutes=start + i * gap)).isoformat(), "tx_hash": f"{name}{i}"} for i, (d, a, n) in enumerate(plan)]


def test_the_same_order_is_found_and_explained():
    d = ss.compare(wallet(PATTERN), wallet([("in", "ETH", 1)] * 3 + PATTERN, start=9000, scale=1.2, name="b"))
    assert d["state"] == "similar order" and d["matched"] == 7 and d["kinds"] >= 5 and d["by_chance"] < 7 and d["skipped"] == [0, 0]
    first = d["stretch"][0]
    assert [w["tx_hash"] for w in first["wallets"]] == ["a0", "b3"] and first["wait"] == [None, "up to an hour"]
    assert "not proof of common control" in d["statement"]
    assert d == ss.compare(wallet(PATTERN), wallet([("in", "ETH", 1)] * 3 + PATTERN, start=9000, scale=1.2, name="b")), "the answer can be repeated"


def test_an_extra_step_between_does_not_hide_the_stretch():
    plan = PATTERN[:3] + [("in", "ETH", 1)] + PATTERN[3:]
    d = ss.compare(wallet(PATTERN), wallet(plan))
    assert d["matched"] == 7 and d["skipped"] == [0, 1]


@pytest.mark.parametrize("other, state", [
    (wallet(PATTERN[::-1]), "no similar order"), (wallet(PATTERN, scale=100), "no similar order"), (wallet(PATTERN, gap=60 * 24 * 3), "no similar order"),  # other order, size, waits
    (wallet([("in" if d == "out" else "out", a, n) for d, a, n in PATTERN]), "no similar order"), (wallet(PATTERN[:4]), "too few steps"), ([], "too few steps")])
def test_other_steps_are_not_similar(other, state):
    assert ss.compare(wallet(PATTERN), other)["state"] == state


def test_one_repeated_step_is_no_pattern():
    d = ss.compare(wallet([("in", "USDT", 100)] * 30), wallet([("in", "USDT", 100)] * 30))
    assert d["state"] == "no similar order" and "Repeating one kind" in d["statement"]


def test_steps_that_shuffling_matches_as_well_say_nothing():
    plan = [("in", "USDT", 100), ("out", "USDT", 100), ("in", "TRX", 1)] * 12  # three kinds in every possible order somewhere
    mixed = wallet([p for i in range(12) for p in (plan[0], plan[1], plan[2])], name="m")
    d = ss.compare(wallet(plan[:6]), mixed)
    assert d["state"] in ("no similar order", "similar order") and (d["by_chance"] is None or (d["state"] == "similar order") == (d["matched"] > d["by_chance"]))


def test_steps_without_time_or_amount_do_not_count():
    rows = wallet(PATTERN)
    rows[0]["timestamp"], rows[1]["amount"], rows[2]["amount"], rows[3]["amount"] = None, None, "0", "NaN"
    assert len(ss.steps(rows)) == 3


# ---------------------------------------------------------------- a path
def shows(trace, path=("S", "A", "B"), flow="from_seed"):
    return uncertainty(trace, list(path), flow)


def test_each_step_says_what_is_certain_and_what_is_only_a_bound():
    d = shows(traced(move("S", "A", 1, "10"), move("X", "A", 2, "50"), move("A", "B", 3, "40"), move("A", "B", 4, "5")))
    assert [(leg["certain"], leg["transfers"], leg["at_most"], leg["mixed"]) for leg in d["legs"]] == [(["10 ETH"], 1, ["10 ETH"], False), (["45 ETH"], 2, ["10 ETH"], True)]
    assert d["statement"].startswith("In the recorded transfers at most 10 ETH can have gone the whole way") and "not an amount that is shown to have arrived" in d["statement"] and "cannot be told apart" in d["statement"]


@pytest.mark.parametrize("trace, words", [
    (traced(move("S", "A", 1)), "nothing can be said about the whole way"),
    (traced(move("S", "A", 5), move("A", "B", 1)), "do not allow the same money"),
    (traced(move("S", "A", 1), move("A", "B", 2, asset="USDT")), "The asset changes on the way"),
    (traced(move("S", "A", 1), move("A", "B", 2), history_coverage="PARTIAL"), "1 wallet(s) between were not read whole"),
    (traced(move("S", "A", 1), move("A", "B", 2), labels=[{"category": "exchange"}]), "money of many people is pooled")])
def test_the_whole_path_has_one_honest_statement(trace, words):
    assert words in shows(trace)["statement"]


def test_unknown_amounts_failed_transfers_and_filters_are_named():
    d = shows(traced(move("S", "A", 1, None), move("A", "B", 2, status="failed"), direction="out"))
    assert d["legs"][0]["unread"] == ["1 transfer(s) have no amount."] and d["legs"][0]["certain"] == [] and d["legs"][1]["transfers"] == 0 and "one way" in d["legs"][1]["unread"][0]


def test_no_statement_contains_a_probability():
    for trace in (traced(move("S", "A", 1), move("A", "B", 2)), traced(move("S", "A", 1))):
        assert not any(word in shows(trace)["statement"].lower() for word in ("%", "likely", "probab", "chance"))


def test_it_reaches_the_trace_and_the_report():
    trace = {**traced(move("B", "A", 1), move("A", "S", 2)), "exposures": [{"path": ["S", "A", "B"]}], "path_to_target": ["S", "A"]}
    annotate(trace)
    c = trace["exposures"][0]["confidence"]
    assert c["flow"] == "to_seed" and [(leg["from"], leg["to"]) for leg in c["uncertainty"]["legs"]] == [("B", "A"), ("A", "S")]
    assert c["uncertainty"]["statement"] in _confidence_text(c) and trace["target_confidence"]["uncertainty"]["legs"]
