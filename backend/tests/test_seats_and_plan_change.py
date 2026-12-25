"""S1.18.02 seats, S1.18.04 plan changes, S12.21.10 command centre. TEST FIXTURE users; no payment anywhere."""
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException

from app import command_centre, entitlements, seats
from app.auth import require_recent_authentication
from app.db import connect
from app.main import app
from test_case_bundle import MATE, OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, be

SEATS, PLANS = "/api/v1/admin/seats", "/api/v1/admin/entitlements"


@pytest.fixture()
def admin(client):  # noqa: F811
    app.dependency_overrides[require_recent_authentication] = lambda: True
    be(ADMIN)
    yield client
    app.dependency_overrides.pop(require_recent_authentication, None)


def person(db, uid, active=1, tenant="default", **more):
    row = {"id": uid, "email": f"{uid}@example.test", "display_name": uid, "password_salt": "x", "password_hash": "x", "role": "investigator", "is_active": active, "created_at": "2026", "updated_at": "2026", "tenant_id": tenant, **more}
    db.execute(f"INSERT INTO users ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))


def new_user(api):
    return api.post("/api/v1/auth/users", json={"email": f"{uuid.uuid4().hex}@example.test", "display_name": "New person", "password": "A-Long-Test-Password-2026!"})


def test_no_limit_by_default_and_the_limit_holds_at_every_door(admin):
    from app.signup import PENDING, ensure_schema
    assert admin.get(SEATS).json() | {"note": ""} == {"seats": None, "used": 1, "free": None, "over": False, "history": [], "note": ""}
    assert new_user(admin).status_code == 201
    with connect() as db:
        ensure_schema(db)
        person(db, "off", 0)
        person(db, "asks", 0, signup_status=PENDING)
        person(db, "far", 1, "other")
    s = admin.put(SEATS, json={"seats": 2}).json()
    assert (s["used"], s["free"], s["over"]) == (2, 0, False)
    assert new_user(admin).status_code == admin.patch("/api/v1/auth/users/off", json={"is_active": True}).status_code == admin.post("/api/v1/auth/signups/asks/approve").status_code == 409
    assert admin.patch(f"/api/v1/auth/users/{MATE['id']}", json={"is_active": True}).status_code == 200      # already active: needs no further seat
    assert admin.patch(f"/api/v1/auth/users/{MATE['id']}", json={"is_active": False}).status_code == 200
    assert admin.post("/api/v1/auth/signups/asks/approve").status_code == 200 and new_user(admin).status_code == 409
    assert admin.put(SEATS, json={"seats": None}).json()["seats"] is None and new_user(admin).status_code == 201


def test_a_lower_number_switches_nobody_off_and_history_stays(admin):
    new_user(admin)
    s = admin.put(SEATS, json={"seats": 1}).json()
    assert s["over"] and s["used"] == 2 and s["free"] == 0
    admin.put(SEATS, json={"seats": 1})
    s = admin.put(SEATS, json={"seats": 5}).json()
    assert [h["seats"] for h in s["history"]] == [5, 1] and all(h["set_by"] == ADMIN["email"] and h["set_at"] for h in s["history"])
    with connect() as db, pytest.raises(sqlite3.IntegrityError, match="append-only"):
        db.execute("DELETE FROM organisation_seats")
    for bad in (0, -1, 100001, "x"):
        assert admin.put(SEATS, json={"seats": bad}).status_code == 422
    be(OUTSIDER)
    assert admin.get(SEATS).json()["seats"] is None
    be(OWNER)
    assert admin.get(SEATS).status_code == admin.put(SEATS, json={"seats": 9}).status_code == 403


def test_two_at_once_cannot_take_the_last_seat(admin):
    admin.put(SEATS, json={"seats": 2})

    def join(i):
        try:
            with connect() as db:
                seats.take(db, "default")
                person(db, f"p{i}")
            return True
        except HTTPException:
            return False
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(join, range(8))) == 1


