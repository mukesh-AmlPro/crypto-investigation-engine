"""Database Intelligence: live counts from the database (TEST FIXTURE rows)."""
from app.db import connect
from app.intel.labels import add_label
from test_case_management import client  # noqa: F401


def test_counts_come_from_the_database(client):
    before = client.get("/api/v1/admin/database-intelligence?refresh=true").json()
    with connect() as db:
        for i in range(3):
            add_label(db, network="ethereum", address="0x" + "a" * 40, label=f"TEST FIXTURE {i}", category="scam",
                      classification="PUBLICLY REPORTED", source="TEST FIXTURE dataset", evidence_reference="x", origin="import")
    d = client.get("/api/v1/admin/database-intelligence?refresh=true").json()
    ds = next(x for x in d["label_datasets"] if x["dataset"] == "TEST FIXTURE dataset")
    assert (ds["labels"], ds["unique_addresses"], ds["duplicate_labels"]) == (3, 1, 2)
    assert ds["by_network"] == {"ethereum": 3} and ds["by_category"] == {"scam": 3}
    assert d["address_labels_total"]["labels"] == before["address_labels_total"]["labels"] + 3
    s = d["storage"]
    assert s["database_bytes"] > 0 and 0 < s["volume_used_pct"] <= 100 and d["cached"] is False
    assert client.get("/api/v1/admin/database-intelligence").json()["cached"] is True
