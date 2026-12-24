"""Path confidence is the weakest link of a path, read only from facts already in the trace (S3.11.02)."""
import pytest

from app.intel.path_confidence import annotate, assess
from app.intel.reports import _confidence_text


def move(a, b, minute, amount="10", asset="ETH", **extra):
    return {"from": a, "to": b, "tx_hash": f"tx-{a}-{b}-{minute}", "amount": amount, "asset": asset,
            "timestamp": f"2026-01-01T00:{minute:02d}:00Z", **extra}


def traced(*edges, direction="both", filters=None, **wallet):
    nodes = [{"address": "S"}, {"address": "A", "history_coverage": "COMPLETE", "labels": [], **wallet}, {"address": "B"}]
    return {"direction": direction, "filters": filters or {}, "nodes": nodes, "edges": list(edges)}


def level(trace, path=("S", "A", "B")):
    return assess(trace, list(path))["level"]


def text(result):
    return " ".join(reason for hop in result["hops"] for reason in hop["reasons"])


def test_direct_and_two_step_paths_can_be_high():
    assert level(traced(move("S", "A", 1)), ("S", "A")) == "High"
    result = assess(traced(move("S", "A", 1), move("A", "B", 2, "9")), ["S", "A", "B"])
    assert result["level"] == "High" and result["flow"] == "from_seed"
    assert [hop["level"] for hop in result["hops"]] == ["High", "High"]


def test_money_toward_the_seed_is_read_in_its_own_direction():
    result = assess(traced(move("B", "A", 1), move("A", "S", 2)), ["S", "A", "B"])
    assert result["level"] == "High" and result["flow"] == "to_seed" and result["hops"][0]["from"] == "B"


@pytest.mark.parametrize("edges, expected, words", [
    ((move("S", "A", 5), move("A", "B", 2)), "Not established", "Impossible order"),
    ((move("S", "A", 1), move("A", "B", 2, asset="USDT")), "Not established", "asset changes"),
    ((move("S", "A", 1), move("A", "B", 2, contract="0xfake")), "Not established", "asset changes"),
    ((move("S", "A", 1), move("B", "A", 2)), "Not established", "one way"),
    ((move("S", "A", 1),), "Not established", "No transfer is recorded"),
    ((move("S", "A", 1), move("A", "B", 2, tx_hash=None)), "Not established", "No transaction hash"),
    ((move("S", "A", 1), move("A", "B", 2, status="pending")), "Not established", "not settled"),
    ((move("S", "A", 1), move("A", "B", 2, "11")), "Low", "More was sent on"),
    ((move("S", "A", 1), move("A", "B", 2, amount=None)), "Low", "amount is missing"),
    ((move("S", "A", 1), move("A", "B", 2, timestamp=None)), "Not established", "time is missing"),
    ((move("S", "A", 1), move("A", "B", 1)), "Medium", "Same time"),
    ((move("S", "A", 1), move("S", "A", 2), move("A", "B", 3)), "Medium", "Other money"),
])
def test_the_weakest_link_sets_the_level(edges, expected, words):
    result = assess(traced(*edges), ["S", "A", "B"])
    assert result["level"] == expected and words in text(result)


@pytest.mark.parametrize("category", ["exchange", "mixer", "bridge"])
def test_a_pooled_service_in_the_middle_breaks_continuity_but_not_as_the_end(category):
    labels = [{"category": category, "label": "Service"}]
    edges = (move("S", "A", 1), move("A", "B", 2))
    result = assess(traced(*edges, labels=labels), ["S", "A", "B"])
    assert result["level"] == "Not established" and "pooled" in text(result)
    assert level(traced(*edges, labels=labels), ("S", "A")) == "High"


@pytest.mark.parametrize("wallet, expected", [
    ({"history_coverage": "PARTIAL"}, "Medium"), ({"history_coverage": "UNKNOWN"}, "Medium"),
    ({"history_coverage": None}, "Medium"), ({"history_coverage": "PARTIAL", "error": "timeout"}, "Low"),
    ({"history_coverage": "ERROR"}, "Low"),
])
def test_partial_or_failed_history_of_the_middle_wallet_lowers_the_level(wallet, expected):
    assert level(traced(move("S", "A", 1), move("A", "B", 2), **wallet)) == expected


def test_one_way_or_filtered_traces_cannot_rule_out_other_money():
    edges = (move("S", "A", 1), move("A", "B", 2))
    assert level(traced(*edges, direction="forward")) == "Medium"
    assert level(traced(*edges, filters={"min_amount": "1"})) == "Medium"


def test_missing_data_never_raises_a_level():
    order = ["Not established", "Low", "Medium", "High"]
    for base in ((move("S", "A", 1), move("A", "B", 2)), (move("S", "A", 5), move("A", "B", 2))):
        for i in range(2):
            for field in ("tx_hash", "amount", "asset", "timestamp"):
                edges = [dict(e) for e in base]
                edges[i][field] = None
                assert order.index(level(traced(*edges))) <= order.index(level(traced(*base))), (i, field)


def test_an_undated_middle_transfer_does_not_hide_a_broken_order():
    trace = traced(move("S", "A", 9), move("A", "B", 1, timestamp=None), move("B", "C", 2))
    trace["nodes"][2]["history_coverage"] = "COMPLETE"
    assert level(trace, ("S", "A", "B", "C")) == "Not established"


def test_the_best_supported_transfer_of_a_step_is_used_and_named():
    result = assess(traced(move("S", "A", 5), move("A", "B", 1), move("A", "B", 6)), ["S", "A", "B"])
    assert result["level"] == "High" and result["hops"][1]["tx_hash"] == "tx-A-B-6"


def test_reasons_never_repeat_text_from_the_chain_or_a_label_name():
    hostile = "<img src=x onerror=alert(1)>"
    labels = [{"category": "mixer", "label": hostile}, {"category": hostile, "label": hostile}]
    result = assess(traced(move("S", "A", 1), move("A", "B", 2, asset=hostile), labels=labels), ["S", "A", "B"])
    assert hostile not in text(result) and hostile not in _confidence_text(result)
    assert _confidence_text(result).startswith("Not established. Transfer 2:")


def test_a_trace_result_carries_confidence_for_exposures_and_target():
    trace = traced(move("S", "A", 1), move("A", "B", 2), direction="forward")
    trace.update(exposures=[{"address": "B", "path": ["S", "A", "B"]}], path_to_target=["S", "A"])
    annotate(trace)
    assert trace["exposures"][0]["confidence"]["level"] == "Medium"
    assert trace["target_confidence"]["level"] == "High" and "weakest link" in trace["path_confidence_rule"]
