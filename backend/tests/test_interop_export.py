"""S8.16 GraphML and interchange JSON export of a saved investigation (TEST FIXTURE graph)."""
import json
import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient

from app.main import app

GRAPH = {"nodes": [{"id": "a", "address": "addrA", "network": "bitcoin", "label": "<seed>"}, {"id": "b", "address": "addrB"}],
         "edges": [{"source": "a", "target": "b", "amount": 1.5, "asset": "BTC", "tx_hash": "h1", "secret_blob": {"x": 1}},
                   {"from": "b", "to": "c", "value": 2}]}


def test_exports():
    c = TestClient(app)
    iid = c.post("/api/v1/workspace/investigations", json={"title": "Export test", "network": "bitcoin", "address": "addrA",
                                                           "snapshot": {"x": 1}, "graph": GRAPH}).json()["id"]
    g = c.get(f"/api/v1/workspace/investigations/{iid}/export?format=graphml")
    assert g.status_code == 200
    root = ET.fromstring(g.text)
    ns = "{http://graphml.graphdrawing.org/xmlns}"
    assert len(root.findall(f".//{ns}node")) == 3 and len(root.findall(f".//{ns}edge")) == 2
    assert "&lt;seed&gt;" in g.text and "secret_blob" not in g.text
    j = json.loads(c.get(f"/api/v1/workspace/investigations/{iid}/export?format=json").text)
    assert j["format"] == "amlpro-graph" and j["provenance"]["snapshot_integrity"] == "intact" and len(j["edges"]) == 2
    empty = c.post("/api/v1/workspace/investigations", json={"title": "Empty", "snapshot": {}, "graph": {}}).json()["id"]
    assert c.get(f"/api/v1/workspace/investigations/{empty}/export").status_code == 422
