"""S8.19.02 case triage: signals and gaps from case records, rule-based suggestion, versioned decisions, access."""
import sqlite3
from datetime import date, timedelta

import pytest

from app.auth import get_current_user
from app.case_triage import assess, signals_hash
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
    cid = client.post("/api/v1/cases", json={"title": "Triage case"}).json()["id"]
    return cid, f"/api/v1/cases/{cid}/triage"


def _intake(last_payment_days: int):
    return {"incident_type": "investment_scam", "reported_by": "victim", "authority_basis": "client_instruction",
            "first_contact_channel": "messaging_app", "first_contact_on": _d(60), "first_payment_on": _d(40),
            "last_payment_on": _d(last_payment_days), "discovered_on": _d(min(last_payment_days, 2)),
            "payment_methods": ["own_wallet_transfer"], "networks_mentioned": ["ethereum"], "reported_elsewhere": "no",
            "narrative": "Synthetic case: client paid a fake trading platform in USDT several times."}


def test_empty_case_needs_more_information(client, monkeypatch):
    _, url = _case(client, monkeypatch)
    d = client.get(url).json()
    assert [g["code"] for g in d["gaps"]] == ["no_intake", "no_scope", "no_loss_entries", "no_linked_transactions"]
    assert d["suggestion"]["priority"] == "medium" and d["suggestion"]["route"] == "need_more_information"
    assert d["signals"]["days_since_last_payment"] is None and d["current"] is None and d["decisions"] == []
    assert d["case_priority"] == "medium" and "lead, not a finding" in d["note"]
    assert "preservation_first" in d["options"]["routes"] and d["options"]["priorities"][-1] == "critical"


def test_recent_payment_suggests_critical_preservation_first(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    assert client.post(f"/api/v1/cases/{cid}/client-intake", json=_intake(3)).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "ethereum", "reference": TX}).status_code in (200, 201)
    d = client.get(url).json()
    assert d["signals"]["last_payment_source"] == "client_intake" and d["signals"]["days_since_last_payment"] == 3
    assert d["signals"]["linked_transactions"] == 1 and d["signals"]["time_sensitive"] is True
    assert d["suggestion"]["priority"] == "critical" and d["suggestion"]["route"] == "preservation_first"
    codes = [g["code"] for g in d["gaps"]]
    assert "no_intake" not in codes and "time_sensitive_no_preservation" in codes and "no_loss_entries" in codes

    # The team decides; the override, the suggestion shown and the case priority change are all kept.
    r = client.post(url, json={"priority": "high", "route": "investigate", "reason": "Client already froze the account"})
    assert r.status_code == 201, r.text
    d = r.json()
    cur = d["current"]
    assert cur["version"] == 1 and cur["suggested_priority"] == "critical" and cur["overrode_suggestion"] is True
    assert cur["applied_to_case"] is True and d["case_priority"] == "high"
    assert cur["signals"]["linked_transactions"] == 1 and cur["signals_sha256"] == signals_hash(cur["signals"])
    assert client.get(f"/api/v1/cases/{cid}").json()["priority"] == "high"
    r2 = client.post(url, json={"priority": "critical", "route": "preservation_first", "reason": "Reviewed again with lead",
                                "apply_to_case": False}).json()
    assert [x["version"] for x in r2["decisions"]] == [2, 1]
    assert r2["current"]["applied_to_case"] is False and r2["case_priority"] == "high"
    assert r2["current"]["overrode_suggestion"] is False
    events = [e for e in client.get(f"/api/v1/cases/{cid}/events").json() if e["event_type"] == "triage_recorded"]
    assert len(events) == 2
    with connect() as db:
        for sql in ("UPDATE case_triage_decisions SET priority='low'", "DELETE FROM case_triage_decisions"):
            with pytest.raises(sqlite3.DatabaseError):
                db.execute(sql)


