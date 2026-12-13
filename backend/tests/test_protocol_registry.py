import copy
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.intel import protocol_registry as registry
from app.main import app


def document():
    return json.loads(registry.REGISTRY_PATH.read_text(encoding="utf-8"))


def test_registry_seed_is_pinned_source_backed_and_reports_scope():
    result = registry.validate_registry_document(document(), as_of=date(2026, 12, 13))
    entry = result["entries"][0]
    assert result["registry_version"] == "1.0.0"
    assert result["coverage"] == "CURATED_INITIAL_SUBSET"
    assert entry["network"] == "arbitrum-one"
    assert entry["address"].lower() == "0x794a61358d6845594f94dc1db02a252b5b4814ad"
    assert entry["source_commit"] in entry["source_url"]
    assert entry["source_license"] == "MIT"
    assert entry["confidence"] == "source_confirmed"
    assert entry["review_state"] == "current"
    coverage = registry.coverage_summary(result)
    assert coverage["source_pack_record_count"] >= coverage["curated_registry_record_count"]
    assert coverage["source_pack_records_not_in_curated_registry"] >= 0


def test_registry_identity_uses_network_specific_address_normalization():
    bitcoin = "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"
    assert registry._canonical_identity("bitcoin", bitcoin) == ("bitcoin", bitcoin)
    evm = "0x794a61358D6845594F94dc1DB02A252b5b4814aD"
    assert registry._canonical_identity("arbitrum-one", evm)[1] == evm.lower()


def test_review_age_boundary_and_staleness():
    doc = document()
    doc["entries"][0]["last_reviewed"] = "2026-06-16"
    current = registry.validate_registry_document(doc, as_of=date(2026, 12, 13))
    assert current["entries"][0]["review_age_days"] == 180
    assert current["entries"][0]["review_state"] == "current"
    doc["entries"][0]["last_reviewed"] = "2026-06-15"
    stale = registry.validate_registry_document(doc, as_of=date(2026, 12, 13))
    assert stale["entries"][0]["review_age_days"] == 181
    assert stale["entries"][0]["review_state"] == "stale"
    assert stale["stale_entry_count"] == 1


@pytest.mark.parametrize("mutate", [
    lambda doc: doc["entries"][0].pop("last_reviewed"),
    lambda doc: doc["entries"][0].update(last_reviewed="2026-02-30"),
    lambda doc: doc["entries"][0].update(last_reviewed="2027-01-01"),
    lambda doc: doc["entries"][0].update(source_url="http://example.test/source"),
    lambda doc: doc["entries"][0].update(source_commit="short"),
    lambda doc: doc["entries"][0].update(source_license="UNKNOWN"),
    lambda doc: doc["entries"][0].update(confidence="certain"),
    lambda doc: doc.update(stale_after_days=True),
])
def test_registry_rejects_missing_malformed_and_unverified_metadata(mutate):
    doc = document()
    mutate(doc)
    with pytest.raises(registry.RegistryValidationError):
        registry.validate_registry_document(doc, as_of=date(2026, 12, 13))


def test_registry_rejects_duplicate_network_address():
    doc = document()
    duplicate = copy.deepcopy(doc["entries"][0])
    duplicate["protocol"] = "Different display name"
    doc["entries"].append(duplicate)
    with pytest.raises(registry.RegistryValidationError, match="duplicates"):
        registry.validate_registry_document(doc, as_of=date(2026, 12, 13))


@pytest.mark.parametrize(("network", "address"), [
    ("not-registered", "0x794a61358D6845594F94dc1DB02A252b5b4814aD"),
    ("arbitrum-one", "not-an-address"),
])
def test_registry_rejects_unregistered_network_and_invalid_address(network, address):
    doc = document()
    doc["entries"][0]["network"] = network
    doc["entries"][0]["address"] = address
    with pytest.raises(registry.RegistryValidationError):
        registry.validate_registry_document(doc, as_of=date(2026, 12, 13))


def test_authenticated_registry_endpoint_filters_without_claiming_complete_coverage():
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "investigator-a", "email": "analyst@example.test",
        "role": "investigator", "tenant_id": "tenant-a", "is_active": True,
    }
    try:
        response = TestClient(app).get("/api/v1/intel/defi/protocol-registry?network=arbitrum-one")
        unsupported = TestClient(app).get("/api/v1/intel/defi/protocol-registry?network=not-registered")
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous

    assert response.status_code == 200
    body = response.json()
    assert body["coverage"] == "CURATED_INITIAL_SUBSET"
    assert body["network_filter"] == "arbitrum-one"
    assert len(body["entries"]) == 1
    assert body["entries"][0]["review_state"] == "current"
    assert body["coverage_summary"]["source_pack_records_not_in_curated_registry"] > 0
    assert unsupported.status_code == 422
