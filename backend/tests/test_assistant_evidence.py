"""Evidence-first assistant (#140): every statement maps to evidence records; gaps and failures are explicit.
All transfers here are TEST FIXTURE data."""
from app.intel import assistant
from tests.test_assistant import FRIEND, LOOKALIKE, ME, USDT, tx


def test_every_finding_maps_to_evidence_records_with_provenance():
    rows = [tx("pay", ME, FRIEND, "500", "USDT", "token", USDT), tx("poison", ME, LOOKALIKE, "0", "USDT", "token", USDT)]
    r = assistant.analyse(rows, ME, "ethereum", coverage={"complete_history": False, "sources": ["TEST FIXTURE"]},
                          retrieved_at="2026-12-06T10:00:00+00:00")
    assert r["findings"] and r["status"] == "ok"
    register = {e["id"]: e for e in r["evidence"]}
    for f in r["findings"]:
        assert f["evidence_ids"], f["id"]
        for eid in f["evidence_ids"]:
            e = register[eid]
            assert e["tx_hash"] in f["supporting_transactions"]
            assert e["network"] == "ethereum" and e["source"] == "TEST FIXTURE"
            assert e["retrieved_at"] == "2026-12-06T10:00:00+00:00"
        prov = f["provenance"]
        assert prov["network"] == "ethereum" and prov["sources"] == ["TEST FIXTURE"]
        assert prov["coverage"]["complete_history"] is False and prov["coverage"]["transfers_analysed"] == 2
    assert r["retrieved_at_basis"] == "time the history was retrieved"


def test_rules_engine_is_labelled_as_not_generative_ai():
    r = assistant.analyse([tx("a", FRIEND, ME, "1")], ME, "ethereum")
    assert r["engine"]["type"] == "rules" and r["engine"]["generative_ai"] is False
    assert "No language model" in r["engine"]["description"]
    assert "analysis time" in r["retrieved_at_basis"]  # honest when the caller gives no retrieval time


def test_laundering_combination_now_carries_its_evidence():
    labels = {FRIEND: [{"label": "Exchange X deposit", "category": "exchange"}],
              LOOKALIKE: [{"label": "Mixer Y", "category": "mixer"}]}
    rows = [tx("e", ME, FRIEND, "1"), tx("m", ME, LOOKALIKE, "1")]
    r = assistant.analyse(rows, ME, "ethereum", labels, {}, {"triggered": ["possible_layering"]})
    f = next(f for f in r["findings"] if f["id"] == "possible_laundering_path")
    assert f["evidence"] and set(f["evidence_ids"])


def test_unsupported_claims_are_withheld_not_shown():
    result = {"findings": [{"id": "invented", "title": "Claim without data", "supporting_transactions": ["not-retrieved"]}],
              "finding_count": 1}
    out = assistant.attach_evidence(result, [tx("a", FRIEND, ME, "1")], "ethereum", {}, None)
    assert out["findings"] == [] and out["finding_count"] == 0
    assert out["withheld"][0]["id"] == "invented" and "withheld" in out["withheld"][0]["reason"]


def test_mixed_or_wrong_network_references_withhold_the_entire_claim():
    rows = [tx("a", FRIEND, ME, "1"), {**tx("b", ME, FRIEND, "2"), "network": "polygon"}]
    result = {"findings": [
        {"id": "mixed", "title": "Mixed references", "supporting_transactions": ["a", "not-retrieved"]},
        {"id": "cross-network", "title": "Wrong network", "supporting_transactions": ["a", "b"]},
        {"id": "nested", "title": "Missing grouped reference", "supporting_transactions": ["a"],
         "evidence": [{"txs": ["a", "missing-group-member"]}]},
    ]}
    out = assistant.attach_evidence(result, rows, "ethereum", {}, None)
    assert not out["findings"] and not out["evidence"]
    assert [item["id"] for item in out["withheld"]] == ["mixed", "cross-network", "nested"]


def test_retrieved_grouped_references_get_stable_evidence_ids():
    rows = [tx("a", FRIEND, ME, "1"), tx("b", ME, FRIEND, "2")]
    result = {"findings": [{"id": "group", "title": "Grouped evidence", "supporting_transactions": ["a"],
                            "evidence": [{"txs": ["a", "b"]}]}]}
    out = assistant.attach_evidence(result, rows, "ethereum", {}, "2026-12-06T10:00:00+00:00")
    assert out["findings"][0]["supporting_transactions"] == ["a", "b"]
    assert out["findings"][0]["evidence_ids"] == ["E1", "E2"]
    assert [e["tx_hash"] for e in out["evidence"]] == ["a", "b"]


