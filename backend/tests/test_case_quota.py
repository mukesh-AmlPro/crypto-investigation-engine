"""S1.18.06: a limit of searches for one case. TEST FIXTURE users and cases."""
import pytest
from fastapi import HTTPException

from app.db import connect
from app.entitlements import finish, reserve
from app.request_context import work_case_var
from test_case_bundle import MATE, OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, STRANGER, be

TX = "0x" + "a" * 64


@pytest.fixture()
def case(client):  # noqa: F811
    be(OWNER)
    return client.post("/api/v1/cases", json={"title": "Quota case"}).json()["id"]


def put(api, cid, n):
    return api.put(f"/api/v1/cases/{cid}/search-limit", json={"max_searches": n})


def counts(cid=None):
    with connect() as db:
        return [tuple(r) for r in db.execute("SELECT status, case_id FROM search_usage ORDER BY id")]


def test_off_by_default_and_only_owner_or_super_admin_set_it(client, case):  # noqa: F811
    d = client.get(f"/api/v1/cases/{case}/search-limit").json()
    assert d["limit"] is None and d["used"] == 0 and d["remaining"] is None and d["can_set"]
    for _ in range(3):
        finish(reserve(OWNER, "wallet_searches", case_id=case), True)
    assert put(client, case, 4).json()["remaining"] == 1
    for bad in (0, -1, 100001, "x"):
        assert put(client, case, bad).status_code == 422
    client.post(f"/api/v1/cases/{case}/members", json={"email": MATE["email"], "access": "editor"})
    be(MATE)
    assert client.get(f"/api/v1/cases/{case}/search-limit").json()["can_set"] is False and put(client, case, 99).status_code == 403
    for user in (STRANGER, OUTSIDER):
        be(user)
        assert put(client, case, 99).status_code == client.get(f"/api/v1/cases/{case}/search-limit").status_code == 404
    be(ADMIN)
    assert put(client, case, None).json()["limit"] is None
    be(OWNER)
    events = [e["details"] for e in client.get(f"/api/v1/cases/{case}/events").json() if e["event_type"] == "search_limit_changed"]
    assert events == [{"from": None, "to": 4}, {"from": 4, "to": None}]


def test_the_limit_holds_for_everyone_and_failed_searches_are_given_back(client, case):  # noqa: F811
    put(client, case, 2)
    finish(reserve(OWNER, "wallet_searches", case_id=case), False)
    finish(reserve(OWNER, "wallet_searches", case_id=case), True)
    running = reserve({**OWNER, "role": "super_admin"}, "transaction_searches", case_id=case)      # a search that is still running takes a place
    with pytest.raises(HTTPException) as stop:
        reserve({**OWNER, "role": "super_admin"}, "wallet_searches", case_id=case)
    assert stop.value.status_code == 429 and stop.value.detail["code"] == "case_search_limit_reached" and stop.value.detail["used"] == 2
    finish(running, False)
    finish(reserve({**OWNER, "role": "super_admin"}, "wallet_searches", case_id=case), True)
    assert counts() == [("released", case), ("consumed", case), ("released", case), ("consumed", case)]
    finish(reserve(OWNER, "wallet_searches"), True)                    # work that names no case is not stopped
    assert counts()[-1] == ("consumed", None)


def test_the_request_names_the_case_and_access_is_checked(client, case, monkeypatch):  # noqa: F811
    from app.intel import routes
    seen = []

    async def fake(network, address, pages, tenant):
        seen.append(work_case_var.get())
        return {"address": address, "labels": [], "counterparties": []}
    monkeypatch.setattr(routes, "build_profile", fake)
    monkeypatch.setattr(routes, "profile_label_ids", lambda r: set())
    get = lambda **h: client.get("/api/v1/intel/wallet/ethereum/0x" + "1" * 40, headers=h)  # noqa: E731
    put(client, case, 1)
    assert get(**{"X-AMLPro-Case": case}).status_code == 200
    r = get(**{"X-AMLPro-Case": case})
    assert r.status_code == 429 and "limit of 1 search." in r.json()["detail"]["message"] and seen == [case]   # no provider work after the limit
    assert get().status_code == 200 and seen[-1] == ""
    be(STRANGER)
    refused, missing = get(**{"X-AMLPro-Case": case}), get(**{"X-AMLPro-Case": "AML-20260101-00000000"})
    assert refused.status_code == missing.status_code == 409 and refused.json() == missing.json() and len(seen) == 2
    assert counts() == [("consumed", case), ("consumed", None)]


def test_searches_that_the_case_starts_are_counted(client, case, monkeypatch):  # noqa: F811
    from app.intel import trace as trace_module

    async def empty(*a, **k):
        return {"dead_ends": {}, "summary": {}}
    monkeypatch.setattr(trace_module, "trace", empty)
    put(client, case, 1)
    start = lambda: client.post(f"/api/v1/cases/{case}/pursuit", json={"network": "ethereum", "address": "0x" + "1" * 40})  # noqa: E731
    assert start().status_code == 201 and start().status_code == 429
    entry = client.post(f"/api/v1/cases/{case}/losses", json={"occurred_on": "2026-01-01", "asset": "ETH", "network": "ethereum", "tx_hash": TX, "amount": "1", "basis": "confirmed"}).json()["id"]
    assert client.post(f"/api/v1/cases/{case}/losses/{entry}/verify").status_code == 429
    assert counts() == [("consumed", case)]


def test_an_older_usage_table_gets_the_column(client):  # noqa: F811
    from app import entitlements
    with connect() as db:
        entitlements.ensure_schema(db)
        db.execute("DROP INDEX idx_search_usage_case")
        db.execute("ALTER TABLE search_usage DROP COLUMN case_id")
        entitlements.ensure_schema(db)
        assert "case_id" in {r[1] for r in db.execute("PRAGMA table_info(search_usage)")}
