"""The label list must not read the whole table: the dashboard asks for it on every visit."""
import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import labels
from app.main import app

ADMIN = {"id": "a1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default"}
USER = {"id": "u1", "email": "user@example.test", "role": "investigator", "tenant_id": "t-list"}


@pytest.fixture()
def listing():
    def get(user, query=""):
        app.dependency_overrides[get_current_user] = lambda: user
        r = TestClient(app).get("/api/v1/labels" + query)
        assert r.status_code == 200, r.text
        return r.json()
    yield get
    app.dependency_overrides.pop(get_current_user, None)


def add(tenant, n):
    with connect() as db:
        return [labels.add_label(db, network="bitcoin", address=f"list-{tenant}-{i}", label=f"TEST FIXTURE {i}", category="other",
                                 classification="COMMUNITY LABEL", source="TEST FIXTURE", tenant_id=tenant)["address"] for i in range(n)]


def test_limit_zero_returns_the_lists_without_touching_the_database(listing, monkeypatch):
    monkeypatch.setattr(labels, "connect", lambda: pytest.fail("no label may be read"))
    d = listing(ADMIN, "?limit=0")
    assert d["items"] == [] and "mixer" in d["categories"] and "COMMUNITY LABEL" in d["classifications"]


def test_newest_first_for_both_roles_and_workspace_isolation(listing):
    own, shared = add("t-list", 3), add(None, 2)
    assert [i["address"] for i in listing(ADMIN, "?limit=2")["items"]] == shared[::-1]
    assert [i["address"] for i in listing(USER)["items"]] == own[::-1]


def test_queries_do_not_sort_or_scan_the_whole_table():
    add("t-list", 1)
    with connect() as db:
        def plan(sql, *params):
            return " ".join(r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, params))
        assert "TEMP B-TREE" not in plan(f"SELECT * FROM address_labels WHERE {labels.CURRENT_LABEL} ORDER BY rowid DESC LIMIT 5")
        assert "idx_labels_workspace" in plan(f"SELECT * FROM address_labels WHERE {labels.CURRENT_LABEL} AND (tenant_id IS NULL OR tenant_id=?) "
                                              "AND (review_status='approved' OR created_by=?) AND tenant_id=? ORDER BY retrieved_at DESC LIMIT 5",
                                              "t-list", "x", "t-list")
