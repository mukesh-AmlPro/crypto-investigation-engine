import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.intel import label_divergence
from app.main import app


def source_record(source, url, category, **extra):
    return {
        "source": source,
        "source_url": url,
        "category": category,
        "classification": extra.pop("classification", "PUBLICLY REPORTED"),
        "confidence": extra.pop("confidence", "medium"),
        "publication_date": extra.pop("publication_date", "2026-12-01"),
        "last_reviewed": extra.pop("last_reviewed", "2026-12-02"),
        "review_status": extra.pop("review_status", "approved"),
        **extra,
    }


def test_same_category_from_distinct_sources_is_reported_as_corroboration():
    result = label_divergence.compare_source_categories([
        source_record("Publisher A", "https://a.example/list", "exchange"),
        source_record("Publisher B", "https://b.example/labels", "exchange"),
    ])
    assert result["state"] == "CORROBORATING_CATEGORIES"
    assert result["category_divergence"] is False
    assert result["source_count"] == 2
    assert [row["categories"] for row in result["source_reports"]] == [["exchange"], ["exchange"]]
    assert [row["classifications"] for row in result["source_reports"]] == [["PUBLICLY REPORTED"], ["PUBLICLY REPORTED"]]


def test_different_categories_are_review_cue_not_claim_of_mutual_exclusion():
    result = label_divergence.compare_source_categories([
        source_record("Publisher A", "https://a.example/list", "exchange"),
        source_record("Publisher B", "https://b.example/labels", "scam"),
    ])
    assert result["state"] == "CATEGORY_DIVERGENCE_REVIEW"
    assert result["category_divergence"] is True
    assert {tuple(row["categories"]) for row in result["source_reports"]} == {("exchange",), ("scam",)}
    assert "may describe coexisting roles" in result["interpretation"]
    assert "does not change" in result["interpretation"]


def test_same_publisher_url_does_not_count_as_independent_sources():
    result = label_divergence.compare_source_categories([
        source_record("Publisher A", "https://a.example/list#first", "exchange"),
        source_record("Publisher A updated", "https://a.example/list#second", "scam"),
    ])
    assert result["state"] == "SINGLE_SOURCE"
    assert result["source_count"] == 1
    assert len(result["source_reports"][0]["sources"]) == 2


def test_missing_or_unsafe_source_metadata_cannot_create_divergence():
    result = label_divergence.compare_source_categories([
        source_record("Publisher A", "https://a.example/list", "exchange"),
        source_record("Unknown source", "javascript:alert(1)", "scam"),
        source_record("No URL", "", "ransomware"),
    ])
    assert result["state"] == "SINGLE_SOURCE"
    assert result["unverified_source_metadata_count"] == 2
    assert len(result["source_reports"]) == 1
    empty = label_divergence.compare_source_categories([
        source_record("", "https://a.example/list", "exchange"),
    ])
    assert empty["state"] == "SOURCE_METADATA_INSUFFICIENT"


def test_unapproved_and_user_added_notes_do_not_count_as_sources():
    result = label_divergence.compare_source_categories([
        source_record("Pending publisher", "https://pending.example", "scam", review_status="pending"),
        source_record("Analyst note", "https://note.example", "exchange", classification="USER-ADDED NOTE"),
    ])
    assert result["state"] == "NO_LABELS"
    assert result["source_count"] == 0


def test_source_divergence_route_uses_tenant_labels_and_returns_read_only_comparison(monkeypatch):
    address = "0x" + "11" * 20
    calls = []

    def scoped_labels(db, network, addresses, tenant_id):
        calls.append((network, addresses, tenant_id))
        rows = [
            source_record("Tenant-owned source", "https://tenant.example/label", "exchange"),
            source_record("Global source", "https://global.example/label", "scam"),
        ] if tenant_id == "tenant-a" else []
        return {addresses[0]: rows}

    monkeypatch.setattr(label_divergence, "labels_for", scoped_labels)
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "investigator-a", "email": "analyst@example.test", "role": "investigator",
        "tenant_id": "tenant-a", "is_active": True,
    }
    try:
        response = TestClient(app).get(f"/api/v1/labels/source-divergence/ethereum/{address}")
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous

    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "CATEGORY_DIVERGENCE_REVIEW"
    assert body["network"] == "ethereum" and body["address"] == address
    assert calls == [("ethereum", [address], "tenant-a")]
    assert len(body["source_reports"]) == 2


@pytest.mark.parametrize(("network", "address", "status"), [
    ("unknown-chain", "0x" + "11" * 20, 404),
    ("ethereum", "not-an-address", 422),
])
def test_source_divergence_route_rejects_unknown_network_and_invalid_address(network, address, status):
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "investigator-a", "email": "analyst@example.test", "role": "investigator",
        "tenant_id": "tenant-a", "is_active": True,
    }
    try:
        response = TestClient(app).get(f"/api/v1/labels/source-divergence/{network}/{address}")
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    assert response.status_code == status
