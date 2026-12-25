"""S11.9.05: organisation totals of cases. TEST FIXTURE cases."""
from datetime import datetime, timedelta, timezone

from app import case_throughput
from app.db import connect
from test_case_bundle import OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, be

NOW = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)
URL = "/api/v1/admin/case-throughput"


def add(db, cid, opened, closed=None, status=None, tenant="default", owner="analyst-1"):
    at = lambda days: None if days is None else (NOW - timedelta(days=days)).isoformat()  # noqa: E731
    db.execute("INSERT INTO cases (id,title,status,created_at,updated_at,closed_at,tenant_id,owner_user_id) VALUES (?,?,?,?,?,?,?,?)",
               (cid, "SECRET " + cid, status or ("closed" if closed is not None else "open"), at(opened), at(0), at(closed), tenant, owner))


def test_counts_time_and_age(client):  # noqa: F811
    with connect() as db:
        for i, (opened, closed) in enumerate([(30, 20), (30, 26), (40, 10), (12, 11), (50, 0)]):   # 10, 4, 30, 1 and 50 days
            add(db, f"C{i}", opened, closed)
        add(db, "old", 900, 800)                                   # closed before the shown months
        add(db, "wrong", 5, 9)                                     # closed before it was opened
        for cid, age, status in (("o1", 0, "open"), ("o2", 7.5, "pending_review"), ("o3", 8, "in_progress"), ("o4", 91.5, "open"), ("o5", 30.9, "open")):
            add(db, cid, age, status=status)
        add(db, "future", -3)
        add(db, "reopened", 45, 5, status="open")                  # a stale closing date does not make it closed
        add(db, "theirs", 3, 1, tenant="other")
        d = case_throughput.build(db, "default", 3, NOW)
    assert [m["month"] for m in d["months"]] == ["2026-10", "2026-11", "2026-12"]
    assert d["time_to_close"] == {"cases": 5, "median_days": 10.0, "shortest_days": 1.0, "longest_days": 50.0, "minimum_cases": 5}
    assert sum(m["closed"] for m in d["months"]) == 6 and d["closed_without_usable_dates"] == 1
    assert d["open_now"] == {"total": 7, "waiting_for_review": 1, "unknown_age": 1, "by_age": [
        {"age": "up to 7 days", "cases": 2}, {"age": "8 to 30 days", "cases": 2}, {"age": "31 to 90 days", "cases": 1}, {"age": "more than 90 days", "cases": 1}]}
    assert d["few_people"] is True


def test_few_closed_cases_give_no_time(client):  # noqa: F811
    with connect() as db:
        add(db, "one", 9, 2)
        t = case_throughput.build(db, "default", 6, NOW)["time_to_close"]
    assert t["cases"] == 1 and t["median_days"] is t["shortest_days"] is t["longest_days"] is None


def test_the_opening_comes_from_the_case_event_and_months_cross_a_year(client):  # noqa: F811
    with connect() as db:
        add(db, "moved", 1)
        db.execute("INSERT INTO case_events VALUES ('e1','moved','case_created','x','{}',?)", ((NOW - timedelta(days=100)).isoformat(),))
        assert case_throughput.build(db, "default", 6, NOW)["open_now"]["by_age"][3]["cases"] == 1
        assert case_throughput.build(db, "default", 2, datetime(2027, 1, 5, tzinfo=timezone.utc))["from_month"] == "2026-12"


def test_only_the_super_admin_and_no_person_is_named(client):  # noqa: F811
    with connect() as db:
        add(db, "mine", 3)
    be(OWNER)
    assert client.get(URL).status_code == 403
    be(ADMIN)
    r = client.get(URL)
    assert r.json()["open_now"]["total"] == 1 and "@" not in r.text and "SECRET" not in r.text and "analyst" not in r.text
    assert client.get(URL, params={"months": 25}).status_code == 422
    be(OUTSIDER)
    assert client.get(URL).json()["open_now"]["total"] == 0
