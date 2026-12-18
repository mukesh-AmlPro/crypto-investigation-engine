"""S10.15.01 versioned attribution packs (TEST FIXTURE labels)."""
from app.db import connect
from app.intel.attribution_packs import publish, version_of
from app.intel.labels import add_label
from test_case_management import client  # noqa: F401

A = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
B = "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"
SRC = "TEST FIXTURE public dataset"


def _add(db, addr, label="TEST FIXTURE ransomware"):
    return add_label(db, network="bitcoin", address=addr, label=label, category="ransomware", classification="PUBLICLY REPORTED",
                     source=SRC, evidence_reference="fixture", origin="import")


def test_versions_diffs_and_lookup(client):
    c = client
    assert c.post("/api/v1/intel/attribution-packs", json={"source": SRC}).status_code == 400
    with connect() as db:
        _add(db, A)
    v1 = c.post("/api/v1/intel/attribution-packs", json={"source": SRC, "note": "first"}).json()
    assert (v1["version"], v1["rows"], v1["added"], v1["removed"]) == (1, 1, 1, 0)
    assert c.post("/api/v1/intel/attribution-packs", json={"source": SRC}).json()["unchanged"] is True
    with connect() as db:
        _add(db, B)
        db.execute("UPDATE address_labels SET active=0 WHERE address=?", (A,))
        v2 = publish(db, SRC, "test")
        assert (v2["version"], v2["added"], v2["removed"]) == (2, 1, 1)
        assert version_of(db, SRC, f"bitcoin\t{A}\transomware\tPUBLICLY REPORTED\tTEST FIXTURE ransomware") == 1
        assert version_of(db, SRC, f"bitcoin\t{B}\transomware\tPUBLICLY REPORTED\tTEST FIXTURE ransomware") == 2
    listing = c.get("/api/v1/intel/attribution-packs").json()
    assert [v["version"] for v in listing["versions"] if v["source"] == SRC] == [2, 1]
    assert any(s["source"] == SRC for s in listing["sources"])
