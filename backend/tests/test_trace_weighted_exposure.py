import pytest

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
        "asset": "BTC", "amount": "8", "seed_outgoing_sample": "10", "at_most_from_seed": "8",
        "value_weight_pct": 80.0, "weighted_score": 80.0, "tx_hashes": ["indirect-tx"],
        "seed_tx_hashes": ["seed-tx"], "path_tx_hashes": ["seed-tx", "indirect-tx"], "time_order_checked": False,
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


@pytest.mark.parametrize("change", [
    {"contract": "IssuerA"}, {"token_id": "1"}, {"kind": "token"}, {"kind": "nft"},
    {"status": "reverted"}, {"status": "pending"}, {"block_unconfirmed": True},
    {"flags": ["zero_value"]}, {"tx_hash": ""}, {"amount": "1e99999"},
])
def test_terminal_comparison_rejects_unrelated_instruments_and_missing_settlement(change):
    t = trace_fixture()
    t["edges"][1].update(change)
    assert risk.summarize_trace_exposure(t)["value_weighted_score"] is None


@pytest.mark.parametrize("bad", [
    {"token_id": False}, {"token_id": -1}, {"token_id": "-1"}, {"token_id": 1.2}, {"token_id": " "},
    {"flags": "zero_value"}, {"flags": [{}]}, {"contract": ["Issuer"]}, {"timestamp": "unknown"},
])
def test_matching_malformed_metadata_is_not_evidence_of_an_instrument(bad):
    t = trace_fixture()
    for row in t["edges"]:
        row.update(kind="token", contract="Issuer")
        row.update(bad)
    assert risk.summarize_trace_exposure(t)["value_weighted_score"] is None


def test_exposure_never_borrows_a_denominator_from_a_different_contract_or_nft():
    t = trace_fixture()
    c = "0x" + "aB" * 20
    for i, row in enumerate(t["edges"]):
        row.update(kind="nft", contract=c if i else c.lower(), token_id=0, asset="ART")
    first, last = t["edges"]
    t["edges"].extend([dict(first, token_id="1", amount="250"), dict(first, tx_hash="other", to="z", amount="10"),
                       dict(last), dict(last, token_id="2", amount="100"), dict(last, status="failed", amount="90")])
    out = risk.summarize_trace_exposure(t)
    assert out["value_weighted_score"] == 40
    a, b = out["findings"][0]["value_by_asset"]
    assert a["token_id"] == "0" and a["contract"] == c.lower() and a["amount"] == "8"
    assert a["seed_outgoing_sample"] == "20" and a["seed_tx_hashes"] == ["other", "seed-tx"]
    assert b["token_id"] == "2" and b["seed_outgoing_sample"] is None and b["weighted_score"] is None
    assert b["unweighted_reason"]
    for row in t["edges"]:
        row["contract"] = "IssuerA" if row["from"] == "seed" else "Issuera"
    assert risk.summarize_trace_exposure(t)["value_weighted_score"] is None


def test_exposure_requires_a_directed_witness_at_every_hop_even_with_an_unrelated_seed_payment():
    t = trace_fixture()
    t["edges"][0]["to"] = "different"
    target = t["exposures"][0]
    target.update(path=["seed", "first", "middle", "indirect"], hop=3)
    t["max_hops"] = 3
    t["edges"].append({"from": "seed", "to": "first", "asset": "BTC", "amount": "10", "tx_hash": "tx1"})
    row = {"from": "first", "to": "middle", "asset": "BTC", "amount": "10", "tx_hash": "tx2"}
    for bad in [dict(row, asset="ETH"), dict(row, status="pending"), dict(row, **{"from": "middle", "to": "first"})]:
        out = risk.summarize_trace_exposure({**t, "edges": t["edges"] + [bad]})
        assert out["value_weighted_score"] is None
        assert out["findings"][0]["value_by_asset"][0]["unweighted_reason"]
    t["edges"].append(row)
    out = risk.summarize_trace_exposure(t)
    assert out["value_weighted_score"] == 40
    assert out["findings"][0]["value_by_asset"][0]["path_tx_hashes"] == ["tx1", "tx2", "indirect-tx"]
    target["path"][0] = "not-the-seed"
    assert risk.summarize_trace_exposure(t)["value_weighted_score"] is None


def test_an_ordinary_shared_exchange_does_not_connect_unrelated_customers():
    t = trace_fixture()
    t["nodes"].append({"address": "middle", "labels": [{"category": "exchange", "classification": "INDEPENDENTLY VERIFIED"}]})
    out = risk.summarize_trace_exposure(t)
    assert out["value_weighted_score"] is None
    value = out["findings"][0]["value_by_asset"][0]
    assert value["amount"] == "8" and value["weighted_score"] is None
    assert "service" in value["unweighted_reason"]