def test_transaction_explanation_cites_each_returned_provider_record_without_risk_claims():
    result = assistant.explain_transaction({
        "network": "bitcoin", "tx_hash": "fixture-transaction-hash-001", "source": "TEST FIXTURE",
        "retrieved_at": "2026-12-17T00:00:00+00:00", "status": "confirmed", "block": 100,
        "transfers": [{"network": "bitcoin", "tx_hash": "fixture-transaction-hash-001",
                       "from_address": "sender", "to_address": "receiver", "amount": "1.25",
                       "asset": "BTC", "source": "TEST FIXTURE"}],
    })
    assert result["status"] == "ok"
    assert result["evidence"][0]["id"] == "E1"
    assert result["evidence"][1]["id"] == "E2"
    assert result["findings"][0]["evidence_ids"] == ["E1"]
    assert result["findings"][1]["evidence_ids"] == ["E2"]
    assert "1.25 BTC" in result["findings"][1]["statement"]
    assert "risk" not in " ".join(f["statement"].lower() for f in result["findings"])
    assert result["notice"].startswith("Evidence-grounded")


def test_transaction_explanation_discloses_unknown_source_and_bounded_transfer_omission():
    result = assistant.explain_transaction({"network": "bitcoin", "tx_hash": "fixture-hash-002",
                                            "transfers": [{"amount": "1"}, {"amount": "2"}]}, max_transfers=1)
    assert len(result["evidence"]) == 2
    assert any("unknown source" in gap for gap in result["data_gaps"])
    assert any("first 1 of 2" in gap for gap in result["data_gaps"])


def test_transaction_explanation_withholds_when_network_or_hash_is_missing():
    result = assistant.explain_transaction({"source": "TEST FIXTURE", "transfers": [{"amount": "1"}]})
    assert result["status"] == "insufficient_evidence"
    assert result["findings"] == [] and result["evidence"] == []
    assert result["data_gaps"]


def test_selected_path_explanation_links_only_returned_step_edges():
    result = assistant.explain_selected_path({
        "network": "bitcoin", "target": "destination", "target_found": True,
        "path_to_target": ["seed", "middle", "destination"],
        "edges": [{"from": "seed", "to": "middle", "tx_hash": "fixture-tx-001", "amount": "1",
                   "asset": "BTC", "source": "TEST FIXTURE", "block": 5}],
        "data_coverage": {"status": "PARTIAL"}, "summary": {"truncated": False}, "errors": [],
    })
    assert result["status"] == "partial"
    assert result["findings"][0]["evidence_ids"] == ["E1"]
    assert result["evidence"][0]["tx_hash"] == "fixture-tx-001"
    assert result["withheld"][0]["id"] == "path_step_2"
    assert any("coverage is partial" in gap for gap in result["data_gaps"])
    assert "criminality" in result["notice"]


def test_selected_path_explanation_discloses_bounded_miss_without_claiming_no_connection():
    result = assistant.explain_selected_path({"network": "bitcoin", "target": "target", "target_found": False,
                                               "path_to_target": None, "edges": []})
    assert result["status"] == "no_path_found" and result["findings"] == []
    assert "does not establish that no path exists" in result["data_gaps"][0]


def test_selected_path_without_target_is_insufficient_and_empty():
    result = assistant.explain_selected_path({"network": "bitcoin", "target": None})
    assert result["status"] == "insufficient_evidence"
    assert not result["findings"] and not result["evidence"]


def test_missing_evidence_and_provider_failure_are_not_a_clean_result():
    failed = assistant.analyse([], ME, "ethereum", coverage={"history_error": "Etherscan is unreachable"})
    assert failed["status"] == "provider_failure" and failed["findings"] == []
    assert "not a clean result" in failed["status_note"]
    assert failed["coverage"]["history_error"] == "Etherscan is unreachable"
    empty = assistant.analyse([], ME, "ethereum")
    assert empty["status"] == "no_evidence" and empty["evidence"] == []
