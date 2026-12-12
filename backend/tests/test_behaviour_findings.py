"""Transaction-linked behavioural finding contract tests using synthetic fixtures."""
from app.intel.behaviour import analyse


def _transfer(tx_hash, direction, amount, timestamp, from_address, to_address):
    return {
        "network": "bitcoin",
        "tx_hash": tx_hash,
        "direction": direction,
        "amount": str(amount),
        "asset": "BTC",
        "timestamp": timestamp,
        "from_address": from_address,
        "to_address": to_address,
    }


def test_triggered_splitting_finding_links_transaction_and_states_limits():
    rows = [
        _transfer("fanout-tx", "out", 1, "2026-01-01T00:00:00+00:00", "root", f"recipient-{n}")
        for n in range(5)
    ]

    result = analyse(rows, "root", family="EVM")

    assert result["triggered"] == ["splitting"]
    finding = result["findings"][0]
    assert finding["type"] == "behavior_pattern"
    assert finding["id"] == "splitting"
    assert finding["transactions"] == [{"tx_hash": "fanout-tx"}]
    assert finding["transactions_truncated"] is False
    assert finding["confidence"] == "not_assessed"
    assert finding["coverage"] == "retrieved dated transfer sample only"
    assert "Not evidence of wrongdoing" in finding["limitations"]


def test_rapid_split_and_combination_findings_link_all_sampled_transaction_hashes():
    rows = [
        _transfer("in-1", "in", 1, "2026-01-01T00:00:00+00:00", "sender-1", "root"),
        _transfer("in-2", "in", 2, "2026-01-01T00:05:00+00:00", "sender-2", "root"),
        _transfer("out-1", "out", 1, "2026-01-01T00:10:00+00:00", "root", "recipient-1"),
        _transfer("out-2", "out", 2, "2026-01-01T00:15:00+00:00", "root", "recipient-2"),
        _transfer("out-3", "out", "0.1", "2026-01-01T00:20:00+00:00", "root", "recipient-3"),
        _transfer("out-4", "out", "0.1", "2026-01-01T00:25:00+00:00", "root", "recipient-4"),
        _transfer("out-5", "out", "0.1", "2026-01-01T00:30:00+00:00", "root", "recipient-5"),
    ]

    result = analyse(rows, "root", family="EVM")

    findings = {finding["id"]: finding for finding in result["findings"]}
    assert {"rapid_movement", "splitting", "possible_layering"} <= set(findings)
    expected_by_finding = {
        "rapid_movement": {"in-1", "in-2", "out-1", "out-2"},
        "splitting": {"in-1", "in-2", "out-1", "out-2", "out-3", "out-4", "out-5"},
        "possible_layering": {"in-1", "in-2", "out-1", "out-2", "out-3", "out-4", "out-5"},
    }
    for finding_id, expected in expected_by_finding.items():
        hashes = {tx["tx_hash"] for tx in findings[finding_id]["transactions"]}
        assert expected <= hashes
        assert findings[finding_id]["transactions_truncated"] is False
        assert findings[finding_id]["confidence"] == "not_assessed"
        assert "Not evidence of wrongdoing" in findings[finding_id]["limitations"]


def test_empty_sample_has_no_pattern_findings():
    result = analyse([], "root")

    assert result["triggered"] == []
    assert result["findings"] == []
