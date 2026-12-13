"""Evidence-gap next-step suggestions are deterministic and never claim facts."""
from app.intel import assistant
from tests.test_assistant import FRIEND, ME, tx


def _by_id(items):
    return {item["id"]: item for item in items}


def test_partial_history_next_step_links_to_the_specific_coverage_gap():
    result = assistant.analyse(
        [tx("partial-1", FRIEND, ME, "1")],
        ME,
        "ethereum",
        coverage={"complete_history": False, "more_available": True, "next_cursor": "secret-cursor"},
    )

    gaps = _by_id(result["evidence_gaps"])
    steps = _by_id(result["next_steps"])
    assert "history_coverage_incomplete" in gaps
    assert steps["retrieve_remaining_history"]["evidence_gap_ids"] == ["history_coverage_incomplete"]
    assert "remaining address-history pages" in gaps["history_coverage_incomplete"]["missing"].lower()
    assert "secret-cursor" not in str(result["next_steps"])


def test_provider_failure_suggests_retry_without_treating_it_as_clean():
    result = assistant.analyse(
        [],
        ME,
        "ethereum",
        coverage={"history_error": "private provider error detail"},
        retrieved_at="2026-12-13T00:00:00Z",
    )

    gaps = _by_id(result["evidence_gaps"])
    steps = _by_id(result["next_steps"])
    assert result["status"] == "provider_failure"
    assert "not a clean result" in result["status_note"]
    assert "history_retrieval_error" in gaps
    assert steps["retry_history_with_configured_source"]["evidence_gap_ids"] == ["history_retrieval_error"]
    assert "private provider error detail" not in str(result["next_steps"])


def test_empty_successful_history_requests_scope_verification():
    result = assistant.analyse([], ME, "ethereum", coverage={"complete_history": True})
    gaps = _by_id(result["evidence_gaps"])
    steps = _by_id(result["next_steps"])

    assert result["status"] == "no_evidence"
    assert "no_transfer_records" in gaps
    assert steps["verify_empty_history_scope"]["evidence_gap_ids"] == ["no_transfer_records"]
    assert "does not establish" in gaps["no_transfer_records"]["observed"]


def test_unverified_history_and_small_sample_have_independent_linked_steps():
    result = assistant.analyse(
        [tx("small-1", FRIEND, ME, "1")],
        ME,
        "ethereum",
        coverage={},
    )
    gaps = _by_id(result["evidence_gaps"])
    steps = _by_id(result["next_steps"])

    assert {"history_coverage_unverified", "limited_transfer_sample"} <= set(gaps)
    assert steps["verify_history_boundary"]["evidence_gap_ids"] == ["history_coverage_unverified"]
    assert steps["broaden_transfer_sample"]["evidence_gap_ids"] == ["limited_transfer_sample"]


def test_complete_history_with_sufficient_sample_needs_no_extra_steps():
    transfers = [tx(f"complete-{i}", FRIEND, ME, "1") for i in range(10)]
    result = assistant.analyse(transfers, ME, "ethereum", coverage={"complete_history": True})

    assert result["evidence_gaps"] == []
    assert result["next_steps"] == []
