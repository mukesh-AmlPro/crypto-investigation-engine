"""S8.19.16 counsel referrals: client consent, exhibits shared, append-only updates and follow-up reminders."""
import sqlite3
from datetime import date, timedelta

import pytest

from app.auth import get_current_user
from app.case_counsel import counsel_state, shared_status, summarise
from app.db import connect
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "other-1", "email": "other@example.test", "display_name": "X", "role": "investigator", "tenant_id": "default", "is_active": True}
TODAY = date.today()
TX = "0x" + "cd" * 32


def _d(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


def _case(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Counsel case"}).json()["id"]
    return cid, f"/api/v1/cases/{cid}/counsel-referrals"


def _exhibit(client, cid, title="Loss transaction"):
    link = client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "ethereum", "reference": TX, "note": "victim loss"})
    if link.status_code != 201:   # same transaction already linked
        link_id = next(x["id"] for x in client.get(f"/api/v1/cases/{cid}/links").json()["items"] if x["reference"] == TX)
    else:
        link_id = link.json()["id"]
    r = client.post(f"/api/v1/cases/{cid}/exhibits", json={"kind": "transaction", "target_id": link_id, "title": title,
                                                          "source": "client", "obtained_on": _d(60)})
    assert r.status_code == 201, r.text
    return r.json()


def _ref(**over):
    return {"counsel": "Synthetic Recovery LLP", "purpose": "civil_recovery", "referred_on": _d(30), "consent_on": _d(31),
            "consent_method": "signed_letter", "jurisdiction": "GB", "reference": "SYN-MATTER-1", "follow_up_days": 14, **over}


