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


W1, W2, W3 = "0x" + "Aa" * 20, "0x" + "bb" * 20, "0x" + "cc" * 20
CANVAS = {"kind": "canvas", "version": 2, "network": "ethereum", "seed": "ethereum|" + W1.lower(),
          "nodes": [{"id": "ethereum|" + W1.lower(), "net": "ethereum", "address": W1.lower(), "x": 0, "y": 10, "note": "seed <note>",
                     "labels": [{"label": "Shop", "category": "merchant", "source": "own"}], "sanctions": "No match"}],
          "transfers": [{"net": "ethereum", "from_address": W1, "to_address": W2, "amount": "5", "asset": "US\x00D<T", "tx_hash": "0x1",
                         "timestamp": "2026-01-01T00:00:00Z", "source": "Explorer", "block": 7},
                        {"net": "ethereum", "from_address": W1, "to_address": W2, "amount": "6", "asset": "USDT", "tx_hash": "0x2", "imported": True}],
          "links": [{"from": "ethereum|" + W2, "to": "polygon|" + W3, "confidence": "High", "source_tx": "0x2", "dest_tx": "0x9"}]}


def _graph(text):
    ns = "{http://graphml.graphdrawing.org/xmlns}"
    root = ET.fromstring(text)
    data = lambda el: {d.get("key")[2:]: d.text for d in el.findall(ns + "data")}
    return ({n.get("id"): data(n) for n in root.iter(ns + "node")},
            [(e.get("source"), e.get("target"), data(e)) for e in root.iter(ns + "edge")])


def test_saved_canvas_exports_its_transfers_and_bridge_links():
    c = TestClient(app)
    iid = c.post("/api/v1/workspace/investigations", json={"title": "Canvas", "network": "ethereum", "graph": CANVAS}).json()["id"]
    nodes, edges = _graph(c.get(f"/api/v1/workspace/investigations/{iid}/export?format=graphml").text)
    a, b = "ethereum|" + W1.lower(), "ethereum|" + W2
    assert set(nodes) == {a, b, "polygon|" + W3} and nodes[a]["label"] == "Shop" and nodes[a]["note"] == "seed <note>"
    assert [(s, t, d["movement"][:8]) for s, t, d in edges] == [(a, b, "transfer"), (a, b, "transfer"), (b, "polygon|" + W3, "bridge c")]
    assert edges[0][2]["asset"] == "US\ufffdD<T" and edges[0][2]["data_source"] == "Explorer" and edges[0][2]["block"] == "7"
    assert "imported" not in edges[0][2] and edges[1][2]["imported"] == "yes" and edges[2][2]["confidence"] == "High"
    j = c.get(f"/api/v1/workspace/investigations/{iid}/export?format=json").json()
    assert len(j["edges"]) == 3


def test_saved_canvas_keeps_layout_filters_and_notes():
    c = TestClient(app)
    graph = {**CANVAS, "filters": {"fcAsset": "USDT", "fcNoZero": True}, "view": {"k": 1.5, "x": 3, "y": 4, "w": 900, "h": 500}, "memos": [{"id": "m", "text": "memo", "x": 1, "y": 2}]}
    iid = c.post("/api/v1/workspace/investigations", json={"title": "Canvas", "graph": CANVAS}).json()["id"]
    assert c.patch(f"/api/v1/workspace/investigations/{iid}", json={"graph": graph}).status_code == 200
    assert c.get(f"/api/v1/workspace/investigations/{iid}").json()["graph"] == graph
