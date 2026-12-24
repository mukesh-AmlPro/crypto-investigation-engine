"""S8.19.01 structured client intake: versions, refusal of secrets and identifiers, checks against the case, access."""
import sqlite3
from datetime import date, timedelta

import pytest

from app.auth import get_current_user
from app.case_client_intake import changed_fields, checks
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
    cid = client.post("/api/v1/cases", json={"title": "Intake case"}).json()["id"]
    return cid, f"/api/v1/cases/{cid}/client-intake"


def _intake(**over):
    return {"incident_type": "romance_investment_scam", "reported_by": "victim", "authority_basis": "client_instruction",
            "client_reference": "SYN-CLIENT-001", "first_contact_channel": "dating_app", "first_contact_on": _d(90),
            "first_payment_on": _d(60), "last_payment_on": _d(20), "discovered_on": _d(10),
            "payment_methods": ["exchange_withdrawal", "own_wallet_transfer"], "networks_mentioned": ["tron", "ethereum"],
            "reported_elsewhere": "yes", "prior_reports": [{"body": "national_cybercrime_portal", "reference": "SYN-ACK-42",
                                                             "reported_on": _d(8)}],
            "narrative": "Met a contact on a dating app who suggested a trading platform; paid USDT several times.", **over}


def test_versions_and_history(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    empty = client.get(url).json()
    assert empty["current"] is None and empty["checks"] is None and empty["versions"] == []
    assert "dating_app" in empty["options"]["channels"] and "tron" in empty["options"]["networks"]
    v1 = client.post(url, json=_intake())
    assert v1.status_code == 201, v1.text
    cur = v1.json()["current"]
    assert cur["version"] == 1 and cur["networks_mentioned"] == ["ethereum", "tron"]  # registry order
    assert cur["payment_methods"] == ["own_wallet_transfer", "exchange_withdrawal"]  # fixed order
    assert cur["changed"] == [] and cur["change_reason"] == "" and len(cur["content_sha256"]) == 64
    assert client.post(url, json=_intake(change_reason="no change at all")).status_code == 409
    assert client.post(url, json=_intake(networks_mentioned=["tron"])).status_code == 422  # reason needed from V2
    v2 = client.post(url, json=_intake(networks_mentioned=["tron"], last_payment_on=_d(5),
                                       change_reason="Client found a later payment in the exchange history"))
    assert v2.status_code == 201, v2.text
    d = v2.json()
    assert [v["version"] for v in d["versions"]] == [2, 1]
    assert d["current"]["changed"] == ["last_payment_on", "networks_mentioned"]
    assert d["checks"]["payments_after_discovery"] is True  # last payment after discovery: a follow-up prompt
    events = [e for e in client.get(f"/api/v1/cases/{cid}/events").json() if e["event_type"] == "client_intake_saved"]
    assert len(events) == 2
    assert "unverified" in d["note"] and "no person identifiers" in d["note"]
    with connect() as db:
        for sql in ("UPDATE case_client_intake_versions SET record='{}'", "DELETE FROM case_client_intake_versions"):
            with pytest.raises(sqlite3.DatabaseError):
                db.execute(sql)


def test_checks_against_case_records(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    d = client.post(url, json=_intake(first_payment_on=None, last_payment_on=None, discovered_on=None,
                                      reported_elsewhere="unknown", prior_reports=[])).json()
    chk = d["checks"]
    assert chk["no_loss_entries"] is True and chk["follow_up_needed"] is True
    assert chk["missing_details"] == ["first_payment_on", "last_payment_on", "discovered_on", "reported_elsewhere"]
    client.post(f"/api/v1/cases/{cid}/links", json={"kind": "wallet", "network": "ethereum", "reference": WALLET})
    client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "polygon", "reference": TX})
    loss = f"/api/v1/cases/{cid}/losses"
    for when, net in ((_d(30), "tron"), (_d(70), "bnb-smart-chain"), (_d(15), "tron")):
        assert client.post(loss, json={"occurred_on": when, "asset": "USDT", "basis": "estimated", "amount": "100",
                                       "network": net, "basis_note": "client exchange statement"}).status_code == 201
    chk = client.post(url, json=_intake(change_reason="Client sent payment dates")).json()["checks"]
    assert chk["no_loss_entries"] is False and chk["missing_details"] == []
    assert sorted((e["occurred_on"], tuple(e["reasons"])) for e in chk["losses_outside_payment_period"]) == [
        (_d(70), ("before_first_payment",)), (_d(15), ("after_last_payment",))]
    assert chk["networks_not_mentioned"] == [{"kind": "transaction", "network": "polygon"}, {"kind": "loss_entry", "network": "bnb-smart-chain"}]
    assert chk["payments_after_discovery"] is False and chk["follow_up_needed"] is True


