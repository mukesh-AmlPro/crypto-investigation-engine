"""S10.11 fusion: corroboration by independent source, conflicts, no new assertions (TEST FIXTURE labels)."""
from fastapi.testclient import TestClient

from app.db import connect
from app.intel.labels import add_label
from app.main import app

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"


def test_fusion_groups_sources_and_flags_conflict():
    c = TestClient(app)
    empty = c.get(f"/api/v1/intel/fusion/bitcoin/{ADDR}").json()
    assert empty["categories"] == [] and "not mean the address is safe" in empty["note"]
    with connect() as db:
        for src in ("Source A", "Source B"):
            add_label(db, network="bitcoin", address=ADDR, label="Fixture scam", category="scam", classification="PUBLICLY REPORTED",
                      source=src, source_url="https://example.test", created_by="t")
        add_label(db, network="bitcoin", address=ADDR, label="Fixture exchange", category="exchange", classification="PUBLICLY REPORTED",
                  source="Source C", source_url="https://example.test", created_by="t")
    f = c.get(f"/api/v1/intel/fusion/bitcoin/{ADDR}").json()
    scam = next(x for x in f["categories"] if x["category"] == "scam")
    assert scam["independent_sources"] == 2 and scam["corroboration"] == "corroborated"
    assert f["categories"][0]["category"] == "scam"
    assert f["conflict"] == {"benign": ["exchange"], "illicit": ["scam"]}
    assert c.get("/api/v1/intel/fusion/bitcoin/not-valid").status_code == 422
