from app.intel import risk
from app.intel.reports import _format_trace_sample_value


def trace_fixture():
    return {
        "seed": "seed",
        "source": "SYNTHETIC TEST FIXTURE",
        "max_hops": 2,
        "data_coverage": {"status": "PARTIAL", "successful_history_requests": 2},
        "nodes": [{"address": "indirect", "labels": []}],
        "edges": [
            {"from": "seed", "to": "middle", "asset": "BTC", "amount": "10", "tx_hash": "seed-tx"},
            {"from": "middle", "to": "indirect", "asset": "BTC", "amount": "8", "tx_hash": "indirect-tx"},
        ],
        "exposures": [{
            "address": "indirect", "hop": 2, "exposure": "Indirect exposure",
            "sanctions": "Confirmed sanctions address match", "labels": [],
            "path": ["seed", "middle", "indirect"],
        }],
    }


def test_trace_exposure_is_value_weighted_per_asset_with_evidence():
    summary = risk.summarize_trace_exposure(trace_fixture())
    assert summary["status"] == "PARTIAL"
    assert summary["value_weighted_score"] == 80
    finding = summary["findings"][0]
    assert finding["hop"] == 2
    assert finding["value_by_asset"] == [{
        "asset": "BTC", "amount": "8", "seed_outgoing_sample": "10",
        "value_weight_pct": 80.0, "weighted_score": 80.0, "tx_hashes": ["indirect-tx"],
    }]
    assert "not ownership" in summary["note"]


def test_trace_risk_factor_keeps_direct_exposure_and_adds_indirect_evidence():
    summary = risk.summarize_trace_exposure(trace_fixture())
    result = risk.wallet_risk(
        sanctions={"classification": "No match found", "dataset_available": True},
        exposure={"direct_sanctioned": [], "direct_high_risk": []},
        behaviour=None, labels=[], counterparty_labels={}, coverage={"transfers": 1, "complete_history": False},
        counterparties=[], last_seen=None, trace_exposure=summary,
    )
    factor = next(f for f in result["factors"] if f["factor"] == "exposure")
    assert factor["score"] == 80
    assert factor["evidence"][0]["path"] == ["seed", "middle", "indirect"]
    assert "PARTIAL" in factor["explanation"]

    direct = risk.wallet_risk(
        sanctions={"classification": "No match found", "dataset_available": True},
        exposure={"direct_sanctioned": [{"address": "direct"}], "direct_high_risk": []},
        behaviour=None, labels=[], counterparty_labels={}, coverage={"transfers": 1, "complete_history": False},
        counterparties=[], last_seen=None, trace_exposure=summary,
    )
    direct_factor = next(f for f in direct["factors"] if f["factor"] == "exposure")
    assert direct_factor["score"] == 100


def test_trace_without_amounts_remains_unweighted_and_missing_history_is_not_low_evidence():
    trace = trace_fixture()
    trace["edges"][1]["amount"] = "invalid"
    summary = risk.summarize_trace_exposure(trace)
    assert summary["findings"]
    assert summary["value_weighted_score"] is None
    assert summary["findings"][0]["value_by_asset"] == []
    assert risk.summarize_trace_exposure(None) is None

def test_wallet_profile_trace_option_attaches_risk_evidence():
    from app.intel.routes import _apply_trace_exposure

    profile = {
        "network": "bitcoin", "address": "seed", "sanctions": {"classification": "No match found", "dataset_available": True},
        "exposure": {"direct_sanctioned": [], "direct_high_risk": [],
                     "classification": "No direct exposure found in sample", "indirect": "Run a fund-flow trace."},
        "behaviour": None, "labels": [], "counterparties": [],
        "coverage": {"transfers": 1, "complete_history": False}, "last_seen_in_sample": None,
    }
    result = _apply_trace_exposure(profile, trace_fixture())
    assert result["exposure"]["classification"] == "Indirect exposure in retrieved trace sample"
    assert result["trace_exposure"]["findings"][0]["address"] == "indirect"
    factor = next(f for f in result["risk"]["factors"] if f["factor"] == "exposure")
    assert factor["score"] == 80



def test_report_labels_terminal_sample_denominator_and_unweighted_fallback():
    assert _format_trace_sample_value({
        "amount": "8", "asset": "BTC", "seed_outgoing_sample": "10", "value_weight_pct": 80.0
    }) == "8 BTC terminal-transfer sample / 10 BTC seed outgoing sample (80.0% per-asset sample weight)"
    assert _format_trace_sample_value({
        "amount": "8", "asset": "BTC", "seed_outgoing_sample": "10", "value_weight_pct": None
    }) == "8 BTC terminal-transfer sample / 10 BTC seed outgoing sample (unweighted)"
    assert _format_trace_sample_value({
        "amount": "8", "asset": "BTC", "seed_outgoing_sample": None, "value_weight_pct": None
    }) == "8 BTC terminal-transfer sample / seed outgoing sample unavailable (unweighted)"
