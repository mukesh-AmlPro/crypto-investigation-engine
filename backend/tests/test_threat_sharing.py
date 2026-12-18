"""S10.13 STIX 2.1 sharing: approved groups, TLP ceiling, own data only, imports pending (TEST FIXTURE data)."""
import json

from app.db import connect
from app.intel.labels import add_label
from app.intel.threat_sharing import TLP, pattern
from test_case_management import client  # noqa: F401

ADDR = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
OTHER = "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"


def test_export_requires_group_and_respects_tlp(client):
    c = client
    assert c.post("/api/v1/intel/sharing/export", json={"group_id": "none", "tlp": "amber"}).status_code == 404
    g = c.post("/api/v1/intel/sharing/groups", json={"name": "TEST FIXTURE FIU group", "description": "Synthetic test group",
                                                      "max_tlp": "amber"}).json()
    with connect() as db:
        add_label(db, network="bitcoin", address=ADDR, label="TEST FIXTURE scam payout", category="scam",
                  classification="PUBLICLY REPORTED", source="test", evidence_reference="fixture", tenant_id="default")
        add_label(db, network="bitcoin", address=OTHER, label="TEST FIXTURE imported dataset", category="scam",
                  classification="PUBLICLY REPORTED", source="dataset", evidence_reference="x", tenant_id=None, origin="import")
        add_label(db, network="bitcoin", address=OTHER, label="private note", category="other",
                  classification="USER-ADDED NOTE", source="me", tenant_id="default")
    assert c.post("/api/v1/intel/sharing/export", json={"group_id": g["id"], "tlp": "green"}).status_code == 400
    b = c.post("/api/v1/intel/sharing/export", json={"group_id": g["id"], "tlp": "red"}).json()
    ind = [o for o in b["objects"] if o["type"] == "indicator"]
    assert [o["pattern"] for o in ind] == [pattern("bitcoin", ADDR)]
    assert ind[0]["object_marking_refs"] == [TLP["red"]] and ind[0]["spec_version"] == "2.1"
    assert b["x_amlpro_sharing_group"] == "TEST FIXTURE FIU group"

    b["objects"].append({"type": "indicator", "id": "indicator--x", "pattern": pattern("bitcoin", OTHER), "name": "TEST FIXTURE shared"})
    b["objects"].append({"type": "indicator", "id": "indicator--y", "pattern": "[ipv4-addr:value = '1.2.3.4']"})
    r = c.post("/api/v1/intel/sharing/import", files={"file": ("b.json", json.dumps(b), "application/json")}).json()
    assert r["pending_review"] == 2 and r["skipped"][0]["id"] == "indicator--y"
    with connect() as db:
        rows = db.execute("SELECT review_status, classification FROM address_labels WHERE origin='stix-import'").fetchall()
    assert {(x[0], x[1]) for x in rows} == {("pending", "UNVERIFIED")}
    assert c.post("/api/v1/intel/sharing/import", files={"file": ("b.json", "{}", "application/json")}).status_code == 400
