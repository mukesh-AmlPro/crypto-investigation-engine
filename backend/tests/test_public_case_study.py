import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_public_bybit_case_study_is_served_from_dashboard_static_route():
    response = TestClient(app).get("/dashboard/bybit-case-study-2025.html")

    assert response.status_code == 200
    assert "Bybit security incident, February 2025" in response.text
    assert 'id="walkthrough"' in response.text
    assert 'href="/products/explorer"' in response.text


def test_case_study_is_linked_from_public_products_page():
    response = TestClient(app).get("/products/explorer")

    assert response.status_code == 200
    assert 'href="/dashboard/bybit-case-study-2025.html"' in response.text
    assert "Public-source walkthrough" in response.text


def test_case_study_preserves_source_attribution_and_evidence_boundaries():
    page = (FRONTEND / "bybit-case-study-2025.html").read_text(encoding="utf-8")

    assert "FBI public service announcement" in page
    assert "Bybit's own account" in page
    assert "attributes the activity to TraderTraitor" in page
    assert "statements attributed to the FBI advisory" in page
    assert "has not independently tied a specific transaction" in page
    assert "Address movement alone does not establish a person's identity or control" in page
    assert "https://www.fbi.gov/investigate/cyber/alerts/2025/north-korea-responsible-for-1-5-billion-bybit-hack" in page
    assert "https://www.bybit.com/en/learn/this-week-in-bybit/bybit-security-incident-timeline" in page


def test_case_study_does_not_fabricate_transaction_identifiers_or_addresses():
    page = (FRONTEND / "bybit-case-study-2025.html").read_text(encoding="utf-8")

    assert not re.search(r"0x[a-fA-F0-9]{40}", page)
    assert not re.search(r"0x[a-fA-F0-9]{64}", page)
    assert "does not nominate a transaction hash" in page