def test_a_plan_change_holds_at_once_and_nothing_is_lost(admin):
    uid, url = MATE["id"], f"{PLANS}/users/{MATE['id']}"
    admin.put(PLANS + "/free", json={"wallet_searches": 2, "transaction_searches": 5})
    admin.put(PLANS + "/pro", json={"wallet_searches": 10, "transaction_searches": 10})
    p = admin.get(url + "/change", params={"plan": "pro"}).json()
    assert p["change"] == "upgrade" and not p["downloads_now"] and p["downloads_after"] and p["history"] == []
    admin.put(url, json={"plan": "pro"})
    for _ in range(3):
        entitlements.finish(entitlements.reserve(MATE, "wallet_searches"), True)
    running = entitlements.reserve(MATE, "wallet_searches")
    assert entitlements.can_download({**MATE, "role": "investigator"})
    p = admin.get(url + "/change", params={"plan": "free"}).json()
    w = p["usage"]["wallet_searches"]
    assert p["change"] == "downgrade" and (w["used"], w["running"], w["limit_after"], w["left_after"], w["left_now"]) == (3, 1, 2, 0, 6) and p["downloads_after"] is False
    assert entitlements.snapshot(MATE)["plan"] == "pro"                       # the preview changes nothing
    admin.put(url, json={"plan": "free"})
    with pytest.raises(HTTPException) as stop:
        entitlements.reserve(MATE, "wallet_searches")
    assert stop.value.status_code == 429
    entitlements.finish(running, True)                                        # the running search is finished and counted
    assert entitlements.snapshot(MATE)["usage"]["wallet_searches"]["used"] == 4
    assert entitlements.current_plan(MATE) == "free"
    entitlements.finish(entitlements.reserve(MATE, "transaction_searches"), True)
    h = admin.get(url + "/change", params={"plan": "free"}).json()
    assert h["change"] == "none" and [(i["from"], i["to"], i["by"]) for i in h["history"]] == [("pro", "free", ADMIN["email"]), ("free", "pro", ADMIN["email"])]
    be({**MATE, "id": uid})
    mine = admin.get("/api/v1/entitlements/me/history").json()
    assert len(mine["items"]) == 2 and ADMIN["email"] not in str(mine)
    be(OWNER)
    assert admin.get("/api/v1/entitlements/me/history").json()["items"] == [] and admin.get(url + "/change", params={"plan": "free"}).status_code == 403
    be(OUTSIDER)
    assert admin.get(url + "/change", params={"plan": "free"}).status_code == 404


def test_the_command_centre_is_live_and_a_broken_part_is_unknown(admin, monkeypatch):
    url = "/api/v1/admin/command-centre"
    d = admin.get(url).json()
    areas = {a["key"]: a for a in d["areas"]}
    assert set(areas) == {"central", "users", "plans", "backups", "datasets", "health", "audit", "requests"} and all(a["available"] and a["figures"] and a["links"] for a in areas.values())
    figure = lambda a, name: next(f["value"] for f in a["figures"] if f["name"] == name)  # noqa: E731
    assert figure(areas["users"], "Active investigators") == 1 and figure(areas["users"], "Seats") == "no limit"
    admin.put(SEATS, json={"seats": 7})
    be(OWNER)
    assert admin.post("/api/v1/support", json={"topic": "question", "subject": "Help me", "body": "please help"}).status_code == 201 and admin.get(url).status_code == 403
    be(ADMIN)

    def broken(*a):
        raise RuntimeError("secret detail")
    monkeypatch.setattr(command_centre, "AREAS", tuple((k, t, ln, broken if k == "backups" else f) for k, t, ln, f in command_centre.AREAS))
    r = admin.get(url)
    areas = {a["key"]: a for a in r.json()["areas"]}
    assert figure(areas["users"], "Seats") == 7 and figure(areas["requests"], "Support requests waiting") == 1
    assert areas["backups"]["available"] is False and areas["backups"]["figures"] == [] and "unknown" in areas["backups"]["attention"][0] and "secret" not in r.text
    be(OUTSIDER)
    assert figure({a["key"]: a for a in admin.get(url).json()["areas"]}["users"], "Active investigators") == 0
