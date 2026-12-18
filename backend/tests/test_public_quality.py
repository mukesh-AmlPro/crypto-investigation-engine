"""S11.8 public measured-quality figures, withheld below the minimum sample."""
import json
import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import monitoring
from app.main import app


def test_withheld_then_published():
    c = TestClient(app)
    d = c.get("/api/v1/public/quality").json()
    assert d["figures"]["alert_delay_seconds"]["status"] == "not enough data"
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        monitoring.ensure_schema(db)
        for i in range(25):
            db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,
                          details_json,tx_hash,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (str(uuid.uuid4()), "t", "u", "w", "bitcoin", "a", "activity", "low", "t",
                        json.dumps({"alert_delay_seconds": i * 10}), str(uuid.uuid4()), now, now))
    f = c.get("/api/v1/public/quality").json()["figures"]["alert_delay_seconds"]
    assert f["sample"] == 25 and f["median"] == 120.0 and "tenant" not in json.dumps(f)
    assert c.get("/quality").status_code == 200
