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


def test_consolidation_peel_dormancy_frequency_repeated_and_volume_findings_link_evidence():
    scenarios = []

    consolidation = [
        _transfer(f"input-{n}", "in", 1, f"2026-01-01T00:{n:02d}:00+00:00", f"sender-{n}", "root")
        for n in range(5)
    ]
    consolidation.append(_transfer("consolidation-out", "out", 1, "2026-01-01T01:00:00+00:00", "root", "receiver"))
    scenarios.append(("consolidation", consolidation, "EVM",
                      {f"input-{n}" for n in range(5)} | {"consolidation-out"}))

    peel = []
    for n in range(3):
        peel.extend([
            _transfer(f"peel-{n}", "out", "0.05", f"2026-01-02T00:0{n}:00+00:00", "root", f"change-{n}"),
            _transfer(f"peel-{n}", "out", 1, f"2026-01-02T00:0{n}:00+00:00", "root", f"external-{n}"),
        ])
    scenarios.append(("peel_chain_like", peel, "UTXO", {"peel-0", "peel-1", "peel-2"}))

    dormant = [
        _transfer("dormant-prior", "out", 1, "2025-01-01T00:00:00+00:00", "root", "prior"),
        _transfer("dormant-reactivation", "in", 1, "2025-08-01T00:00:00+00:00", "sender", "root"),
    ]
    scenarios.append(("dormant_activation", dormant, "EVM", {"dormant-prior", "dormant-reactivation"}))

    frequency = [
        _transfer(f"frequency-{n}", "in", 1, f"2026-02-01T00:{n:02d}:00+00:00", f"sender-{n}", "root")
        for n in range(20)
    ]
    scenarios.append(("unusual_frequency", frequency, "EVM", {f"frequency-{n}" for n in range(20)}))

    repeated = [
        _transfer(f"repeat-{n}", "out", 1, f"2026-03-0{n + 1}T00:00:00+00:00", "root", "same-counterparty")
        for n in range(5)
    ]
    scenarios.append(("repeated_counterparty", repeated, "EVM", {f"repeat-{n}" for n in range(5)}))

    volume = [
        _transfer(f"ordinary-{n}", "in", 1, f"2026-04-01T00:0{n}:00+00:00", f"sender-{n}", "root")
        for n in range(6)
    ]
    volume.append(_transfer("high-volume", "in", 100, "2026-04-01T00:10:00+00:00", "sender-large", "root"))
    scenarios.append(("high_volume", volume, "EVM", {"high-volume"}))

    for finding_id, rows, family, expected_hashes in scenarios:
        result = analyse(rows, "root", family=family)
        finding = next(item for item in result["findings"] if item["id"] == finding_id)
        observed = {item["tx_hash"] for item in finding["transactions"]}
        assert expected_hashes <= observed
        assert finding["confidence"] == "not_assessed"
        assert "Not evidence of wrongdoing" in finding["limitations"]


def test_missing_transaction_hash_is_not_inferred_and_evidence_cap_is_visible():
    missing_hash_rows = [
        {**_transfer(None, "out", 1, "2026-05-01T00:00:00+00:00", "root", f"recipient-{n}"),
         "tx_hash": None}
        for n in range(5)
    ]
    missing = analyse(missing_hash_rows, "root", family="EVM")
    split_finding = next(item for item in missing["findings"] if item["id"] == "splitting")
    assert split_finding["transactions"] == []

    many_events = [
        _transfer(f"fanout-{event}", "out", 1, "2026-05-02T00:00:00+00:00", "root",
                  f"recipient-{event}-{recipient}")
        for event in range(21)
        for recipient in range(5)
    ]
    capped = analyse(many_events, "root", family="EVM")
    split_finding = next(item for item in capped["findings"] if item["id"] == "splitting")
    assert len(split_finding["transactions"]) == 20
    assert split_finding["transactions_truncated"] is True
