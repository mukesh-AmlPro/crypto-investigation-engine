"""S7.19.02 point-in-time sanctions answer from AMLPro's sync history (UK fixture file)."""
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import uk_sanctions
from app.main import app
from test_uk_sanctions import TRON, _file, _row


def test_as_of_listed_unknown_and_removed():
    uk_sanctions.ingest(_file(_row("RUS1", "TEST EXCHANGE LTD", other=f"crypto wallet address {TRON}")), "file:v1")
    with connect() as db:
        db.execute("UPDATE sanctions_versions SET retrieved_at='2026-06-01T00:00:00+00:00'")
    c = TestClient(app)
    assert c.get("/api/v1/intel/sanctions/as-of", params={"address": TRON, "date": "2026-01-01"}).json()["status"] == "unknown"
    assert c.get("/api/v1/intel/sanctions/as-of", params={"address": TRON, "date": "2026-07-01"}).json()["status"] == "listed"
    uk_sanctions.ingest(_file(_row("RUS9", "OTHER LTD")), "file:v2")
    with connect() as db:
        db.execute("UPDATE sanctions_versions SET retrieved_at='2026-09-01T00:00:00+00:00' WHERE url='file:v2'")
    assert c.get("/api/v1/intel/sanctions/as-of", params={"address": TRON, "date": "2026-07-01"}).json()["status"] == "listed"
    later = c.get("/api/v1/intel/sanctions/as-of", params={"address": TRON, "date": "2026-10-01"}).json()
    assert later["status"] == "not listed in ingested lists" and later["matches"][0]["removed_seen_at"].startswith("2026-09-01")


def test_risk_history_reports_validity(monkeypatch):
    monkeypatch.setenv("AMLPRO_RISK_VALIDITY_DAYS", "7")
    r = TestClient(app).get("/api/v1/risk-rules/history/bitcoin/bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["validity_days"] == 7 and d["current_assessment_valid"] is False
