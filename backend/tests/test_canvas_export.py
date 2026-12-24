"""Canvas PDF export (section 11). TEST FIXTURE canvas."""
from fastapi.testclient import TestClient

from app.main import app

CANVAS = {"title": "TEST", "network": "bitcoin", "seed": "bitcoin|A",
          "nodes": [{"id": "bitcoin|A", "net": "bitcoin", "address": "A", "x": 0, "y": 0, "note": "victim"},
                    {"id": "bitcoin|B", "net": "bitcoin", "address": "B", "x": 350, "y": -80, "sanctions": "Confirmed sanctions address match",
                     "labels": [{"label": "TEST sanctioned"}]},
                    {"id": "ethereum|C", "net": "ethereum", "address": "C", "x": 700, "y": 0}],
          "transfers": [{"net": "bitcoin", "tx_hash": "t1", "from_address": "A", "to_address": "B", "amount": "1.5", "asset": "BTC", "timestamp": "2026-01-01T00:00:00+00:00"}],
          "links": [{"from": "bitcoin|B", "to": "ethereum|C", "source_network": "bitcoin", "dest_network": "ethereum", "source_tx": "t1", "dest_tx": "t2", "confidence": "Medium"}]}


def test_canvas_pdf_export():
    r = TestClient(app).post("/api/v1/intel/canvas/pdf", json=CANVAS)
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and len(r.headers["X-Content-SHA256"]) == 64


def test_empty_canvas_rejected():
    assert TestClient(app).post("/api/v1/intel/canvas/pdf", json={"nodes": []}).status_code == 422


def test_canvas_graphml_export_holds_what_was_sent_and_is_audited():
    import xml.etree.ElementTree as ET
    c = TestClient(app)
    r = c.post("/api/v1/intel/canvas/graphml", json=CANVAS)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/graphml+xml")
    ns = "{http://graphml.graphdrawing.org/xmlns}"
    root = ET.fromstring(r.content)
    assert len(list(root.iter(ns + "edge"))) == len(CANVAS["transfers"]) + len(CANVAS.get("links", []))
    assert "not included" in root.find(ns + "desc").text and r.headers["x-content-sha256"]
    assert c.post("/api/v1/intel/canvas/graphml", json={"nodes": []}).status_code == 422
