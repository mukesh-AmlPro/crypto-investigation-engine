"""S1.18.03: a person can take a copy of their own account records, and nobody else's."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from app.account_export import MAX_ROWS, NOT_INCLUDED, TABLES
from app.auth import get_current_user, require_recent_authentication
from app.db import connect
from app.main import app

ME = {"id": "admin-1", "email": "admin@example.test", "display_name": "Me", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {**ME, "id": "other-1", "email": "other@example.test"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: ME)
    monkeypatch.setitem(app.dependency_overrides, require_recent_authentication, lambda: True)
    return TestClient(app)


def _watch(client, note, address):
    r = client.post("/api/v1/workspace/watchlist", json={"network": "ethereum", "address": address, "note": note})
    assert r.status_code == 201, r.text


def test_own_records_only_and_it_is_audited(client, monkeypatch):
    _watch(client, "MINE", "0x" + "1" * 40)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    _watch(client, "THEIRS", "0x" + "2" * 40)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: ME)
    r = client.get("/api/v1/account/export")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert [w["note"] for w in d["records"]["watchlist"]] == ["MINE"] and "THEIRS" not in r.text and d["not_included"] == NOT_INCLUDED
    with connect() as db:
        row = db.execute("SELECT * FROM audit_log WHERE action='account.data_exported'").fetchone()
    assert row is not None


def test_no_secret_column_is_ever_named():
    columns = " ".join(c for _, c, _ in TABLES.values())
    assert not re.search(r"password|hash|secret|salt|token|code|snapshot|graph", columns.replace("alert_id", ""))
    assert "SELECT *" not in open(__import__("app.account_export").account_export.__file__).read()


def test_every_column_exists(client):
    client.get("/api/v1/workspace/watchlist")
    with connect() as db:
        for table, (who, columns, newest) in TABLES.items():
            have = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
            later = {"organization", "terms_accepted_at", "terms_version"}  # added by the sign-up module
            assert not have or {who, newest, *columns.split(",")} - later <= have, table


def test_a_long_list_says_that_it_was_cut(client, monkeypatch):
    monkeypatch.setattr("app.account_export.MAX_ROWS", 1)
    for n in "12":
        _watch(client, n, "0x" + n * 40)
    d = client.get("/api/v1/account/export").json()
    assert len(d["records"]["watchlist"]) == 1 and d["cut_short"] == ["watchlist: only the newest 1 records"]
    assert MAX_ROWS == 5000 and json.dumps(d)


def test_needs_a_fresh_confirmation_and_a_session(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: ME)
    app.dependency_overrides.pop(require_recent_authentication, None)
    assert TestClient(app).get("/api/v1/account/export").status_code in (401, 403)
    monkeypatch.delitem(app.dependency_overrides, get_current_user)
    assert TestClient(app).get("/api/v1/account/export").status_code == 401
