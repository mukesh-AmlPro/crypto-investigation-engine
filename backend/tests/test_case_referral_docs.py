"""S8.19.08 police and authority referral documents drafted from the case record (synthetic data only)."""
import hashlib
import sqlite3

from app.auth import get_current_user
from app.case_referral_docs import clean_statement, compose
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "other-1", "email": "other@example.test", "display_name": "X", "role": "investigator", "tenant_id": "default", "is_active": True}
TX = "0x" + "cd" * 32
TX2 = "0x" + "ef" * 32
WALLET = "0x" + "22" * 20
DATA = b"synthetic chat export\n" * 10
STATEMENT = "On 1 November 2026 I sent USDT to an investment site.\n\n\nThe site stopped answering after the second transfer."


def _setup(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Referral case"}).json()["id"]
    base = f"/api/v1/cases/{cid}"
    f = client.post(f"{base}/evidence/files", files={"file": ("chat.txt", DATA, "text/plain")},
                    data={"label": "Chat", "description": "Synthetic"}).json()
    tx = client.post(f"{base}/links", json={"kind": "transaction", "network": "ethereum", "reference": TX,
                                            "note": "victim loss transaction"}).json()
    w = client.post(f"{base}/links", json={"kind": "wallet", "network": "ethereum", "reference": WALLET, "note": "scam wallet"}).json()
    ex = {}
    for key, kind, target, title in (("file", "file", f["id"], "Chat with the site"),
                                     ("tx", "transaction", tx["id"], "First loss transaction"),
                                     ("wallet", "wallet", w["id"], "Receiving address")):
        r = client.post(f"{base}/exhibits", json={"kind": kind, "target_id": target, "title": title, "source": "client",
                                                  "obtained_on": "2026-11-05", "relevance": "Received the funds" if key == "wallet" else ""})
        assert r.status_code == 201, r.text
        ex[key] = r.json()
    return cid, base, ex, f


def _body(ex_ids, **kw):
    return {"authority": kw.pop("authority", "Synthetic City Police"), "authority_kind": kw.pop("authority_kind", "police"),
            "statement": kw.pop("statement", STATEMENT), "statement_by": kw.pop("statement_by", "victim"),
            "exhibit_ids": ex_ids, **kw}


def test_document_cites_statement_timeline_totals_gaps_exhibits_and_packets(client, monkeypatch):
    cid, base, ex, f = _setup(client, monkeypatch)
    for body in ({"occurred_on": "2026-11-02", "asset": "USDT", "basis": "estimated", "amount": "250", "network": "ethereum",
                  "basis_note": "Client recalls the amount", "reported_value": "250", "reported_currency": "USD"},
                 {"occurred_on": "2026-11-01", "asset": "USDT", "basis": "confirmed", "amount": "1500", "network": "ethereum", "tx_hash": TX},
                 {"occurred_on": "2026-11-03", "asset": "USDT", "basis": "unknown", "network": "ethereum", "tx_hash": TX2,
                  "basis_note": "Third transfer, amount not known"}):
        r = client.post(f"{base}/losses", json=body)
        assert r.status_code == 201, r.text
    packet = client.post(f"{base}/preservation-packets", json={"recipient": "Example Exchange Ltd", "recipient_kind": "exchange",
                                                                "exhibit_ids": [ex["wallet"]["id"]]}).json()
    referral = client.post(f"{base}/authority-referrals", json={"authority": "Synthetic City Police", "kind": "police",
                                                                "submitted_on": "2026-11-10", "reference": "SYN-42"}).json()
    r = client.post(f"{base}/referral-documents",
                    json=_body([ex["wallet"]["id"], ex["file"]["id"], ex["tx"]["id"]], jurisdiction="IN", referral_id=referral["id"]))
    assert r.status_code == 201, r.text
    d = r.json()
    text = d["body_text"]
    assert d["version"] == 1 and d["sha256"] == hashlib.sha256(text.encode()).hexdigest()
    assert text.startswith("DRAFT REFERRAL DOCUMENT - NOT FILED BY AMLPRO")
    assert "To: Synthetic City Police (Police), jurisdiction IN" in text
    assert "Supplements the referral to Synthetic City Police submitted on 2026-11-10 (reference SYN-42)" in text
    # statement kept in paragraphs, blank runs collapsed, labelled as the victim's unverified account
    assert "in the words of the victim; not verified by AMLPro" in text
    assert "  On 1 November 2026 I sent USDT to an investment site.\n\n  The site stopped answering" in text
    # timeline in date order, basis on every line, unknown amount never shown as a number
    assert text.index("2026-11-01  1500 USDT on ethereum  [confirmed]") < text.index("2026-11-02  250 USDT on ethereum  [estimated]") \
        < text.index("2026-11-03  unknown amount of USDT on ethereum  [unknown]")
    assert f"transaction {TX}" in text and "note: Client recalls the amount" in text
    assert "USDT on ethereum: confirmed 1500, estimated 250, plus 1 loss(es) of unknown amount" in text
    assert "Value reported by the client in USD (client's figures, not AMLPro prices): confirmed 0.00, estimated 250.00" in text
    # open points: TX2 scheduled but not linked; unknown amount
    assert f"not linked to the case as a victim loss transaction (ethereum {TX2})" in text
    assert "1 reported loss(es) without a known amount" in text
    assert text.index(f"EX-002  transaction  ethereum  {TX}") < text.index(f"EX-003  wallet  ethereum  {WALLET}")
    assert f"EX-001  file  chat.txt  sha256 {hashlib.sha256(DATA).hexdigest()}" in text
    assert f"Version 1 to Example Exchange Ltd, drafted {packet['created_at'][:10]}, sha256 {packet['sha256']}" in text
    assert "whether and when each was sent is recorded by the case team" in text
    assert "did not file or submit it" in text
    assert d["exhibit_ids"] == [ex["tx"]["id"], ex["wallet"]["id"], ex["file"]["id"]]
    assert d["preservation_ids"] == [packet["id"]] and d["referral_id"] == referral["id"] and d["jurisdiction"] == "IN"
    assert "does not file" in d["note"]
    second = client.post(f"{base}/referral-documents", json=_body([ex["tx"]["id"]], authority="National Cyber Portal",
                                                                   authority_kind="cybercrime_unit", statement_by="representative",
                                                                   include_preservation=False)).json()
    assert second["version"] == 2 and "(Cybercrime unit or portal)" in second["body_text"]
    assert "6. Preservation requests drafted for this case\n  None included." in second["body_text"]
    assert "Supplements the referral" not in second["body_text"] and second["preservation_ids"] == []
    assert "authorised representative" in second["body_text"]
    listed = client.get(f"{base}/referral-documents").json()
    assert [i["version"] for i in listed["items"]] == [2, 1] and listed["items"][1]["sha256"] == d["sha256"]
    assert "police" in listed["authority_kinds"] and "victim" in listed["statement_by"]
    events = [e for e in client.get(f"{base}/events").json() if e["event_type"] == "referral_document_drafted"]
    assert len(events) == 2


def test_unusable_exhibits_and_referrals_are_refused(client, monkeypatch, tmp_path):
    cid, base, ex, f = _setup(client, monkeypatch)
    url = f"{base}/referral-documents"
    r = client.post(url, json=_body([ex["file"]["id"]]))
    assert r.status_code == 422 and "authority can check" in r.json()["detail"]
    assert client.post(url, json=_body(["missing"])).status_code == 404
    assert client.post(url, json=_body([ex["tx"]["id"], ex["tx"]["id"]])).status_code == 422
    client.post(f"{base}/exhibits/{ex['wallet']['id']}/retract", json={"reason": "Wrong address"})
    r = client.post(url, json=_body([ex["wallet"]["id"]]))
    assert r.status_code == 409 and "EX-003 is withdrawn" in r.json()["detail"]
    with sqlite3.connect(tmp_path / "cases.sqlite3") as db:                              # simulate a failed vault check
        db.execute("UPDATE evidence_files SET last_verification_result='hash_mismatch' WHERE id=?", (f["id"],))
    r = client.post(url, json=_body([ex["tx"]["id"], ex["file"]["id"]]))
    assert r.status_code == 409 and "integrity" in r.json()["detail"]
    assert client.post(url, json=_body([ex["tx"]["id"]], referral_id="nope")).status_code == 404
    ref = client.post(f"{base}/authority-referrals", json={"authority": "PD", "kind": "police", "submitted_on": "2026-11-10"}).json()
    client.post(f"{base}/authority-referrals/{ref['id']}/retract", json={"reason": "Recorded by mistake"})
    r = client.post(url, json=_body([ex["tx"]["id"]], referral_id=ref["id"]))
    assert r.status_code == 409 and "withdrawn" in r.json()["detail"]
    other = client.post("/api/v1/cases", json={"title": "Other"}).json()["id"]
    other_ref = client.post(f"/api/v1/cases/{other}/authority-referrals",
                            json={"authority": "PD", "kind": "police", "submitted_on": "2026-11-10"}).json()
    assert client.post(url, json=_body([ex["tx"]["id"]], referral_id=other_ref["id"])).status_code == 404
    assert client.get(url).json()["items"] == []


def test_validation(client, monkeypatch):
    cid, base, ex, f = _setup(client, monkeypatch)
    url = f"{base}/referral-documents"
    t = ex["tx"]["id"]
    bad = [
        _body([t], authority=" "),
        _body([t], authority="\x01\x02"),
        _body([t], authority_kind="bank"),
        _body([t], jurisdiction="India"),
        _body([t], statement="too short"),
        _body([t], statement="\x01" * 30),                   # long enough raw, but nothing left after cleaning
        _body([t], statement="x\n" * 100),                   # too many lines
        _body([t], statement_by="police"),
        _body([]),
        {**_body([t]), "file": True},                        # AMLPro never files
    ]
    codes = [client.post(url, json=b).status_code for b in bad]
    assert codes == [422] * len(bad), codes
    ok = client.post(url, json=_body([t], authority="Line\nBreak  Police", statement="A\tvalid statement about the loss.\x00")).json()
    assert ok["authority"] == "Line Break Police" and "  A valid statement about the loss.\n" in ok["body_text"]


def test_cross_case_and_access_controls(client, monkeypatch):
    cid, base, ex, f = _setup(client, monkeypatch)
    other = client.post("/api/v1/cases", json={"title": "Other"}).json()["id"]
    assert client.post(f"/api/v1/cases/{other}/referral-documents", json=_body([ex["tx"]["id"]])).status_code == 404
    client.post(f"{base}/referral-documents", json=_body([ex["tx"]["id"]]))
    client.post(f"{base}/members", json={"email": "analyst@example.test", "access": "viewer"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.get(f"{base}/referral-documents").status_code == 404
    assert client.post(f"{base}/referral-documents", json=_body([ex["tx"]["id"]])).status_code == 404
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert len(client.get(f"{base}/referral-documents").json()["items"]) == 1           # viewer reads
    assert client.post(f"{base}/referral-documents", json=_body([ex["tx"]["id"]])).status_code == 404


def test_compose_is_deterministic_and_handles_empty_schedule():
    sub = [{"label": "EX-001", "kind": "wallet", "network": "tron", "reference": "T" + "a" * 33, "title": "Receiving", "relevance": ""}]
    kw = dict(case={"id": "c1", "title": "T"}, version=1, authority="A", authority_kind="other", jurisdiction="",
              statement_by="investigator", statement=clean_statement("The investigator summarises the matter here."),
              entries=[], reconciliation={"by_asset": [], "issues": []}, subjects=sub, files=[], packets=[], referral=None,
              prepared_by="a@example.test", prepared_on="2026-12-23")
    a, b = compose(**kw), compose(**kw)
    assert a == b and "No loss schedule entries" in a and "The loss schedule is empty." in a
    assert "jurisdiction" not in a.split("\n")[2] and "(Other authority)" in a and "Supplements" not in a
    referral = {"authority": "P", "submitted_on": "2026-11-10", "reference": ""}
    assert "(no reference recorded)" in compose(**{**kw, "referral": referral})


def test_clean_statement_keeps_paragraphs():
    assert clean_statement("\n\n First  line \r\n\r\n\r\nSecond\tline here \n\n") == ["First line", "", "Second line here"]
