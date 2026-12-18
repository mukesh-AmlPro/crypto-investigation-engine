"""S9.10 rule-based read-only copilot plan and wallet comparison."""
from app.db import connect
from app.intel.labels import add_label
from test_case_management import client  # noqa: F401  (fixture)

A, B = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq", "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2"


def test_plan_orders_failures_first(client):
    cid = client.post("/api/v1/cases", json={"title": "Copilot case"}).json()["id"]
    p = client.get(f"/api/v1/cases/{cid}/copilot-plan").json()
    assert p["steps"][0]["priority"] == 0 and "evidence" in p["steps"][0]["step"].lower()
    assert "Nothing was fetched or changed" in p["note"]


def test_compare_wallets_on_stored_intel(client):
    with connect() as db:
        for addr, cat in ((A, "scam"), (B, "scam"), (B, "exchange")):
            add_label(db, network="bitcoin", address=addr, label=f"Fixture {cat}", category=cat, classification="PUBLICLY REPORTED",
                      source="Shared Source", source_url="https://example.test", created_by="t")
    r = client.post("/api/v1/intel/compare-wallets", json={"network": "bitcoin", "a": A, "b": B}).json()
    assert r["categories"] == {"both": ["scam"], "only_a": [], "only_b": ["exchange"]} and r["shared_sources"] == ["Shared Source"]
    assert "same owner" in r["note"]
