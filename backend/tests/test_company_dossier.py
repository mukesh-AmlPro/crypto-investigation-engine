"""Offline S10.6.01 dossier assembly and access controls."""
import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.main import app

URL = "/api/v1/osint/company-dossier"
REFERENCE = {
    "id": "registry-1", "kind": "registry", "source": "Fixture registry",
    "source_url": "https://example.org/registry/123", "published_on": "2025-01-01",
    "observed_on": "2025-01-02", "summary": "Fixture company registered",
}
PAYLOAD = {
    "company_name": "Fixture Crypto Ltd", "jurisdiction": "Fixture jurisdiction",
    "registry_number": "123", "permitted_public_corporate_sources": True,
    "references": [REFERENCE],
}


def test_dossier_preserves_dated_claims_and_corrections():
    references = [REFERENCE] + [
        {**REFERENCE, "id": kind, "kind": kind, "summary": f"Reported {kind}"}
        for kind in ("allegation", "charge", "conviction")
    ] + [{**REFERENCE, "id": "correction", "kind": "correction", "corrects": "allegation",
          "published_on": "2025-02-01", "observed_on": "2025-02-02", "summary": "Report corrected"}]
    response = TestClient(app).post(URL, json={**PAYLOAD, "references": references})
    assert response.status_code == 200
    dossier = response.json()
    assert dossier["registry_number"] == "123"
    assert dossier["coverage"] == "analyst_supplied_only"
    assert dossier["verification_status"] == "unverified" and dossier["review_required"] is True
    assert [r["kind"] for r in dossier["references"]] == [r["kind"] for r in references]
    assert [r["superseded"] for r in dossier["references"]] == [False, True, False, False, False]
    assert dossier["references"][1]["source_url"] == REFERENCE["source_url"]
    assert dossier["references"][4]["corrects"] == "allegation"
    assert dossier["references"][4]["published_on"] == "2025-02-01"


def test_empty_dossier_has_no_safety_conclusion():
    data = TestClient(app).post(URL, json={**PAYLOAD, "references": []}).json()
    assert data["references"] == [] and data["review_required"] is True
    assert "no assurance" in data["note"]


@pytest.mark.parametrize("change", [
    {"source_url": "https://localhost/claim"},
    {"source_url": "https://user:pass@example.org/claim"},
    {"source_url": "https://example.org/claim?token=fixture"},
    {"source_url": "https://example.org:invalid/claim"},
    {"source_url": "javascript:alert(1)"},
    {"published_on": "2025-02-01"},
    {"observed_on": "2999-01-01"},
    {"kind": "correction", "corrects": "missing"},
    {"kind": "allegation", "corrects": "registry-1"},
    {"kind": "guilty"},
    {"person_name": "Fixture"},
    {"summary": "  "},
])
def test_invalid_references_refused(change):
    assert TestClient(app).post(URL, json={**PAYLOAD, "references": [{**REFERENCE, **change}]}).status_code == 422


def test_limits_and_permission():
    client = TestClient(app)
    for change in ({"references": [REFERENCE] * 26}, {"references": [REFERENCE] * 2},
                   {"permitted_public_corporate_sources": False}, {"permitted_public_corporate_sources": 1},
                   {"registry_number": " "}):
        assert client.post(URL, json={**PAYLOAD, **change}).status_code == 422
    correction = {**REFERENCE, "id": "correction", "kind": "correction", "corrects": "registry-1"}
    assert client.post(URL, json={**PAYLOAD, "references": [REFERENCE, correction,
                       {**correction, "id": "duplicate-correction"}]}).status_code == 422


def test_module_switch_and_authentication(monkeypatch):
    client = TestClient(app)
    monkeypatch.setenv("AMLPRO_DISABLED_MODULES", "osint")
    assert client.post(URL, json=PAYLOAD).status_code == 403
    monkeypatch.delenv("AMLPRO_DISABLED_MODULES")
    monkeypatch.delitem(app.dependency_overrides, get_current_user)
    assert client.post(URL, json=PAYLOAD).status_code == 401
