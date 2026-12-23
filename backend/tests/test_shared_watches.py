"""S6.13.04 shared watchlists: view only, same tenant, revocable at once. TEST FIXTURE records."""
import json

from fastapi.testclient import TestClient

from app.db import connect
from app.intel import shared_watches
from app.main import app
from test_monitoring import INV, INV2, W, as_user, watch
from test_monitoring import setup as monitoring_setup  # noqa: F401

URL = "/api/v1/monitoring/shares"


def _as(user):
    as_user(user)
    return TestClient(app)


def _watch_with_alert():
    wid = watch(_as(INV))
    with connect() as db:
        shared_watches.ensure_schema(db)
        db.execute("UPDATE watchlist SET note='private note' WHERE id=?", (wid,))
        db.execute("""INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,details_json,tx_hash,status,created_at,updated_at)
                      VALUES ('al-1','default',?,?,'bitcoin',?,'flagged_inflow','high','Secret case AML-9','{"case":"AML-9"}','t1','open','2026-12-01T00:00:00+00:00','x')""", (INV["id"], wid, W))
    return wid


def test_a_teammate_sees_wallets_and_alerts_but_no_private_text():
    _watch_with_alert()
    assert _as(INV2).get(URL).json()["shared_with_me"] == []
    assert _as(INV).post(URL, json={"email": INV2["email"].upper()}).status_code == 201
    d = _as(INV2).get(URL).json()
    [w] = d["shared_with_me"]
    assert (w["address"], w["owner_email"], w["open_alerts"]) == (W, INV["email"], 1)
    assert w["recent_alerts"][0]["alert_type"] == "flagged_inflow"
    assert "private note" not in json.dumps(d) and "AML-9" not in json.dumps(d)
    assert d["shared_with"] == []                                   # sharing is one-way


def test_the_teammate_cannot_change_or_read_more():
    wid = _watch_with_alert()
    _as(INV).post(URL, json={"email": INV2["email"]})
    c = _as(INV2)
    assert c.get(f"/api/v1/monitoring/rules/{wid}").status_code == 404
    assert c.get("/api/v1/monitoring/alerts/al-1").status_code == 404
    assert c.patch("/api/v1/monitoring/alerts/al-1", json={"status": "resolved"}).status_code == 404
    assert c.delete(f"/api/v1/workspace/watchlist/{wid}").status_code == 404
    assert c.delete(f"{URL}/{INV2['id']}").status_code == 404       # only the owner ends a share


def test_later_wallets_are_included_bookmarks_are_not_and_removal_is_immediate():
    c = _as(INV)
    c.post(URL, json={"email": INV2["email"]})
    watch(c)
    c.post("/api/v1/workspace/watchlist", json={"network": "bitcoin", "address": "tb1-mark", "kind": "bookmark"})
    assert [w["address"] for w in _as(INV2).get(URL).json()["shared_with_me"]] == [W]
    assert _as(INV).delete(f"{URL}/{INV2['id']}").json()["shared_with"] == []
    assert _as(INV2).get(URL).json()["shared_with_me"] == []


def test_only_active_people_of_the_same_workspace_can_be_added():
    with connect() as db:
        for uid, active, tenant in (("sw-off", 0, "default"), ("sw-other", 1, "other")):
            db.execute("INSERT INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) "
                       "VALUES (?,?,?,'x','x','investigator',?,'2026','2026',?)", (uid, uid + "@example.test", uid, active, tenant))
    c = _as(INV)
    for email, code in (("sw-off@example.test", 400), ("sw-other@example.test", 400), ("nobody@example.test", 400), (INV["email"], 422), ("   ", 422)):
        assert c.post(URL, json={"email": email}).status_code == code, email
    assert c.post(URL, json={"email": INV2["email"]}).status_code == 201
    assert c.post(URL, json={"email": INV2["email"]}).status_code == 409
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='watchlist.shared'").fetchone()[0] == 1


def test_a_share_does_not_follow_a_person_to_another_workspace():
    _watch_with_alert()
    _as(INV).post(URL, json={"email": INV2["email"]})
    assert _as({**INV2, "tenant_id": "other"}).get(URL).json()["shared_with_me"] == []
