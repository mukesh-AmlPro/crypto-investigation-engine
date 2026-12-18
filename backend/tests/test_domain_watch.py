"""S10.9 OSINT domain monitoring (TEST FIXTURE lookups, no network)."""
import asyncio
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import domain_watch
from app.main import app


def _result(ns, dns_ok=True):
    return {"rdap": {"status": "ok", "data": {"registrar": "Test Registrar", "expires": "2027-01-01", "status": ["active"], "nameservers": ns}},
            "dns": {"status": "ok" if dns_ok else "unavailable", "data": {"A": ["192.0.2.1"]} if dns_ok else None},
            "certificates": {"status": "ok", "data": {"last_seen": "2026-12-01"}}}


def test_baseline_change_alert_and_outage_is_not_a_change():
    c = TestClient(app)
    assert c.post("/api/v1/osint/domain-watches", json={"domain": "https://scam-example.test/login"}).status_code in (201, 422)
    c.post("/api/v1/osint/domain-watches", json={"domain": "scam-example.com"})
    assert [w["domain"] for w in c.get("/api/v1/osint/domain-watches").json()["items"]] == ["scam-example.com"]
    t0 = datetime.now(timezone.utc)
    seq = iter([_result(["ns1.a.test"]), _result(["ns1.a.test"], dns_ok=False), _result(["ns9.b.test"])])

    async def fake(domain):
        return next(seq)
    run = lambda when: asyncio.run(domain_watch.check_due(lookup=fake, now=when))
    assert run(t0) == {"checked": 1, "alerts": 0}                       # baseline
    assert run(t0 + timedelta(hours=1)) == {"checked": 0, "alerts": 0}  # not due yet
    assert run(t0 + timedelta(days=1, minutes=1)) == {"checked": 1, "alerts": 0}  # DNS outage only: no change
    assert run(t0 + timedelta(days=2, minutes=2)) == {"checked": 1, "alerts": 1}
    with connect() as db:
        row = db.execute("SELECT alert_type, details_json FROM monitor_alerts WHERE network='domain'").fetchone()
    assert row[0] == "domain_changed" and "ns9.b.test" in row[1]
    wid = c.get("/api/v1/osint/domain-watches").json()["items"][0]["id"]
    tl = c.get(f"/api/v1/osint/domain-watches/{wid}/timeline").json()
    assert [e["kind"] for e in tl["events"]] == ["baseline", "changed"]  # the outage is not an event
    assert tl["events"][1]["changes"][0]["after"] == ["ns9.b.test"]
    assert c.get("/api/v1/osint/domain-watches/nope/timeline").status_code == 404
