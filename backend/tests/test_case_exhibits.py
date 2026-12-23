"""S8.19.06 exhibit register: permanent exhibit numbers for vault files and linked wallets/transactions."""
import hashlib
import sqlite3

from app.auth import get_current_user
from app.case_exhibits import register
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "other-1", "email": "other@example.test", "display_name": "X", "role": "investigator", "tenant_id": "default", "is_active": True}
TX = "0x" + "ab" * 32
DATA = b"synthetic exchange statement\n" * 20


def _case(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Exhibit case"}).json()["id"]
    return cid, f"/api/v1/cases/{cid}/exhibits"


def _file(client, cid, data=DATA, name="statement.csv"):
    r = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": (name, data, "text/csv")},
                    data={"label": "Statement", "description": "Synthetic"})
    assert r.status_code == 201, r.text
    return r.json()


def _link(client, cid, kind="transaction", ref=TX):
    r = client.post(f"/api/v1/cases/{cid}/links", json={"kind": kind, "network": "ethereum", "reference": ref, "note": "victim loss transaction"})
    assert r.status_code == 201, r.text
    return r.json()


def _body(kind, target, **kw):
    return {"kind": kind, "target_id": target, "title": kw.pop("title", "Exhibit title"), "source": kw.pop("source", "client"),
            "obtained_on": kw.pop("obtained_on", "2026-11-05"), **kw}


def test_numbers_are_sequential_permanent_and_snapshot_targets(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    f = _file(client, cid)
    link = _link(client, cid)
    d = client.get(url).json()
    assert d["items"] == [] and d["next_label"] == "EX-001"
    assert {(u["kind"], u["target_id"]) for u in d["unregistered"]} == {("file", f["id"]), ("transaction", link["id"])}
    a = client.post(url, json=_body("file", f["id"], title="Exchange statement", source="exchange", relevance="Shows the deposit"))
    assert a.status_code == 201, a.text
    a = a.json()
    assert a["label"] == "EX-001" and a["file_sha256"] == hashlib.sha256(DATA).hexdigest() and a["file_name"] == "statement.csv"
    b = client.post(url, json=_body("transaction", link["id"], title="Loss transaction")).json()
    assert b["label"] == "EX-002" and b["network"] == "ethereum" and b["reference"] == TX
    assert client.post(url, json=_body("file", f["id"])).status_code == 409          # already an exhibit
    w = client.post(f"{url}/{a['id']}/retract", json={"reason": "Wrong statement period"})
    assert w.status_code == 200 and w.json()["withdrawn_by"] == OWNER["email"]
    assert client.post(f"{url}/{a['id']}/retract", json={"reason": "Wrong statement period"}).status_code == 409
    again = client.post(url, json=_body("file", f["id"], title="Exchange statement, corrected")).json()
    assert again["label"] == "EX-003"                                                    # EX-001 is never reused
    d = client.get(url).json()
    assert [i["label"] for i in d["items"]] == ["EX-001", "EX-002", "EX-003"]
    assert d["counts"] == {"active": 2, "withdrawn": 1} and d["issues"] == [] and d["unregistered"] == []
    assert d["items"][2]["integrity"] == "intact" and d["next_label"] == "EX-004"
    assert "does not prove" in d["note"]
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{cid}/events").json()]
    assert events.count("exhibit_registered") == 3 and events.count("exhibit_withdrawn") == 1


def test_removed_link_and_deleted_file_are_flagged_but_snapshot_kept(client, monkeypatch, tmp_path):
    cid, url = _case(client, monkeypatch)
    f = _file(client, cid)
    link = _link(client, cid)
    client.post(url, json=_body("file", f["id"]))
    client.post(url, json=_body("transaction", link["id"]))
    assert client.delete(f"/api/v1/cases/{cid}/links/{link['id']}").status_code in (200, 204)
    with sqlite3.connect(tmp_path / "cases.sqlite3") as db:   # simulate a retention deletion and a failed check
        db.execute("UPDATE evidence_files SET deleted_at='2026-12-01' WHERE id=?", (f["id"],))
    d = client.get(url).json()
    assert [i["available"] for i in d["items"]] == [False, False]
    assert d["items"][1]["reference"] == TX and d["items"][0]["file_sha256"]
    assert [i["kind"] for i in d["issues"]] == ["target_unavailable", "target_unavailable"]


def test_failed_integrity_is_reported():
    ex = [{"id": "x", "number": 1, "kind": "file", "target_id": "f1", "withdrawn_at": None}]
    files = {"f1": {"original_filename": "a", "sha256": "s", "deleted_at": None, "last_verification_result": "hash_mismatch",
                    "last_verified_at": "t"}}
    out = register(ex, files, {})
    assert out["issues"][0]["kind"] == "integrity_failed" and out["items"][0]["integrity"] == "hash_mismatch"
    files["f1"]["last_verification_result"] = None
    assert register(ex, files, {})["items"][0]["integrity"] == "not_verified_since_upload"
    assert register([], {}, {})["next_label"] == "EX-001"
    withdrawn = [{**ex[0], "withdrawn_at": "t"}]
    out = register(withdrawn, {}, {})
    assert out["issues"] == [] and out["counts"] == {"active": 0, "withdrawn": 1}   # withdrawn gaps are not flagged


def test_validation(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    f = _file(client, cid)
    link = _link(client, cid)
    wallet = _link(client, cid, kind="wallet", ref="0x" + "11" * 20)
    bad = [
        _body("file", "missing"),                                  # not in case
        _body("wallet", link["id"]),                               # kind does not match the link
        _body("transaction", wallet["id"]),
        _body("transaction", f["id"]),                             # file id used as a link
        _body("file", f["id"], obtained_on="2999-01-01"),
        _body("file", f["id"], obtained_on="2026-02-30"),
        _body("file", f["id"], source="rumour"),
        _body("file", f["id"], title="  "),
        _body("file", f["id"], title="ab"),
        _body("note", f["id"]),
        {**_body("file", f["id"]), "number": 7},                   # numbers are assigned, never chosen
    ]
    codes = [client.post(url, json=b).status_code for b in bad]
    assert codes == [404, 404, 404, 404, 422, 422, 422, 422, 422, 422, 422], codes
    other_cid = client.post("/api/v1/cases", json={"title": "Other"}).json()["id"]
    assert client.post(f"/api/v1/cases/{other_cid}/exhibits", json=_body("file", f["id"])).status_code == 404   # cross-case
    assert client.post(f"{url}/missing/retract", json={"reason": "Not needed"}).status_code == 404
    assert client.get(url).json()["items"] == []


def test_access_controls(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    link = _link(client, cid)
    x = client.post(url, json=_body("transaction", link["id"])).json()
    client.post(f"/api/v1/cases/{cid}/members", json={"email": "analyst@example.test", "access": "viewer"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.get(url).status_code == 404
    assert client.post(url, json=_body("transaction", link["id"])).status_code == 404
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert client.get(url).status_code == 200                      # viewer reads
    assert client.post(f"{url}/{x['id']}/retract", json={"reason": "Viewer try"}).status_code == 404
