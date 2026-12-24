"""S8.19.09 authority referrals: append-only updates, follow-up reminders and who the next step waits on."""
import sqlite3
from datetime import date, timedelta

import pytest

from app.auth import get_current_user
from app.case_authority import referral_state, summarise
from app.db import connect
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "other-1", "email": "other@example.test", "display_name": "X", "role": "investigator", "tenant_id": "default", "is_active": True}
TODAY = date.today()


def _d(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


def _case(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Referral case"}).json()["id"]
    return cid, f"/api/v1/cases/{cid}/authority-referrals"


def _ref(**over):
    return {"authority": "Synthetic City Cyber Cell", "kind": "cybercrime_unit", "submitted_on": _d(40), "jurisdiction": "IN",
            "reference": "SYN-ACK-0001", "channel": "Online portal", "follow_up_days": 14, **over}


def test_referral_lifecycle_and_follow_up(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    r = client.post(url, json=_ref())
    assert r.status_code == 201, r.text
    ref = r.json()
    assert ref["state"]["status"] == "submitted" and ref["state"]["waiting_on"] == "authority"
    assert ref["state"]["follow_up_due_on"] == _d(26) and ref["state"]["overdue_days"] == 26
    rid = ref["id"]
    up = f"{url}/{rid}/updates"
    a = client.post(up, json={"occurred_on": _d(35), "kind": "acknowledged", "summary": "Portal acknowledgement email", "reference": "FIR-SYN-77"})
    assert a.status_code == 201 and a.json()["state"]["references"] == ["SYN-ACK-0001", "FIR-SYN-77"]
    q = client.post(up, json={"occurred_on": _d(10), "kind": "information_requested", "summary": "Asked for bank statement"}).json()
    assert q["state"]["waiting_on"] == "case_team" and q["state"]["follow_up_due_on"] is None and q["state"]["overdue_days"] == 0
    d = client.get(url).json()
    assert d["summary"]["reply_needed"] == [{"referral_id": rid, "authority": "Synthetic City Cyber Cell", "requested_on": _d(10)}]
    assert d["summary"]["follow_up_overdue"] == []
    p = client.post(up, json={"occurred_on": _d(2), "kind": "information_provided", "summary": "Statement sent by email"}).json()
    assert p["state"]["waiting_on"] == "authority" and p["state"]["follow_up_due_on"] == (TODAY + timedelta(days=12)).isoformat()
    c = client.post(up, json={"occurred_on": _d(1), "kind": "closed", "summary": "Matter transferred, closed locally"}).json()
    assert c["state"]["open"] is False and c["state"]["status"] == "closed" and c["state"]["update_count"] == 4
    assert client.post(up, json={"occurred_on": _d(0), "kind": "follow_up_sent", "summary": "Chased"}).status_code == 409
    d = client.get(url).json()
    assert d["summary"]["open"] == 0 and d["summary"]["closed"] == 1 and d["summary"]["by_status"] == {"closed": 1}
    assert "does not file, submit or contact" in d["note"]
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{cid}/events").json()]
    assert events.count("authority_referral_recorded") == 1 and events.count("authority_update_recorded") == 4


def test_overdue_summary_withdrawal_and_append_only(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    old = client.post(url, json=_ref(authority="Synthetic Police A", kind="police", submitted_on=_d(90), follow_up_days=30)).json()
    new = client.post(url, json=_ref(authority="Synthetic Regulator B", kind="regulator", submitted_on=_d(5), reference="")).json()
    s = client.get(url).json()["summary"]
    assert [x["authority"] for x in s["follow_up_overdue"]] == ["Synthetic Police A"] and s["follow_up_overdue"][0]["overdue_days"] == 60
    assert new["state"]["references"] == [] and new["state"]["overdue_days"] == 0
    client.post(f"{url}/{old['id']}/updates", json={"occurred_on": _d(3), "kind": "follow_up_sent", "summary": "Emailed the station"})
    assert client.get(url).json()["summary"]["follow_up_overdue"] == []
    assert client.post(f"{url}/{new['id']}/retract", json={"r": 1}).status_code == 422
    w = client.post(f"{url}/{new['id']}/retract", json={"reason": "Recorded on the wrong case"})
    assert w.status_code == 200 and w.json()["state"]["status"] == "withdrawn"
    assert client.post(f"{url}/{new['id']}/retract", json={"reason": "again"}).status_code == 409
    assert client.post(f"{url}/{new['id']}/updates", json={"occurred_on": _d(1), "kind": "acknowledged", "summary": "late"}).status_code == 409
    assert client.post(f"{url}/missing/updates", json={"occurred_on": _d(1), "kind": "acknowledged", "summary": "x y"}).status_code == 404
    s = client.get(url).json()["summary"]
    assert s["withdrawn"] == 1 and s["open"] == 1
    with connect() as db:
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("UPDATE case_authority_updates SET summary='changed'")
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("DELETE FROM case_authority_updates")


def test_validation(client, monkeypatch):
    _, url = _case(client, monkeypatch)
    for bad in [_ref(kind="bank"), _ref(authority=" "), _ref(submitted_on="2999-01-01"), _ref(submitted_on="2026-02-30"),
                _ref(jurisdiction="India"), _ref(follow_up_days=0), _ref(follow_up_days=400), {**_ref(), "extra": 1}]:
        assert client.post(url, json=bad).status_code == 422, bad
    rid = client.post(url, json=_ref(submitted_on=_d(10))).json()["id"]
    up = f"{url}/{rid}/updates"
    for bad in [{"occurred_on": _d(11), "kind": "acknowledged", "summary": "before submission"},
                {"occurred_on": "2999-01-01", "kind": "acknowledged", "summary": "future"},
                {"occurred_on": _d(1), "kind": "freeze_ordered", "summary": "not a kind"},
                {"occurred_on": _d(1), "kind": "acknowledged", "summary": "x"},
                {"occurred_on": _d(1), "kind": "information_provided", "summary": "no request recorded yet"}]:
        assert client.post(up, json=bad).status_code == 422, bad


def test_access_controls(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    rid = client.post(url, json=_ref()).json()["id"]
    client.post(f"/api/v1/cases/{cid}/members", json={"email": "analyst@example.test", "access": "viewer"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.get(url).status_code == 404
    assert client.post(url, json=_ref()).status_code == 404
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert client.get(url).status_code == 200
    assert client.post(url, json=_ref()).status_code in (403, 404)
    assert client.post(f"{url}/{rid}/updates", json={"occurred_on": _d(1), "kind": "acknowledged", "summary": "viewer try"}).status_code in (403, 404)
    assert client.post(f"{url}/{rid}/retract", json={"reason": "viewer try"}).status_code in (403, 404)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    other_cid = client.post("/api/v1/cases", json={"title": "Second"}).json()["id"]
    assert client.post(f"/api/v1/cases/{other_cid}/authority-referrals/{rid}/updates",
                       json={"occurred_on": _d(1), "kind": "acknowledged", "summary": "cross case"}).status_code == 404


def test_state_is_pure_and_orders_by_date():
    ref = {"submitted_on": "2026-01-01", "follow_up_days": 10, "reference": "", "withdrawn_at": None}
    ups = [{"occurred_on": "2026-01-20", "created_at": "b", "kind": "under_investigation", "reference": ""},
           {"occurred_on": "2026-01-05", "created_at": "a", "kind": "information_requested", "reference": "R1"}]
    s = referral_state(ref, ups, date(2026, 2, 5))
    assert s["status"] == "under_investigation" and s["follow_up_due_on"] == "2026-01-30" and s["overdue_days"] == 6 and s["references"] == ["R1"]
    out = summarise([{"id": "1", "authority": "A", "state": s}])
    assert out["by_status"] == {"under_investigation": 1} and out["follow_up_overdue"][0]["overdue_days"] == 6