def test_refuses_secrets_and_identifiers(client, monkeypatch):
    _, url = _case(client, monkeypatch)
    seed = "legal winner thank year wave sausage worth useful legal winner thank yellow"
    for over in [{"narrative": "Scammer asked for my seed: " + seed},
                 {"narrative": "Contact was synthetic.person@example.test on the platform for weeks"},
                 {"narrative": "He called from 9876543210 every evening about the trading account"},
                 {"client_reference": "user@example.test"},
                 {"prior_reports": [{"body": "police", "reference": "password: hunter22"}]},
                 {"authority_basis": "other", "authority_note": "call 9876543210"}]:
        r = client.post(url, json=_intake(**over))
        assert r.status_code == 422, over
        assert "9876543210" not in r.text and "hunter22" not in r.text and "synthetic.person" not in r.text  # never echoed
    assert client.get(url).json()["current"] is None
    v1 = client.post(url, json=_intake()).json()["current"]
    assert client.post(url, json=_intake(narrative=v1["narrative"] + " More detail later.",
                                         change_reason="mail me at user@example.test")).status_code == 422


def test_validation(client, monkeypatch):
    _, url = _case(client, monkeypatch)
    for bad in [_intake(incident_type="tax_evasion"), _intake(reported_by="journalist"), _intake(authority_basis="none"),
                _intake(first_contact_channel="carrier_pigeon"), _intake(payment_methods=[]),
                _intake(payment_methods=["cash_in_bag"]), _intake(networks_mentioned=["not-a-chain"]),
                _intake(first_contact_on=_d(10), first_payment_on=_d(20)), _intake(first_payment_on=_d(5), last_payment_on=_d(30)),
                _intake(discovered_on=_d(70)), _intake(discovered_on="2999-01-01"), _intake(first_contact_on="2026-02-30"),
                _intake(reported_elsewhere="yes", prior_reports=[]),
                _intake(reported_elsewhere="no"),
                _intake(prior_reports=[{"body": "police"}, {"body": "police"}]),
                _intake(prior_reports=[{"body": "newspaper"}]),
                _intake(authority_basis="other", authority_note=""), _intake(narrative="short"),
                {**_intake(), "victim_name": "x"}]:
        assert client.post(url, json=bad).status_code == 422, bad
    assert client.post(url, json=_intake(authority_basis="other", authority_note="Court-appointed administrator")).status_code == 201


def test_access_controls(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    assert client.post(url, json=_intake()).status_code == 201
    client.post(f"/api/v1/cases/{cid}/members", json={"email": "analyst@example.test", "access": "viewer"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.get(url).status_code == 404
    assert client.post(url, json=_intake(change_reason="outsider edit")).status_code == 404
    assert client.post(url, json=_intake(narrative="bad")).status_code in (404, 422)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert client.get(url).status_code == 200
    assert client.post(url, json=_intake(change_reason="viewer edit try", client_reference="V")).status_code in (403, 404)
    assert client.get("/api/v1/cases/missing-case/client-intake").status_code == 404


def test_pure_functions():
    intake = {"first_payment_on": "2026-01-10", "last_payment_on": "2026-01-20", "discovered_on": "2026-01-15",
              "networks_mentioned": ["bitcoin"], "first_contact_on": "2026-01-01", "reported_elsewhere": "no"}
    links = [{"kind": "wallet", "network": ""}, {"kind": "wallet", "network": "bitcoin"}, {"kind": "wallet", "network": "litecoin"},
             {"kind": "wallet", "network": "litecoin"}]
    losses = [{"id": "1", "occurred_on": "2026-01-21", "asset": "BTC", "network": "bitcoin"}]
    out = checks(intake, links, losses)
    assert out["networks_not_mentioned"] == [{"kind": "wallet", "network": "litecoin"}]  # de-duplicated, blank ignored
    assert out["losses_outside_payment_period"][0]["reasons"] == ["after_last_payment"]
    assert out["payments_after_discovery"] is True and out["missing_details"] == []
    assert checks({**intake, "networks_mentioned": []}, links, [])["networks_not_mentioned"] == []  # nothing mentioned: no check
    assert changed_fields(None, {"narrative": "x"}) == []
    assert changed_fields({"narrative": "a", "reported_by": "victim"}, {"narrative": "b", "reported_by": "victim"}) == ["narrative"]
