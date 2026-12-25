"""S3.19.04: the offline graph file. TEST FIXTURE graph."""
import base64
import hashlib
import json
import re

from fastapi.testclient import TestClient

from app import graph_html
from app.db import connect
from app.main import app
from test_interop_export import CANVAS

EVIL = '</script><script>alert(1)</script><img src=x onerror=alert(1)>'


def export(**change):
    c = TestClient(app)
    canvas = {**CANVAS, "nodes": [{**CANVAS["nodes"][0], "note": EVIL, "alias": EVIL}]}
    iid = c.post("/api/v1/workspace/investigations", json={"title": "Title " + EVIL, "network": "ethereum", "address": "0x1", "notes": "First line\n" + EVIL, "snapshot": {"x": 1}, "graph": canvas, **change}).json()["id"]
    return iid, c.get(f"/api/v1/workspace/investigations/{iid}/export?format=html")


def test_the_file_holds_escaped_data_its_hash_and_nothing_from_outside():
    iid, r = export()
    page = r.text
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html") and f"{iid}.amlpro-graph.html" in r.headers["content-disposition"]
    assert "<img" not in page and "alert(1)</script>" not in page and page.count("<script") == 2
    data = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)[1]
    assert hashlib.sha256(data.encode()).hexdigest() == re.search(r'id="hash">([0-9a-f]{64})<', page)[1]
    d = json.loads(data)
    assert d["notes"].endswith(EVIL) and d["nodes"][0]["note"] == EVIL and len(d["edges"]) == 3 and d["edges"][1]["imported"] == "yes" and d["snapshot_integrity"] == "intact"
    assert not re.search(r'<\w+[^>]*\s(?:src|href)=|https?://(?!www\.w3\.org)', page.replace(data, ""))
    script = base64.b64encode(hashlib.sha256(graph_html.SCRIPT.encode()).digest()).decode()
    assert f"script-src 'sha256-{script}'" in page and "default-src 'none'" in page and "innerHTML" not in graph_html.SCRIPT and "eval" not in graph_html.SCRIPT


def test_the_audit_record_names_both_hashes():
    iid, r = export()
    with connect() as db:
        logged = json.loads(db.execute("SELECT details_json FROM audit_log WHERE action='investigation.exported' AND target_id=?", (iid,)).fetchone()[0])
    assert logged["format"] == "html" and logged["file_sha256"] == hashlib.sha256(r.content).hexdigest() == r.headers["x-content-sha256"] and logged["data_sha256"] in r.text


def test_an_empty_graph_and_another_format_are_refused():
    assert export(graph={})[1].status_code == 422
    iid, _ = export()
    assert TestClient(app).get(f"/api/v1/workspace/investigations/{iid}/export?format=exe").status_code == 422
