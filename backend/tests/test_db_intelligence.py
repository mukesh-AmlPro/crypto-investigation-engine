"""Database Intelligence: live counts from the database (TEST FIXTURE rows)."""
import time

from app import count_cache
from app.db import connect
from app.intel.labels import add_label
from test_case_management import client  # noqa: F401


def _recount(client):
    """Ask for a count and wait for the background thread."""
    before = (client.get("/api/v1/admin/database-intelligence").json()).get("computed_at")
    client.get("/api/v1/admin/database-intelligence?refresh=true")
    end = time.time() + 20
    while time.time() < end:
        d = client.get("/api/v1/admin/database-intelligence").json()
        if d.get("storage") and not d["counting"] and d["computed_at"] != before:
            return d
        time.sleep(0.02)
    raise AssertionError("the count did not finish")


def test_counts_come_from_the_database(client):
    count_cache.memory.pop("database", None)
    before = _recount(client)
    with connect() as db:
        for i in range(3):
            add_label(db, network="ethereum", address="0x" + "a" * 40, label=f"TEST FIXTURE {i}", category="scam",
                      classification="PUBLICLY REPORTED", source="TEST FIXTURE dataset", evidence_reference="x", origin="import")
    d = _recount(client)
    ds = next(x for x in d["label_datasets"] if x["dataset"] == "TEST FIXTURE dataset")
    assert (ds["labels"], ds["unique_addresses"], ds["duplicate_labels"]) == (3, 1, 2)
    assert ds["by_network"] == {"ethereum": 3} and ds["by_category"] == {"scam": 3}
    assert d["address_labels_total"]["labels"] == before["address_labels_total"]["labels"] + 3
    s = d["storage"]
    assert s["database_bytes"] > 0 and 0 < s["volume_used_pct"] <= 100
    assert client.get("/api/v1/admin/database-intelligence").json()["cached"] is True