def test_trace_weights_reject_reversed_time_and_preserve_decimal_units():
    t = trace_fixture()
    t["edges"][0].update(timestamp="2026-01-02T00:00:00Z", amount="1000000000000000000000000000000.09")
    t["edges"][1].update(timestamp="2026-01-02T03:00:00+05:30")
    assert risk.summarize_trace_exposure(t)["value_weighted_score"] is None
    t["edges"].append(dict(t["edges"][1], tx_hash="later", timestamp="2026-01-02T03:00:00Z", amount="9"))
    out = risk.summarize_trace_exposure(t)
    value = out["findings"][0]["value_by_asset"][0]
    assert value["seed_outgoing_sample"] == t["edges"][0]["amount"]
    assert value["amount"] == "9" and value["tx_hashes"] == ["later"] and value["time_order_checked"]
    assert value["path_tx_hashes"] == ["seed-tx", "later"]


def test_pdf_carries_long_evidence_lists_in_full_and_labels_service_gaps():
    from app.intel.reports import _trace_sample_rows, build_pdf

    t = trace_fixture()
    t["nodes"].append({"address": "middle", "labels": [{"category": "custodian", "classification": "OFFICIALLY CONFIRMED"}]})
    for edge in t["edges"]:
        edge.update(kind="nft", contract="IssuerA", token_id=0)
    t["edges"].extend(dict(t["edges"][0], tx_hash=f"{i:064x}") for i in range(150))
    summary = risk.summarize_trace_exposure(t)
    rows = list(_trace_sample_rows(summary["findings"][0]))
    text = " ".join(detail for _, detail in rows)
    assert "IssuerA" in text and "#0" in text and "service" in text and "unweighted" in text
    assert all(f"{i:064x}" in text for i in range(150))
    pdf, meta = build_pdf({"address": "seed", "trace_exposure": summary})
    assert pdf.startswith(b"%PDF") and len(meta["evidence_sha256"]) == 64


def test_the_largest_supported_value_is_among_the_ten_displayed_risk_findings():
    t = trace_fixture()
    t["edges"][1]["amount"] = "0.01"
    for i in range(12):
        address = f"other-{i}"
        t["edges"].append(dict(t["edges"][1], to=address, tx_hash=f"tx-{i}", amount="9" if i == 11 else "1"))
        t["exposures"].append(dict(t["exposures"][0], address=address, path=["seed", "middle", address]))
    summary = risk.summarize_trace_exposure(t)
    assert summary["value_weighted_score"] == 90
    assert summary["findings"][0]["address"] == "other-11"
    assert summary["findings"][0]["value_by_asset"][0]["path_tx_hashes"] == ["seed-tx", "tx-11"]


def test_a_wallet_on_the_way_does_not_lend_its_own_money_to_the_exposure():
    """R02-03: the middle wallet sent 500 of its own money; only the 1 that came from the start wallet can be part of it."""
    t = trace_fixture()
    t["edges"] = [{"from": "seed", "to": "middle", "asset": "BTC", "amount": "1", "tx_hash": "a", "timestamp": "2026-01-02T00:00:00Z"},
                  {"from": "seed", "to": "elsewhere", "asset": "BTC", "amount": "99", "tx_hash": "b", "timestamp": "2026-01-02T00:00:00Z"},
                  {"from": "middle", "to": "indirect", "asset": "BTC", "amount": "500", "tx_hash": "c", "timestamp": "2026-01-03T00:00:00Z"}]
    value = risk.summarize_trace_exposure(t)["findings"][0]["value_by_asset"][0]
    assert (value["amount"], value["at_most_from_seed"], value["value_weight_pct"], value["weighted_score"]) == ("500", "1", 1.0, 1.0)


def test_only_payments_that_can_follow_each_other_count_towards_the_most():
    t = trace_fixture()
    row = {"asset": "BTC", "from": "seed", "to": "middle"}
    t["edges"] = [{**row, "amount": "4", "tx_hash": "a", "timestamp": "2026-01-02T00:00:00Z"}, {**row, "amount": "6", "tx_hash": "late", "timestamp": "2026-01-09T00:00:00Z"},
                  {"from": "middle", "to": "indirect", "asset": "BTC", "amount": "10", "tx_hash": "c", "timestamp": "2026-01-03T00:00:00Z"}]
    assert risk.summarize_trace_exposure(t)["findings"][0]["value_by_asset"][0]["at_most_from_seed"] == "4"


def test_a_connection_without_a_chain_of_payments_is_no_exposure():
    t = trace_fixture()
    t["exposures"][0].update(exposure="Connection only", connection_note="why")
    out = risk.summarize_trace_exposure(t)
    assert out["findings"] == [] and out["value_weighted_score"] is None and out["connections_not_counted"] == [{"address": "indirect", "reason": "why"}]
    assert "1 flagged wallet(s) are connected" in out["note"]
