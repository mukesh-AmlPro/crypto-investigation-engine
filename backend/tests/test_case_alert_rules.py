"""S6.18.02 case-specific alert deadlines and escalation. TEST FIXTURE cases and alerts; e-mail is captured, never sent."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import team_workload
from app.case_members import ensure_schema as ensure_members
from app.db import connect
from app.intel import alert_escalation as esc
from app.main import app
from test_alert_escalation import NOW, _alert, mail  # noqa: F401
from test_monitoring import INV, INV2, SUPER, as_user
from test_monitoring import setup as monitoring_setup  # noqa: F401

CASE, URL = "AML-1", "/api/v1/cases/AML-1/alert-rule"
MATE = {**INV2, "id": "mate", "email": "mate@example.test"}
FOREIGN = {**INV2, "id": "foreign", "email": "foreign@example.test", "tenant_id": "tenant-2"}
client = TestClient(app)


@pytest.fixture(autouse=True)
def records(mail):  # noqa: F811
    with connect() as db:
        ensure_members(db)
        for u, active in ((MATE, 1), (FOREIGN, 1), ({**MATE, "id": "gone", "email": "gone@example.test"}, 0)):
            db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) "
                       "VALUES (?,?,'u','x','x','investigator',?,'2026','2026',?)", (u["id"], u["email"], active, u["tenant_id"]))
            db.execute("INSERT INTO notification_prefs (user_id,email_enabled,min_severity,updated_at) VALUES (?,1,'low','x')", (u["id"],))
        for cid, tenant in ((CASE, "default"), ("AML-2", "default"), ("AML-9", "tenant-2")):
            db.execute("INSERT INTO cases (id,title,network,status,created_at,updated_at,tenant_id,owner_user_id) VALUES (?,?,'bitcoin','open','2026','2026',?,?)",
                       (cid, cid, tenant, INV["id"] if tenant == "default" else FOREIGN["id"]))
        for uid in ("mate", "gone"):
            db.execute("INSERT INTO case_members VALUES (?,?,'viewer','x','x')", (CASE, uid))
    as_user(INV)
    return mail


def link(*ids, case=CASE):
    with connect() as db:
        db.executemany("UPDATE monitor_alerts SET case_id=? WHERE id=?", [(case, i) for i in ids])


def save(status=200, **body):
    r = client.put(URL, json={"ack_hours": 1, **body})
    assert r.status_code == status, r.text
    return r.json()


def test_case_deadline_and_person_apply_only_to_covered_alerts_in_the_case(records):
    save(min_severity="medium", person_email="MATE@example.test")
    for name, severity, hours in (("m-late", "medium", 2), ("m-new", "medium", 0.5), ("low-old", "low", 90), ("outside", "medium", 90), ("c-out", "critical", 2), ("h-in", "high", 2)):
        _alert(name, severity, hours)
    link("m-late", "m-new", "low-old", "h-in")
    overdue = {a["id"] for a in client.get("/api/v1/monitoring/alerts", params={"overdue": True}).json()["items"]}
    assert overdue == {"m-late", "h-in"}
    with connect() as db:
        assert next(p for p in team_workload.build(db, "default")["people"] if p["email"] == INV["email"])["overdue_alerts"] == 2
    assert esc.escalate_overdue(NOW)["escalated"] == 2 and esc.escalate_overdue(NOW)["escalated"] == 0
    letter = next(body for to, _, body in records if to == "mate@example.test")
    assert "within 1 hours (this case's deadline)" in letter and "case AML-1" in letter and "m-late" in letter
    shown = {a["id"]: a["escalation"] for a in client.get(URL).json()["alerts"]}
    assert shown["m-late"]["escalated_at"] and shown["m-new"]["due_at"] and shown["low-old"]["due_at"] is None
    with connect() as db:
        row = db.execute("SELECT details_json FROM audit_log WHERE action='monitoring.alert_escalated' AND target_id='m-late'").fetchone()
    assert '"escalation_person": "mate@example.test"' in row[0]


def test_a_longer_case_deadline_delays_and_uncovered_severities_keep_the_default():
    save(ack_hours=48, min_severity="critical")
    for name, severity, hours in (("crit", "critical", 30), ("high", "high", 30), ("crit-late", "critical", 49)):
        _alert(name, severity, hours)
    link("crit", "high", "crit-late")
    assert {a["id"] for a in client.get("/api/v1/monitoring/alerts", params={"overdue": True}).json()["items"]} == {"high", "crit-late"}


def test_the_python_and_sql_deadlines_agree():
    save(ack_hours=3, min_severity="high")
    names = []
    for severity in ("low", "medium", "high", "critical"):
        for hours in (2.9, 3.1, 3.9, 4.1, 23.9, 24.1):
            for case in (None, CASE, "AML-2"):
                names.append(f"{severity}-{hours}-{case}")
                _alert(names[-1], severity, hours)
                if case:
                    link(names[-1], case=case)
    clause, params = esc.overdue_clause(NOW)
    with connect() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM monitor_alerts")]
        late = {r[0] for r in db.execute(f"SELECT id FROM monitor_alerts WHERE {clause}", params)}
        states = esc.for_alerts(db, rows, now=NOW)
    assert late == {i for i, s in states.items() if s["overdue"]} and 0 < len(late) < len(names)


def test_alert_page_keeps_one_cutoff_when_an_alert_falls_due_during_the_read(monkeypatch):
    from app.intel import monitoring

    save(ack_hours=3, min_severity="high")
    _alert("crossing-case", "high", 2.9)
    _alert("crossing-default", "critical", 3.9)
    _alert("already-late", "critical", 5)
    link("crossing-case")

    class Clock(datetime):
        reads = 0

        @classmethod
        def now(cls, tz=None):
            cls.reads += 1
            return NOW if cls.reads == 1 else NOW + timedelta(minutes=8)

    monkeypatch.setattr(esc, "datetime", Clock)
    monkeypatch.setattr(monitoring, "datetime", Clock)
    page = client.get("/api/v1/monitoring/alerts").json()
    late = {a["id"] for a in page["items"] if a["escalation"]["overdue"]}
    assert late == {"already-late"}
    assert page["overdue_count"] == len(late)
    # A fresh read picks up both deadlines that have since passed.
    updated = client.get("/api/v1/monitoring/alerts", params={"overdue": True}).json()
    assert updated["overdue_count"] == 3
    assert {a["id"] for a in updated["items"]} == {"crossing-case", "crossing-default", "already-late"}
    assert all(a["escalation"]["overdue"] for a in updated["items"])


def test_closed_cases_stop_escalating_and_reopening_resumes(records):
    save(person_email="mate@example.test")
    _alert("a", "critical", 9)
    _alert("b", "critical", 9)
    link("a")
    link("b", case="AML-2")
    with connect() as db:
        db.execute("UPDATE cases SET status='closed'")
    assert esc.escalate_overdue(NOW) == {"escalated": 0, "emails": 0} and records == []
    d = client.get(URL).json()
    assert d["closed"] and not d["can_edit"] and not d["alerts"][0]["escalation"]["overdue"]
    save(409)
    assert client.post(f"/api/v1/cases/{CASE}/alerts/a/acknowledge").status_code == 409
    with connect() as db:
        db.execute("UPDATE cases SET status='open'")
    assert esc.escalate_overdue(NOW)["escalated"] == 2


@pytest.mark.parametrize("email", ["foreign@example.test", "gone@example.test", "inv2@example.test", "nobody@example.test"])
def test_only_an_active_member_who_can_open_the_case_can_be_chosen(email):
    d = save(422, person_email=email)
    assert d["detail"] == "Choose an active member of your organisation who can open this case"
    assert client.get(URL).json()["rule"] is None
    assert client.get(URL).json()["people"] == ["admin@example.test", "inv@example.test", "mate@example.test"]


@pytest.mark.parametrize("change", ["DELETE FROM case_members WHERE user_id='mate'", "UPDATE users SET is_active=0 WHERE id='mate'",
                                    "UPDATE users SET tenant_id='tenant-2' WHERE id='mate'", "UPDATE notification_prefs SET email_enabled=0 WHERE user_id='mate'"])
def test_someone_who_lost_access_or_turned_email_off_is_told_nothing(records, change):
    save(person_email="mate@example.test")
    _alert("a", "high", 5)
    link("a")
    with connect() as db:
        db.execute(change)
    assert esc.escalate_overdue(NOW)["escalated"] == 1
    assert "mate@example.test" not in {to for to, _, _ in records}
    assert client.get(URL).json()["rule"]["person_can_open"] is ("notification_prefs" in change)


def test_access_to_the_rule_and_acknowledging_from_the_case():
    _alert("a", "high", 1, owner=SUPER["id"])
    _alert("elsewhere", "high", 1)
    link("a")
    link("elsewhere", case="AML-2")
    save(person_email="")
    for user in (INV2, FOREIGN):
        as_user(user)
        assert client.get(URL).status_code == 404 and client.delete(URL).status_code == 404
        save(404)
        assert client.post(f"/api/v1/cases/{CASE}/alerts/a/acknowledge").status_code == 404
    as_user(MATE)        # a viewer reads, and may acknowledge only as the escalation person
    d = client.get(URL).json()
    assert d["alerts"][0]["id"] == "a" and not d["can_edit"] and d["people"] == [] and not d["can_acknowledge"]
    save(404)
    assert client.post(f"/api/v1/cases/{CASE}/alerts/a/acknowledge").status_code == 403
    as_user(INV)
    save(person_email="mate@example.test")
    as_user(MATE)
    assert client.post(f"/api/v1/cases/{CASE}/alerts/elsewhere/acknowledge").status_code == 404
    assert client.post(f"/api/v1/cases/{CASE}/alerts/a/acknowledge").json()["alerts"][0]["status"] == "acknowledged"
    assert client.post(f"/api/v1/cases/{CASE}/alerts/a/acknowledge").status_code == 409
    as_user(INV)
    assert client.delete(URL).json()["rule"] is None and client.delete(URL).status_code == 404
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{CASE}/events").json()]
    assert events.count("alert_rule_saved") == 2 and {"alert_rule_removed", "alert_acknowledged"} <= set(events)


def test_alerts_added_to_a_case_with_a_rule_wait_for_an_acknowledgement():
    with connect() as db:
        db.execute("UPDATE cases SET subject_address='tb1'")
    _alert("covered", "high", 1)
    _alert("low", "low", 1)
    save()
    for name in ("covered", "low"):
        assert client.post(f"/api/v1/monitoring/alerts/{name}/group", json={"case_id": CASE}).status_code == 201
    assert {a["id"]: a["status"] for a in client.get(URL).json()["alerts"]} == {"covered": "open", "low": "acknowledged"}


@pytest.mark.parametrize("body", [{"ack_hours": 0}, {"ack_hours": 169}, {"ack_hours": "nan"}, {"min_severity": "none"}, {"extra": 1}])
def test_unusable_rules_are_refused(body):
    save(422, **body)


def test_the_rule_needs_a_session():
    app.dependency_overrides.clear()
    assert client.get(URL).status_code == 401
