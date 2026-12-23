"""S8.19.07 exchange preservation packets drafted from the exhibit register (synthetic data only)."""
import hashlib
import sqlite3

from app.auth import get_current_user
from app.case_preservation import compose
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "other-1", "email": "other@example.test", "display_name": "X", "role": "investigator", "tenant_id": "default", "is_active": True}
TX = "0x" + "cd" * 32
WALLET = "0x" + "22" * 20
DATA = b"synthetic deposit receipt\n" * 10


def _setup(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Preservation case"}).json()["id"]
    base = f"/api/v1/cases/{cid}"
    f = client.post(f"{base}/evidence/files", files={"file": ("receipt.csv", DATA, "text/csv")},
                    data={"label": "Receipt", "description": "Synthetic"}).json()
    tx = client.post(f"{base}/links", json={"kind": "transaction", "network": "ethereum", "reference": TX,
                                            "note": "victim loss transaction"}).json()
    w = client.post(f"{base}/links", json={"kind": "wallet", "network": "ethereum", "reference": WALLET, "note": "deposit"}).json()
    ex = {}
    for key, kind, target, title in (("file", "file", f["id"], "Client deposit receipt"),
                                     ("tx", "transaction", tx["id"], "Loss transaction"),
                                     ("wallet", "wallet", w["id"], "Suspected exchange deposit address")):
        r = client.post(f"{base}/exhibits", json={"kind": kind, "target_id": target, "title": title, "source": "client",
                                                  "obtained_on": "2026-11-05", "relevance": "Funds traced here" if key == "wallet" else ""})
        assert r.status_code == 201, r.text
        ex[key] = r.json()
    return cid, base, ex, f


def _body(ex_ids, **kw):
    return {"recipient": kw.pop("recipient", "Example Exchange Ltd"), "recipient_kind": kw.pop("recipient_kind", "exchange"),
            "exhibit_ids": ex_ids, **kw}


def test_packet_cites_exhibits_losses_and_is_hashed_and_versioned(client, monkeypatch):
    cid, base, ex, f = _setup(client, monkeypatch)
    loss = client.post(f"{base}/losses", json={"occurred_on": "2026-11-01", "asset": "USDT", "basis": "confirmed", "amount": "1500",
                                               "network": "ethereum", "tx_hash": TX})
    assert loss.status_code == 201, loss.text
    client.post(f"{base}/losses", json={"occurred_on": "2026-11-02", "asset": "USDT", "basis": "unknown", "network": "ethereum",
                                        "basis_note": "Client unsure of second transfer"})
    r = client.post(f"{base}/preservation-packets",
                    json=_body([ex["wallet"]["id"], ex["file"]["id"], ex["tx"]["id"]], records=["transaction_history", "account_identity"],
                               requester_reference="Police ref SYN-1"))
    assert r.status_code == 201, r.text
    p = r.json()
    text = p["body_text"]
    assert p["version"] == 1 and p["sha256"] == hashlib.sha256(text.encode()).hexdigest()
    assert text.startswith("DRAFT PRESERVATION REQUEST - NOT SENT BY AMLPRO")
    assert "To: Example Exchange Ltd (Exchange)" in text and "Requester reference: Police ref SYN-1" in text
    # subjects ordered by exhibit number; the file is a supporting document with its vault hash
    assert text.index(f"EX-002  transaction  ethereum  {TX}") < text.index(f"EX-003  wallet  ethereum  {WALLET}")
    assert f"EX-001  receipt.csv  sha256 {hashlib.sha256(DATA).hexdigest()}" in text
    assert "Funds traced here" in text
    # records in canonical order, only those chosen
    assert text.index("Account holder identity") < text.index("Full deposit, withdrawal")
    assert "Login, IP address" not in text
    assert "USDT on ethereum: confirmed 1500, estimated 0, plus 1 loss(es) of unknown amount" in text
    assert "not a court order" in text and "did not send it" in text
    assert p["exhibit_ids"] == [ex["tx"]["id"], ex["wallet"]["id"], ex["file"]["id"]]
    assert "does not send" in p["note"]
    second = client.post(f"{base}/preservation-packets", json=_body([ex["tx"]["id"]], recipient="Other Custody", recipient_kind="custodian")).json()
    assert second["version"] == 2 and "Custodial wallet provider" in second["body_text"]
    assert "No loss schedule entries" not in second["body_text"]
    assert "Login, IP address" in second["body_text"]                  # default: all record types
    d = client.get(f"{base}/preservation-packets").json()
    assert [i["version"] for i in d["items"]] == [2, 1] and d["items"][1]["sha256"] == p["sha256"]
    assert set(d["record_options"]) >= {"account_identity", "access_logs"} and "exchange" in d["recipient_kinds"]
    events = [e for e in client.get(f"{base}/events").json() if e["event_type"] == "preservation_packet_drafted"]
    assert len(events) == 2


def test_unusable_exhibits_are_refused(client, monkeypatch, tmp_path):
    cid, base, ex, f = _setup(client, monkeypatch)
    url = f"{base}/preservation-packets"
    assert client.post(url, json=_body([ex["file"]["id"]])).status_code == 422          # no wallet or transaction
    assert client.post(url, json=_body(["missing"])).status_code == 404
    assert client.post(url, json=_body([ex["tx"]["id"], ex["tx"]["id"]])).status_code == 422
    client.post(f"{base}/exhibits/{ex['wallet']['id']}/retract", json={"reason": "Wrong address"})
    r = client.post(url, json=_body([ex["wallet"]["id"]]))
    assert r.status_code == 409 and "EX-003 is withdrawn" in r.json()["detail"]
    with sqlite3.connect(tmp_path / "cases.sqlite3") as db:                              # simulate a failed vault check
        db.execute("UPDATE evidence_files SET last_verification_result='hash_mismatch' WHERE id=?", (f["id"],))
    r = client.post(url, json=_body([ex["tx"]["id"], ex["file"]["id"]]))
    assert r.status_code == 409 and "integrity" in r.json()["detail"]
    assert client.delete(f"{base}/links/{ex['tx']['target_id']}").status_code in (200, 204)
    r = client.post(url, json=_body([ex["tx"]["id"]]))
    assert r.status_code == 409 and "no longer available" in r.json()["detail"]
    assert client.get(url).json()["items"] == []


def test_validation(client, monkeypatch):
    cid, base, ex, f = _setup(client, monkeypatch)
    url = f"{base}/preservation-packets"
    t = ex["tx"]["id"]
    bad = [
        _body([t], recipient=" "),
        _body([t], recipient="\x01\x02"),
        _body([t], recipient_kind="bank"),
        _body([]),
        _body([t], records=[]),
        _body([t], records=["browsing_history"]),
        _body([t], records=["access_logs", "access_logs"]),
        {**_body([t]), "send": True},                    # AMLPro never sends
    ]
    codes = [client.post(url, json=b).status_code for b in bad]
    assert codes == [422] * len(bad), codes
    ok = client.post(url, json=_body([t], recipient="Line\nBreak  Exchange", requester_reference="a\tb")).json()
    assert ok["recipient"] == "Line Break Exchange" and "Requester reference: a b" in ok["body_text"]


def test_cross_case_and_access_controls(client, monkeypatch):
    cid, base, ex, f = _setup(client, monkeypatch)
    other = client.post("/api/v1/cases", json={"title": "Other"}).json()["id"]
    assert client.post(f"/api/v1/cases/{other}/preservation-packets", json=_body([ex["tx"]["id"]])).status_code == 404
    client.post(f"{base}/preservation-packets", json=_body([ex["tx"]["id"]]))
    client.post(f"{base}/members", json={"email": "analyst@example.test", "access": "viewer"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.get(f"{base}/preservation-packets").status_code == 404
    assert client.post(f"{base}/preservation-packets", json=_body([ex["tx"]["id"]])).status_code == 404
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert len(client.get(f"{base}/preservation-packets").json()["items"]) == 1          # viewer reads
    assert client.post(f"{base}/preservation-packets", json=_body([ex["tx"]["id"]])).status_code == 404


def test_compose_is_deterministic_and_handles_empty_schedule():
    case = {"id": "c1", "title": "T"}
    sub = [{"label": "EX-001", "kind": "wallet", "network": "tron", "reference": "T" + "a" * 33, "title": "Deposit", "relevance": ""}]
    kw = dict(case=case, version=1, recipient="R", recipient_kind="other", subjects=sub, files=[], records=["access_logs"],
              reconciliation={"by_asset": []}, requester_reference="", prepared_by="a@example.test", prepared_on="2026-12-23")
    a, b = compose(**kw), compose(**kw)
    assert a == b and "No loss schedule entries" in a and "Requester reference" not in a and "Supporting documents" not in a
    assert "(Other service)" in a
