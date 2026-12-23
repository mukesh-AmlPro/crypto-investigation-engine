"""S11.5.01 workload: open work per holder, tenant-scoped, Super Admin only. TEST FIXTURE records."""
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import team_workload
from app.auth import get_current_user, initialize_auth_store
from app.case_management import initialize_case_store
from app.db import connect
from app.main import app

TODAY, OLD = date(2026, 12, 23), (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()


@pytest.fixture(autouse=True)
def data():
    initialize_case_store()
    initialize_auth_store()
    with connect() as db:
        team_workload.build(db, "default")
        for uid, active, tenant in (("w-a", 1, "default"), ("w-b", 1, "default"), ("w-gone", 0, "default"), ("w-idle-gone", 0, "default"), ("w-other", 1, "other")):
            db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) "
                       "VALUES (?,?,?,'x','x','investigator',?,'2026','2026',?)", (uid, uid + "@example.test", uid, active, tenant))
        cols = {r[1]: r for r in db.execute("PRAGMA table_info(cases)")}
        for cid, owner, assigned, status, priority, tenant in (
                ("C1", "w-a", "w-b", "open", "high", "default"), ("C2", "w-a", "", "pending_review", "low", "default"), ("C3", "w-a", None, "closed", "critical", "default"),
                ("C4", "w-gone", None, "in_progress", "medium", "default"), ("C5", "w-other", None, "open", "low", "other")):
            row = {"id": cid, "title": cid, "status": status, "priority": priority, "tenant_id": tenant, "owner_user_id": owner, "assigned_user_id": assigned}
            row |= {n: "2026" for n, c in cols.items() if n not in row and c[3] and c[4] is None}
            db.execute(f"INSERT INTO cases ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))
        for tid, cid, who, due, status in (("t1", "C1", "w-b", "2026-12-22", "open"), ("t2", "C1", "w-b", "2026-12-23", "open"), ("t3", "C1", "w-b", None, "open"),
                                           ("t4", "C1", "w-b", "2026-01-01", "done"), ("t5", "C1", None, "2026-01-01", "open"), ("t6", "C3", "w-a", "2026-01-01", "open")):
            db.execute("INSERT INTO case_tasks (id,case_id,title,kind,assignee_user_id,due_date,status,created_by,created_at,updated_at) VALUES (?,?,?,'task',?,?,?,'x','x','x')",
                       (tid, cid, tid, who, due, status))
        for aid, owner, assigned, sev, status in (("a1", "w-a", None, "critical", "open"), ("a2", "w-a", "w-b", "low", "open"), ("a3", "w-a", None, "high", "acknowledged"), ("a4", "w-a", None, "high", "resolved")):
            db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,assigned_user_id,watch_id,network,address,alert_type,severity,title,tx_hash,status,created_at,updated_at)
                          VALUES (?,'default',?,?,'w','bitcoin','x','t',?,'t',?,?,?,?)""", (aid, owner, assigned, sev, aid, status, OLD, OLD))


def test_work_counts_for_its_current_holder_only():
    with connect() as db:
        d = team_workload.build(db, "default", TODAY)
    by = {p["email"].split("@")[0]: [p[f] for f in team_workload.FIELDS] for p in d["people"]}
    assert by["w-b"] == [1, 0, 1, 3, 1, 1, 0]        # assigned case, three tasks of which one is late, one low alert
    assert by["w-a"] == [1, 1, 0, 0, 0, 2, 1]        # closed cases and their tasks are left out
    assert "w-other" not in by and "w-gone" not in by
    assert [p["email"] for p in d["unattended"]] == ["w-gone@example.test"]
    assert d["unassigned"]["open_tasks"] == 1 and d["unassigned"]["overdue_tasks"] == 1


def test_only_the_super_admin_sees_it():
    client = TestClient(app)
    user = {"id": "w-a", "email": "a@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}
    app.dependency_overrides[get_current_user] = lambda: user
    assert client.get("/api/v1/admin/workload").status_code == 403
    app.dependency_overrides[get_current_user] = lambda: {**user, "role": "super_admin"}
    assert "does not measure performance" in client.get("/api/v1/admin/workload").json()["note"]
