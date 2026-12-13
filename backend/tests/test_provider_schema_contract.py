"""Regression checks for page-level provider coverage metadata across registered networks."""
import pytest

from app.chains.registry import ALL_NETWORKS, get_adapter
from app.chains.base import history_coverage_confidence


@pytest.mark.parametrize(
    ("complete_history", "cursor", "expected_status", "expected_basis"),
    [
        (True, None, "PROVIDER_REPORTED_COMPLETE", ["provider_complete_history_true"]),
        (False, None, "PARTIAL", ["provider_complete_history_false"]),
        (False, "opaque-cursor", "PARTIAL", ["next_cursor_present", "provider_complete_history_false"]),
        (None, "opaque-cursor", "PARTIAL", ["next_cursor_present"]),
        (None, None, "UNVERIFIED", []),
        (True, "opaque-cursor", "CONFLICTING_METADATA",
         ["next_cursor_present", "provider_complete_history_true"]),
    ],
)
def test_history_coverage_contract_distinguishes_provider_evidence(
    complete_history, cursor, expected_status, expected_basis
):
    result = history_coverage_confidence(complete_history, cursor)

    assert result["schema_version"] == 1
    assert result["status"] == expected_status
    assert result["evidence_basis"] == expected_basis
    assert result["provider_complete_history"] is complete_history
    cursor_present = isinstance(cursor, str) and bool(cursor.strip())
    assert result["next_cursor_present"] is cursor_present
    assert result["next_cursor_state"] == ("present" if cursor_present else "absent")
    assert "does not establish complete blockchain history" in result["note"]
    assert "opaque-cursor" not in str(result)


@pytest.mark.parametrize("malformed_cursor", ["", "   ", 7, [], {}])
def test_malformed_provider_cursor_cannot_support_complete_history_claim(malformed_cursor):
    result = history_coverage_confidence(True, malformed_cursor)

    assert result["status"] == "UNVERIFIED"
    assert result["next_cursor_present"] is False
    assert result["next_cursor_state"] == "malformed"
    assert result["evidence_basis"] == ["next_cursor_malformed", "provider_complete_history_true"]
    assert result["warnings"] == ["next_cursor is not a nonempty string"]


@pytest.mark.parametrize("malformed", ["true", 1, [], {}])
def test_malformed_provider_completeness_is_unverified_without_cursor(malformed):
    result = history_coverage_confidence(malformed, None)

    assert result["status"] == "UNVERIFIED"
    assert result["provider_complete_history"] is None
    assert result["warnings"] == ["complete_history is not a boolean"]


@pytest.mark.parametrize("network", ALL_NETWORKS)
def test_all_registered_adapters_emit_the_same_history_coverage_contract(network):
    adapter = get_adapter(network, include_disabled=True)
    page = adapter.history_result("synthetic-address", [], complete=False, next_cursor="synthetic-cursor")

    coverage = page["coverage_confidence"]
    assert page["network"] == network
    assert coverage["schema_version"] == 1
    assert coverage["status"] == "PARTIAL"
    assert coverage["evidence_basis"] == ["next_cursor_present", "provider_complete_history_false"]
    assert coverage["next_cursor_present"] is True
    assert "synthetic-cursor" not in str(coverage)
