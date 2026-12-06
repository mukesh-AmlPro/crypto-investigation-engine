"""Label source links are rendered as hyperlinks, so only http(s) URLs may reach the browser."""
from fastapi.testclient import TestClient

from app.db import connect
from app.intel.labels import ensure_schema, safe_source_url
from app.main import app

client = TestClient(app)
ETH = "0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed"


def test_safe_source_url_keeps_only_http_schemes():
    assert safe_source_url("https://ofac.treasury.gov/x") == "https://ofac.treasury.gov/x"
    assert safe_source_url(" http://example.org/a?b=1 ") == "http://example.org/a?b=1"
    for bad in ("javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,<b>x</b>", "vbscript:x", "//evil.example",
                "https://x.example/\"><img src=x>", "https://", "ftp://x.example", ""):
        assert safe_source_url(bad) == ""


def test_create_label_rejects_script_url_and_reads_neutralise_stored_ones():
    r = client.post("/api/v1/labels", json={"network": "ethereum", "address": ETH, "label": "Test label",
                                            "source_url": "javascript:alert(1)"})
    assert r.status_code == 422 and "http" in r.json()["detail"]
    ok = client.post("/api/v1/labels", json={"network": "ethereum", "address": ETH, "label": "Legacy label",
                                             "source": "Test", "source_url": "https://example.org/evidence"})
    assert ok.status_code == 201
    with connect() as db:  # a row stored before the check existed
        ensure_schema(db)
        db.execute("UPDATE address_labels SET source_url='javascript:alert(1)' WHERE label='Legacy label'")
    listed = client.get("/api/v1/labels", params={"q": "Legacy label"}).json()["items"]
    assert listed and all(item["source_url"] == "" for item in listed)
    found_response = client.get(f"/api/v1/labels/ethereum/{ETH}")
    assert found_response.status_code == 200
    found = found_response.json()
    assert "javascript:" not in str(found)