def test_loss_schedule_used_when_intake_has_no_payment_date(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    loss = f"/api/v1/cases/{cid}/losses"
    for when in (_d(50), _d(20)):
        assert client.post(loss, json={"occurred_on": when, "asset": "USDT", "basis": "estimated", "amount": "50",
                                       "network": "tron", "basis_note": "client statement"}).status_code == 201
    d = client.get(url).json()
    assert d["signals"]["last_payment_source"] == "loss_schedule" and d["signals"]["days_since_last_payment"] == 20
    assert d["signals"]["loss_entries"] == {"confirmed": 0, "estimated": 2, "unknown": 0}
    assert d["suggestion"]["priority"] == "high" and d["suggestion"]["route"] == "need_more_information"  # no intake yet


def test_validation_and_sensitive_reason(client, monkeypatch):
    _, url = _case(client, monkeypatch)
    for bad in [{"priority": "urgent", "route": "investigate", "reason": "valid reason here"},
                {"priority": "high", "route": "freeze_funds", "reason": "valid reason here"},
                {"priority": "high", "route": "investigate", "reason": "short"},
                {"priority": "high", "route": "investigate", "reason": "          x          "},
                {"priority": "high", "route": "investigate", "reason": "valid reason here", "extra": 1}]:
        assert client.post(url, json=bad).status_code == 422, bad
    r = client.post(url, json={"priority": "high", "route": "investigate", "reason": "Victim phone 9876543210 call back"})
    assert r.status_code == 422 and "9876543210" not in r.text
    assert client.get(url).json()["decisions"] == []


def test_access_controls(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    client.post(f"/api/v1/cases/{cid}/members", json={"email": "analyst@example.test", "access": "viewer"})
    body = {"priority": "low", "route": "monitor_only", "reason": "Outsider attempt to triage"}
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.get(url).status_code == 404
    assert client.post(url, json=body).status_code == 404
    assert client.post(url, json={**body, "priority": "bad"}).status_code in (404, 422)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert client.get(url).status_code == 200
    assert client.post(url, json=body).status_code in (403, 404)
    assert client.get("/api/v1/cases/missing-case/triage").status_code == 404


def test_assess_pure():
    today = date(2026, 12, 24)
    intake = {"version": 1, "incident_type": "theft_or_hack", "reported_elsewhere": "yes", "last_payment_on": "2026-10-01"}
    losses = [{"id": "a", "occurred_on": "2026-10-01", "basis": "confirmed", "tx_hash": TX},
              {"id": "b", "occurred_on": "2026-09-01", "basis": "confirmed", "tx_hash": TX},
              {"id": "c", "occurred_on": "2026-09-01", "basis": "unknown", "tx_hash": ""}]
    ver = [{"entry_id": "a", "outcome": "consistent", "created_at": "2026-12-01"},
           {"entry_id": "a", "outcome": "inconsistent", "created_at": "2026-12-02"},
           {"entry_id": "gone", "outcome": "inconsistent", "created_at": "2026-12-02"}]
    links = [{"kind": "wallet", "network": "ethereum"}, {"kind": "transaction", "network": "ethereum"}]
    a = assess(today, intake, {"follow_up_needed": False}, True, links, losses, ver, 0)
    assert a["signals"]["days_since_last_payment"] == 84 and a["signals"]["time_sensitive"] is False
    assert a["signals"]["confirmed_losses_not_checked"] == 1 and a["signals"]["inconsistent_verifications"] == 1
    assert [g["code"] for g in a["gaps"]] == ["confirmed_losses_not_checked", "inconsistent_verifications"]
    assert (a["suggestion"]["priority"], a["suggestion"]["route"]) == ("medium", "investigate")
    # Seven days without any transaction or loss is high, not critical; follow-up questions are a gap.
    b = assess(today, {**intake, "last_payment_on": "2026-12-20"}, {"follow_up_needed": True}, False, [], [], [], 0)
    assert (b["suggestion"]["priority"], b["suggestion"]["route"]) == ("high", "need_more_information")
    assert [g["code"] for g in b["gaps"]][:2] == ["intake_follow_up", "no_scope"]
    assert "time_sensitive_no_preservation" in [g["code"] for g in b["gaps"]]
    c = assess(today, {**intake, "last_payment_on": "2026-12-17"}, None, True, links, losses, [], 1)
    assert c["suggestion"]["priority"] == "critical" and "time_sensitive_no_preservation" not in [g["code"] for g in c["gaps"]]
    assert all(r for r in c["suggestion"]["reasons"]) and "critical" in c["suggestion"]["rules"]
