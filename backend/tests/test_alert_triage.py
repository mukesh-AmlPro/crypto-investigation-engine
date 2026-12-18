"""S9.12 alert triage checklists and public victim guidance."""
import json
import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import monitoring
from app.intel.alert_triage import FAMILIES, guidance_for
from app.main import app


def test_every_alert_type_has_a_specific_checklist():
    covered = set().union(*(f["types"] for f in FAMILIES.values()))
    assert set(monitoring.ALERT_TYPES) <= covered, set(monitoring.ALERT_TYPES) - covered
    g = guidance_for("sanctions_match")
    assert g["family"] == "sanctions" and g["verify"] and any("not treat" in x for x in g["do_not"])
    assert guidance_for("brand_new_type")["family"] == "general"


def test_triage_route_respects_alert_visibility():
    now = datetime.now(timezone.utc).isoformat()
    aid = str(uuid.uuid4())
    with connect() as db:
        monitoring.ensure_schema(db)
        db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,
                      details_json,tx_hash,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (aid, "default", "admin-1", "w", "bitcoin", "a", "possible_structuring", "medium", "t", json.dumps({}), "h", now, now))
    c = TestClient(app)
    d = c.get(f"/api/v1/monitoring/alerts/{aid}/triage").json()
    assert d["family"] == "behaviour" and d["severity"] == "medium" and "not proof" in d["note"]
    assert c.get("/api/v1/monitoring/alerts/missing/triage").status_code == 404


def test_public_victim_guidance_warns_about_recovery_scams():
    g = TestClient(app).get("/api/v1/public/victim-guidance").json()
    titles = [s["title"] for s in g["steps"]]
    assert "Preserve evidence" in titles and "Beware of recovery scams" in titles
    assert "cannot reverse" in g["limits"]


def test_official_reporting_directory():
    d = TestClient(app).get("/api/v1/public/victim-guidance").json()["official_reporting"]
    by = {e["country"]: e for e in d["entries"]}
    assert by["India"]["phone"] == "1930" and "reportfraud.police.uk" in by["United Kingdom (England, Wales, Northern Ireland)"]["url"]
    assert all(e["url"].startswith("https://") for e in d["entries"]) and d["reviewed_on"]