def test_referral_lifecycle_consent_and_shared_exhibits(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    ex = _exhibit(client, cid)
    listing = client.get(url).json()
    assert listing["exhibits"] == [{"number": 1, "label": "EX-001", "title": "Loss transaction"}]
    r = client.post(url, json=_ref(exhibits=[1]))
    assert r.status_code == 201, r.text
    ref = r.json()
    assert ref["shared_exhibits"] == [{"exhibit_id": ex["id"], "label": "EX-001", "title": "Loss transaction", "withdrawn_since_shared": False}]
    assert ref["consent_on"] == _d(31) and ref["consent_method"] == "signed_letter"
    assert ref["state"]["status"] == "referred" and ref["state"]["waiting_on"] == "counsel"
    assert ref["state"]["follow_up_due_on"] == _d(16) and ref["state"]["overdue_days"] == 16
    rid = ref["id"]
    up = f"{url}/{rid}/updates"
    # advice cannot be recorded before counsel accepted
    assert client.post(up, json={"occurred_on": _d(20), "kind": "advice_received", "summary": "Advice note arrived"}).status_code == 422
    assert client.post(up, json={"occurred_on": _d(28), "kind": "conflict_check", "summary": "Conflict check started"}).status_code == 201
    a = client.post(up, json={"occurred_on": _d(25), "kind": "accepted", "summary": "Engagement letter received", "reference": "LLP-REF-9"}).json()
    assert a["state"]["references"] == ["SYN-MATTER-1", "LLP-REF-9"]
    q = client.post(up, json={"occurred_on": _d(10), "kind": "information_requested", "summary": "Asked for exchange statement"}).json()
    assert q["state"]["waiting_on"] == "case_team" and q["state"]["follow_up_due_on"] is None
    s = client.get(url).json()["summary"]
    assert s["reply_needed"] == [{"referral_id": rid, "counsel": "Synthetic Recovery LLP", "requested_on": _d(10)}]
    client.post(up, json={"occurred_on": _d(8), "kind": "information_provided", "summary": "Statement sent"})
    client.post(up, json={"occurred_on": _d(5), "kind": "advice_received", "summary": "Written advice on recovery options"})
    f = client.post(up, json={"occurred_on": _d(2), "kind": "action_filed", "summary": "Counsel reports a claim was issued"}).json()
    assert f["state"]["advice_received"] == 1 and f["state"]["actions_filed"] == 1 and f["state"]["waiting_on"] == "counsel"
    c = client.post(up, json={"occurred_on": _d(1), "kind": "closed", "summary": "Instruction complete"}).json()
    assert c["state"]["open"] is False and c["state"]["update_count"] == 7
    assert client.post(up, json={"occurred_on": _d(0), "kind": "follow_up_sent", "summary": "Chased"}).status_code == 409
    d = client.get(url).json()
    assert d["summary"]["closed"] == 1 and d["summary"]["by_status"] == {"closed": 1}
    assert "gives no legal advice" in d["note"]
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{cid}/events").json()]
    assert events.count("counsel_referral_recorded") == 1 and events.count("counsel_update_recorded") == 7


def test_withdrawn_exhibit_flag_overdue_withdrawal_and_append_only(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    ex = _exhibit(client, cid)
    old = client.post(url, json=_ref(exhibits=[1], referred_on=_d(80), consent_on=_d(80), follow_up_days=30)).json()
    new = client.post(url, json=_ref(counsel="Synthetic Advocates", purpose="advice", referred_on=_d(3), consent_on=_d(4), reference="")).json()
    s = client.get(url).json()["summary"]
    assert [x["counsel"] for x in s["follow_up_overdue"]] == ["Synthetic Recovery LLP"] and s["follow_up_overdue"][0]["overdue_days"] == 50
    assert s["tell_counsel_exhibit_withdrawn"] == []
    client.post(f"/api/v1/cases/{cid}/exhibits/{ex['id']}/retract", json={"reason": "Wrong transaction"})
    d = client.get(url).json()
    assert d["summary"]["tell_counsel_exhibit_withdrawn"] == [{"referral_id": old["id"], "counsel": "Synthetic Recovery LLP", "exhibits": ["EX-001"]}]
    assert d["exhibits"] == []
    assert client.post(url, json=_ref(exhibits=[1])).status_code == 422      # withdrawn exhibit cannot be shared
    w = client.post(f"{url}/{new['id']}/retract", json={"reason": "Recorded on the wrong case"})
    assert w.status_code == 200 and w.json()["state"]["status"] == "withdrawn"
    assert client.post(f"{url}/{new['id']}/retract", json={"reason": "again"}).status_code == 409
    assert client.post(f"{url}/{new['id']}/updates", json={"occurred_on": _d(1), "kind": "accepted", "summary": "late"}).status_code == 409
    assert client.post(f"{url}/missing/updates", json={"occurred_on": _d(1), "kind": "accepted", "summary": "x y"}).status_code == 404
    client.post(f"{url}/{old['id']}/updates", json={"occurred_on": _d(1), "kind": "follow_up_sent", "summary": "Emailed counsel"})
    s = client.get(url).json()["summary"]
    assert s["withdrawn"] == 1 and s["open"] == 1 and s["follow_up_overdue"] == []
    with connect() as db:
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("UPDATE case_counsel_updates SET summary='changed'")
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("DELETE FROM case_counsel_updates")


def test_validation(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    _exhibit(client, cid)
    for bad in [_ref(purpose="freeze_now"), _ref(counsel=" "), _ref(referred_on="2999-01-01"), _ref(referred_on="2026-02-30"),
                _ref(consent_on=_d(29)), _ref(consent_on="2999-01-01"), _ref(consent_method="assumed"), {k: v for k, v in _ref().items() if k != "consent_on"},
                _ref(jurisdiction="UK1"), _ref(follow_up_days=0), _ref(follow_up_days=400), _ref(exhibits=[2]), _ref(exhibits=[1, 1]),
                {**_ref(), "extra": 1}]:
        assert client.post(url, json=bad).status_code == 422, bad
    rid = client.post(url, json=_ref(referred_on=_d(10), consent_on=_d(10))).json()["id"]
    up = f"{url}/{rid}/updates"
    for bad in [{"occurred_on": _d(11), "kind": "accepted", "summary": "before referral"},
                {"occurred_on": "2999-01-01", "kind": "accepted", "summary": "future"},
                {"occurred_on": _d(1), "kind": "freeze_ordered", "summary": "not a kind"},
                {"occurred_on": _d(1), "kind": "accepted", "summary": "x"},
                {"occurred_on": _d(1), "kind": "information_provided", "summary": "no request recorded yet"},
                {"occurred_on": _d(1), "kind": "action_filed", "summary": "not accepted yet"}]:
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
    assert client.post(f"{url}/{rid}/updates", json={"occurred_on": _d(1), "kind": "accepted", "summary": "viewer try"}).status_code in (403, 404)
    assert client.post(f"{url}/{rid}/retract", json={"reason": "viewer try"}).status_code in (403, 404)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    other_cid = client.post("/api/v1/cases", json={"title": "Second"}).json()["id"]
    assert client.post(f"/api/v1/cases/{other_cid}/counsel-referrals/{rid}/updates",
                       json={"occurred_on": _d(1), "kind": "accepted", "summary": "cross case"}).status_code == 404
    # an exhibit number from another case is not this case's exhibit
    _exhibit(client, other_cid)
    assert client.post(url, json=_ref(exhibits=[1])).status_code == 422


def test_pure_functions():
    ref = {"referred_on": "2026-01-01", "follow_up_days": 10, "reference": "", "withdrawn_at": None}
    ups = [{"occurred_on": "2026-01-20", "created_at": "b", "kind": "advice_received", "reference": ""},
           {"occurred_on": "2026-01-05", "created_at": "a", "kind": "accepted", "reference": "R1"}]
    s = counsel_state(ref, ups, date(2026, 2, 5))
    assert s["status"] == "advice_received" and s["waiting_on"] == "counsel" and s["follow_up_due_on"] == "2026-01-30"
    assert s["overdue_days"] == 6 and s["references"] == ["R1"] and s["advice_received"] == 1
    assert counsel_state(ref, [], date(2026, 1, 2))["status"] == "referred"
    shared = shared_status([{"exhibit_id": "e1", "label": "EX-001", "title": "t"}, {"exhibit_id": "gone", "label": "EX-002", "title": "u"}],
                           {"e1": {"withdrawn_at": "2026-01-03"}})
    assert [x["withdrawn_since_shared"] for x in shared] == [True, False]
    out = summarise([{"id": "1", "counsel": "C", "state": s, "shared_exhibits": shared}])
    assert out["by_status"] == {"advice_received": 1} and out["tell_counsel_exhibit_withdrawn"][0]["exhibits"] == ["EX-001"]
