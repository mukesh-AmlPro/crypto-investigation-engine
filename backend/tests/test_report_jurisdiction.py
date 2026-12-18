"""S8.18 jurisdiction notes on the STR facts draft (drafts only, no filing)."""
from test_case_management import client  # noqa: F401  (fixture)


def test_jurisdiction_sections(client):
    cid = client.post("/api/v1/cases", json={"title": "STR case"}).json()["id"]
    generic = client.get(f"/api/v1/cases/{cid}/report?format=str-facts").text
    assert "## 9. Jurisdiction notes" not in generic
    india = client.get(f"/api/v1/cases/{cid}/report?format=str-facts&jurisdiction=in").text
    assert "FIU-IND" in india and "INR" in india and "does not file reports" in india
    uk = client.get(f"/api/v1/cases/{cid}/report?format=str-facts&jurisdiction=uk").text
    assert "National Crime Agency" in uk and "GBP" in uk
    assert client.get(f"/api/v1/cases/{cid}/report?format=str-facts&jurisdiction=xx").status_code == 422
