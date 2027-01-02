"""S6.18.01 acknowledgement deadlines and escalation. TEST FIXTURE alerts; e-mail is captured, never sent."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.db import connect
from app.intel import alert_escalation as esc, monitoring
from app.main import app
from test_monitoring import INV, INV2, SUPER, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

NOW = datetime.now(timezone.utc)
URL = "/api/v1/monitoring/alerts"


@pytest.fixture
def mail(monkeypatch):
    sent = []
    monkeypatch.setattr(auth, "_send_email", lambda to, subject, body: sent.append((to, subject, body)))
    monkeypatch.setattr(auth, "smtp_configured", lambda: True)
    with connect() as db:
        monitoring.ensure_schema(db)
        db.execute("INSERT OR IGNORE INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at) "
                   "VALUES ('admin-1','admin@example.test','A','x','x','super_admin',1,'2026','2026')")
        for uid, floor in (("inv-1", "high"), ("admin-1", "critical")):
            db.execute("INSERT INTO notification_prefs (user_id,email_enabled,min_severity,updated_at) VALUES (?,1,?,'x')", (uid, floor))
    return sent


def _alert(name, severity, hours, status="open", owner="inv-1", tenant="default"):
    at = (NOW - timedelta(hours=hours)).isoformat()
    with connect() as db:
        db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,tx_hash,status,created_at,updated_at)
                      VALUES (?,?,?,'w','bitcoin','tb1','t',?,?,?,?,?,?)""", (name, tenant, owner, severity, "Title " + name, name, status, at, at))


def test_only_open_serious_alerts_past_their_deadline_escalate_once_with_one_mail_each(mail):
    _alert("crit-late", "critical", 5)
    _alert("crit-new", "critical", 3)
    _alert("high-late", "high", 25)
    _alert("high-new", "high", 23)
    _alert("medium-old", "medium", 300)
    _alert("acked", "critical", 50, status="acknowledged")
    _alert("ancient", "critical", 24 * 20)
    assert esc.escalate_overdue(NOW) == {"escalated": 2, "emails": 2}
    assert esc.escalate_overdue(NOW) == {"escalated": 0, "emails": 0}
    by = {to: body for to, _, body in mail}
    assert set(by) == {"inv@example.test", "admin@example.test"}
    assert "crit-late" in by["inv@example.test"] and "high-late" in by["inv@example.test"]
    assert "crit-late" in by["admin@example.test"] and "high-late" not in by["admin@example.test"]      # below the admin's threshold
    as_user(INV)
    d = TestClient(app).get(URL, params={"overdue": True}).json()
    assert {a["id"] for a in d["items"]} == {"crit-late", "high-late", "ancient"} and d["overdue_count"] == 3
    shown = {a["id"]: a["escalation"] for a in TestClient(app).get(URL).json()["items"]}
    assert shown["crit-late"]["kind"] == "overdue" and shown["ancient"]["overdue"] and shown["ancient"]["escalated_at"] is None
    assert not shown["acked"]["overdue"] and shown["medium-old"]["due_at"] is None


def test_manual_escalation_needs_a_reason_and_access_and_does_not_mail_its_author(mail):
    _alert("m1", "critical", 1)
    client = TestClient(app)
    as_user(INV2)
    assert client.post(f"{URL}/m1/escalate", json={"reason": "please look"}).status_code == 404
    as_user(INV)
    assert client.post(f"{URL}/m1/escalate", json={"reason": "       "}).status_code == 422
    r = client.post(f"{URL}/m1/escalate", json={"reason": "Funds are moving  now"}).json()
    assert r["escalation"]["reason"] == "Funds are moving now" and [to for to, _, _ in mail] == ["admin@example.test"]
    assert client.post(f"{URL}/m1/escalate", json={"reason": "again please"}).status_code == 409
    client.patch(f"{URL}/m1", json={"status": "resolved"})
    _alert("m2", "low", 1, status="resolved")
    assert client.post(f"{URL}/m2/escalate", json={"reason": "please look"}).status_code == 409
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='monitoring.alert_escalated'").fetchone()[0] == 1


def test_a_mail_failure_keeps_the_escalation_and_other_organisations_are_not_told(mail, monkeypatch):
    _alert("other", "critical", 9, owner="someone", tenant="other")
    assert esc.escalate_overdue(NOW) == {"escalated": 1, "emails": 0} and mail == []

    def boom(*a):
        raise RuntimeError("provider down")
    monkeypatch.setattr(auth, "_send_email", boom)
    _alert("late", "critical", 9)
    assert esc.escalate_overdue(NOW) == {"escalated": 1, "emails": 0}


@pytest.mark.parametrize("value,expected", [("", 4), ("2", 2), ("0", 4), ("-1", 4), ("nan", 4), ("inf", 4), ("x", 4), ("9999", 4)])
def test_unusable_deadline_settings_fall_back_to_the_default(monkeypatch, value, expected):
    monkeypatch.setenv("AMLPRO_ALERT_DUE_CRITICAL_HOURS", value)
    assert esc.due_hours("critical") == expected


def test_one_alert_shows_its_deadline_and_escalation_like_the_list(mail):
    """2027-01-01 production: GET /alerts/{id} (the e-mail link) had no escalation while the list showed it."""
    _alert("one-late", "critical", 5)
    _alert("one-manual", "medium", 1)
    as_user(INV)
    client = TestClient(app)
    late = client.get(f"{URL}/one-late").json()["escalation"]
    assert late["overdue"] is True and late["due_at"] and late["escalated_at"] is None
    assert client.post(f"{URL}/one-manual/escalate", json={"reason": "Funds are moving now"}).status_code == 200
    manual = client.get(f"{URL}/one-manual").json()["escalation"]
    listed = next(a for a in client.get(URL).json()["items"] if a["id"] == "one-manual")["escalation"]
    assert manual == listed and manual["kind"] == "manual" and manual["reason"] == "Funds are moving now"
