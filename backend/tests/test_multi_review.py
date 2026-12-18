"""S9.11 multi-perspective review: forensic, risk, threat and contradiction findings (TEST FIXTURE labels)."""
from app.db import connect
from app.intel.labels import add_label
from test_case_management import client  # noqa: F401  (fixture)

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"


def test_perspectives(client):
    cid = client.post("/api/v1/cases", json={"title": "Review case", "network": "bitcoin", "subject_address": ADDR}).json()["id"]
    r = client.get(f"/api/v1/cases/{cid}/multi-review").json()
    assert r["forensic"][0]["finding"] == "No stored evidence files" and r["threat"][0]["severity"] == "info"
    with connect() as db:
        for cat, cls in (("exchange", "PUBLICLY REPORTED"), ("scam", "PUBLICLY REPORTED")):
            add_label(db, network="bitcoin", address=ADDR, label=f"Test {cat}", category=cat, classification=cls,
                      source="TEST FIXTURE", source_url="https://example.test", created_by="t")
    r = client.get(f"/api/v1/cases/{cid}/multi-review").json()
    assert any("Test scam" in t["finding"] for t in r["threat"])
    assert any("both" in c["finding"] for c in r["contradiction"])
