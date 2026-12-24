"""S8.19.12 investigation scope and engagement record: versions, acknowledgement and coverage against the case."""
import sqlite3
from datetime import date, timedelta

import pytest

from app.auth import get_current_user
from app.case_scope import changed_fields, coverage
from app.db import connect
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "other-1", "email": "other@example.test", "display_name": "X", "role": "investigator", "tenant_id": "default", "is_active": True}
TODAY = date.today()
WALLET = "0x" + "ab" * 20
TX = "0x" + "cd" * 32


def _d(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


def _case(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Scope case"}).json()["id"]
    return cid, f"/api/v1/cases/{cid}/scope"


def _scope(**over):
    return {"engagement": "victim_recovery_support", "client_reference": "SYN-ENG-001",
            "questions": ["Where did the stolen USDT go after the victim's wallet?", "Which exchanges received funds?"],
            "networks": ["tron", "ethereum"], "period_from": _d(60), "period_to": _d(0),
            "in_scope": ["Victim wallet and first three hops"], "out_of_scope": ["Identity of the scammer"],
            "deliverables": ["forensic_report", "loss_schedule", "exhibit_register"],
            "limitations": "Public blockchain data only; no subpoena powers; amounts are leads until confirmed.", **over}


def test_versions_changes_and_acknowledgement(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    empty = client.get(url).json()
    assert empty["current"] is None and empty["coverage"] is None and empty["versions"] == []
    r = client.post(url, json=_scope(questions=["  Where did the   funds go?", "where did the funds go?"]))
    assert r.status_code == 422  # duplicate after normalising spaces and case
    v1 = client.post(url, json=_scope())
    assert v1.status_code == 201, v1.text
    cur = v1.json()["current"]
    assert cur["version"] == 1 and cur["networks"] == ["ethereum", "tron"]  # registry order
    assert cur["changed"] == [] and cur["change_reason"] == "" and len(cur["content_sha256"]) == 64
    assert v1.json()["current_acknowledged"] is False
    assert client.post(url, json=_scope(change_reason="no change")).status_code == 409
    assert client.post(url, json=_scope(networks=["tron", "ethereum", "bitcoin"])).status_code == 422  # reason needed from V2
    v2 = client.post(url, json=_scope(networks=["tron", "ethereum", "bitcoin"], period_from=_d(90),
                                      change_reason="Client found an earlier BTC payment"))
    assert v2.status_code == 201, v2.text
    d = v2.json()
    assert [v["version"] for v in d["versions"]] == [2, 1]
    assert d["current"]["changed"] == ["networks", "period_from"]
    assert d["current"]["change_reason"] == "Client found an earlier BTC payment"
    v1_id = d["versions"][1]["id"]
    ack = client.post(f"{url}/{v1_id}/acknowledgement", json={"acknowledged_on": _d(1), "method": "signed_engagement_letter"})
    assert ack.status_code == 201
    assert ack.json()["current_acknowledged"] is False  # V1 acknowledged, current V2 not yet
    assert ack.json()["versions"][1]["acknowledgement"]["method"] == "signed_engagement_letter"
    assert client.post(f"{url}/{v1_id}/acknowledgement", json={"acknowledged_on": _d(0), "method": "email"}).status_code == 409
    cur_id = d["current"]["id"]
    assert client.post(f"{url}/{cur_id}/acknowledgement", json={"acknowledged_on": _d(0), "method": "email"}).json()["current_acknowledged"]
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{cid}/events").json()]
    assert events.count("scope_version_saved") == 2 and events.count("scope_acknowledgement_recorded") == 2
    assert "does not contact the client" in client.get(url).json()["note"]
    with connect() as db:
        for sql in ("UPDATE case_scope_versions SET limitations='x'", "DELETE FROM case_scope_versions",
                    "UPDATE case_scope_acknowledgements SET method='other'", "DELETE FROM case_scope_acknowledgements"):
            with pytest.raises(sqlite3.DatabaseError):
                db.execute(sql)


def test_coverage_against_case_records(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    client.post(f"/api/v1/cases/{cid}/links", json={"kind": "wallet", "network": "ethereum", "reference": WALLET})
    client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "polygon", "reference": TX})
    loss = f"/api/v1/cases/{cid}/losses"
    assert client.post(loss, json={"occurred_on": _d(30), "asset": "USDT", "basis": "estimated", "amount": "100", "network": "tron",
                                   "basis_note": "client bank statement"}).status_code == 201
    assert client.post(loss, json={"occurred_on": _d(80), "asset": "ETH", "basis": "unknown", "network": "ethereum",
                                   "basis_note": "amount not known yet"}).status_code == 201
    d = client.post(url, json=_scope()).json()
    cov = d["coverage"]
    assert cov["within_scope"] is False
    assert cov["links_outside_scope"] == [{"kind": "transaction", "network": "polygon", "reference": TX}]
    assert [(e["asset"], e["reasons"]) for e in cov["losses_outside_scope"]] == [("ETH", ["before_period"])]
    assert {x["deliverable"]: x["status"] for x in cov["deliverables"]} == {
        "forensic_report": "no_record_yet", "loss_schedule": "record_present", "exhibit_register": "no_record_yet"}
    assert next(x for x in cov["deliverables"] if x["deliverable"] == "loss_schedule")["records"] == 2
    d = client.post(url, json=_scope(networks=["tron", "ethereum", "polygon"], period_from=_d(100),
                                     change_reason="Widened to cover the polygon hop and earlier loss")).json()
    assert d["coverage"]["within_scope"] is True and d["coverage"]["losses_outside_scope"] == []


def test_validation(client, monkeypatch):
    _, url = _case(client, monkeypatch)
    for bad in [_scope(engagement="debt_collection"), _scope(questions=[]), _scope(questions=["why"]), _scope(networks=[]),
                _scope(networks=["not-a-chain"]), _scope(deliverables=["asset_freeze"]), _scope(deliverables=[]),
                _scope(period_from=_d(1), period_to=_d(5)), _scope(period_from="2026-02-30"), _scope(limitations="short"),
                _scope(out_of_scope=["x"]), {**_scope(), "extra": 1}]:
        assert client.post(url, json=bad).status_code == 422, bad
    vid = client.post(url, json=_scope()).json()["current"]["id"]
    for bad in [{"acknowledged_on": "2999-01-01", "method": "email"}, {"acknowledged_on": _d(1), "method": "phone_call"},
                {"acknowledged_on": "2026-13-01", "method": "email"}]:
        assert client.post(f"{url}/{vid}/acknowledgement", json=bad).status_code == 422, bad
    assert client.post(f"{url}/missing/acknowledgement", json={"acknowledged_on": _d(1), "method": "email"}).status_code == 404


def test_access_controls(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    vid = client.post(url, json=_scope()).json()["current"]["id"]
    client.post(f"/api/v1/cases/{cid}/members", json={"email": "analyst@example.test", "access": "viewer"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.get(url).status_code == 404
    assert client.post(url, json=_scope(change_reason="outsider edit")).status_code == 404
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert client.get(url).status_code == 200
    assert client.post(url, json=_scope(change_reason="viewer edit try", client_reference="V")).status_code in (403, 404)
    assert client.post(f"{url}/{vid}/acknowledgement", json={"acknowledged_on": _d(1), "method": "email"}).status_code in (403, 404)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    other = client.post("/api/v1/cases", json={"title": "Second"}).json()["id"]
    assert client.post(f"/api/v1/cases/{other}/scope/{vid}/acknowledgement",
                       json={"acknowledged_on": _d(1), "method": "email"}).status_code == 404


def test_pure_functions():
    scope = {"networks": ["bitcoin"], "period_from": "2026-01-01", "period_to": "2026-01-31", "deliverables": ["forensic_report"]}
    links = [{"kind": "wallet", "network": "", "reference": "x"}, {"kind": "wallet", "network": "bitcoin", "reference": "y"}]
    losses = [{"id": "1", "occurred_on": "2026-02-02", "asset": "BTC", "network": "litecoin"}]
    out = coverage(scope, links, losses, {"forensic_report": 1})
    assert out["links_without_network"] == 1 and out["links_outside_scope"] == []
    assert out["losses_outside_scope"][0]["reasons"] == ["network", "after_period"]
    assert out["deliverables"] == [{"deliverable": "forensic_report", "records": 1, "status": "record_present"}]
    assert changed_fields(None, {"networks": []}) == []
    assert changed_fields({"networks": ["a"], "limitations": "x"}, {"networks": ["b"], "limitations": "x"}) == ["networks"]
