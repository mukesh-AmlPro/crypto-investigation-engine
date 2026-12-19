"""Customer-level consolidated risk (S7.21.11). All addresses and results are TEST FIXTURE data."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.intel import customer_risk, customers, screening_queue, transfer_screenings
from app.intel.labels import norm
from app.main import app
from tests.test_screening_queue import become

client = TestClient(app)
BTC = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
ETH = "0xd8da6bf26964af9d7eed9e03e53415d37aa96045"  # stored lower-case
ETH2 = "0x000000000000000000000000000000000000dead"


@pytest.fixture(autouse=True)
def analyst():
    previous = app.dependency_overrides.get(get_current_user)
    become("approver-b")
    become("colleague-c")
    become("other-tenant", tenant_id="tenant-2")
    become("analyst-a")
    yield
    if previous is None:
        app.dependency_overrides.pop(get_current_user, None)
    else:
        app.dependency_overrides[get_current_user] = previous


def ago(days=0):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="microseconds")


def saved(network, address, status, complete=True, days=0, user="analyst-a", tenant="default"):
    rid = str(uuid.uuid4())
    with connect() as db:
        screening_queue.ensure_schema(db)
        db.execute("INSERT INTO screening_results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            rid, tenant, user, network, address, norm(network, address), status, int(complete),
            json.dumps([f"result:{status}"]), json.dumps([f"TEST FIXTURE reason: {status}"]), json.dumps([]),
            "test", None, ago(days)))
    return rid


def transfer(direction, network, address, status, review_required, user="analyst-a"):
    tid = str(uuid.uuid4())
    with connect() as db:
        transfer_screenings.ensure_schema(db)
        db.execute("INSERT INTO transfer_screenings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            tid, "default", user, direction, network, address, norm(network, address),
            "0x" + "ab" * 32 if direction == "deposit" else None, status, int(review_required),
            json.dumps(["TEST FIXTURE transfer reason"]), json.dumps([]), json.dumps([]), 0, None, "test", None, ago()))
    return tid


def customer(*addresses):
    cid = client.post("/api/v1/customers", json={"name": "TEST FIXTURE customer"}).json()["id"]
    for net, addr in addresses:
        assert client.post(f"/api/v1/customers/{cid}/addresses", json={"network": net, "address": addr}).status_code == 201
    return cid


def risk(cid, status=200):
    r = client.get(f"/api/v1/customers/{cid}/risk")
    assert r.status_code == status, r.text
    return r.json()


def test_no_addresses_and_unscreened_addresses_never_read_clean():
    empty = risk(customer())
    assert empty["consolidated_result"] is None and empty["coverage"]["complete"] is False
    cid = customer(("bitcoin", BTC), ("ethereum", ETH))
    saved("bitcoin", BTC, "No Direct Match Found")
    d = risk(cid)
    assert d["consolidated_result"] == "Insufficient Data"
    assert d["coverage"] | {} == {"addresses": 2, "screened": 1, "not_screened": 1, "transactions_not_read": 0,
                                  "out_of_date": 0, "stale_after_days": 30, "complete": False}
    assert [(x["address"], x["gaps"]) for x in d["drivers"]] == [(ETH, ["not_screened"])]
    assert "1 address(es) not screened." in d["needs_attention"]
    assert "not proof" in d["note"] and "not a score" in d["note"]


def test_clean_only_when_every_address_is_complete_and_recent():
    cid = customer(("bitcoin", BTC), ("ethereum", ETH))
    saved("bitcoin", BTC, "No Direct Match Found")
    saved("ethereum", ETH, "No Direct Match Found", complete=False)
    d = risk(cid)
    assert d["consolidated_result"] == "Insufficient Data" and d["coverage"]["transactions_not_read"] == 1
    saved("ethereum", ETH, "No Direct Match Found")
    d = risk(cid)
    assert d["consolidated_result"] == "No Direct Match Found" and d["coverage"]["complete"] is True
    assert d["drivers"] == [] and d["needs_attention"] == []


def test_out_of_date_screening_is_a_gap():
    cid = customer(("bitcoin", BTC))
    saved("bitcoin", BTC, "No Direct Match Found", days=customer_risk.STALE_DAYS + 1)
    d = risk(cid)
    assert d["consolidated_result"] == "Insufficient Data" and d["coverage"]["out_of_date"] == 1
    assert d["addresses"][0]["gaps"] == ["out_of_date"]


def test_most_serious_result_wins_and_an_incomplete_rescreen_cannot_hide_it():
    cid = customer(("bitcoin", BTC), ("ethereum", ETH), ("ethereum", ETH2))
    saved("bitcoin", BTC, "No Direct Match Found")
    saved("ethereum", ETH, "High-Risk Exposure")
    saved("ethereum", ETH, "No Direct Match Found", complete=False)  # outage: must not hide the finding
    saved("ethereum", ETH2, "Suspicious / Under Review")
    d = risk(cid)
    assert d["consolidated_result"] == "High-Risk Exposure"
    assert [(x["address"], x["status"]) for x in d["drivers"]] == [(ETH, "High-Risk Exposure")]
    eth = next(a for a in d["addresses"] if a["address"] == ETH)
    assert eth["status"] == "High-Risk Exposure" and eth["gaps"] == ["transactions_not_read"]
    assert "2 address finding(s) have no recorded decision." in d["needs_attention"]


def test_transfers_and_decisions_are_consolidated():
    cid = customer(("ethereum", ETH))
    rid = saved("ethereum", ETH, "No Direct Match Found")
    transfer("withdrawal", "ethereum", ETH, "Official Sanctions Match", True)
    dep = transfer("deposit", "ethereum", ETH, "No Direct Match Found", True)
    d = risk(cid)
    assert d["consolidated_result"] == "Official Sanctions Match"
    assert [(x["kind"], x["status"]) for x in d["drivers"]] == [("withdrawal", "Official Sanctions Match")]
    assert {t["kind"] for t in d["transfers"]} == {"deposit", "withdrawal"}
    assert "2 deposit or withdrawal screening(s) asked for a review and have no decision." in d["needs_attention"]

    r = client.post("/api/v1/intel/screen/decisions", json={"kind": "deposit", "screening_id": dep, "decision": "hold",
                                                             "rationale": "TEST FIXTURE hold"})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/intel/screen/decisions", json={
        "kind": "address", "screening_id": rid, "decision": "accept_risk", "rationale": "TEST FIXTURE accept",
        "approver_email": "approver-b@example.test"})
    assert r.status_code == 201, r.text
    d = risk(cid)
    assert d["decisions"] == {"total": 2, "awaiting_approval": 1, "open": 1, "rejected": 0, "accepted": 0}
    deposit = next(t for t in d["transfers"] if t["kind"] == "deposit")
    assert deposit["decision"]["decision"] == "hold" and deposit["decision"]["state"] == "recorded"
    assert d["addresses"][0]["decision"]["state"] == "awaiting_approval"
    assert "1 decision(s) awaiting a second person's approval." in d["needs_attention"]
    assert "1 item(s) on hold or escalated." in d["needs_attention"]
    assert "1 deposit or withdrawal screening(s) asked for a review and have no decision." in d["needs_attention"]


def test_only_own_saved_records_and_tenant_isolation():
    cid = customer(("ethereum", ETH))
    saved("ethereum", ETH, "Official Sanctions Match", user="colleague-c")
    transfer("withdrawal", "ethereum", ETH, "Official Sanctions Match", True, user="colleague-c")
    saved("ethereum", ETH, "Official Sanctions Match", user="other-tenant", tenant="tenant-2")
    d = risk(cid)
    assert d["consolidated_result"] == "Insufficient Data" and d["transfers"] == []
    become("other-tenant", tenant_id="tenant-2")
    risk(cid, status=404)


def test_falls_back_to_the_customer_screen_all_result(monkeypatch):
    cid = customer(("bitcoin", BTC))

    async def fake_screen(payload, user):
        return {"results": [{"address": a, "status": "Verified Illicit Attribution", "reasons": ["TEST FIXTURE"],
                             "freshness": {"screened_at": ago()}} for a in payload.addresses]}
    monkeypatch.setattr(customers, "screen", fake_screen)
    assert client.post(f"/api/v1/customers/{cid}/screen").status_code == 200
    become("colleague-c")  # same organisation, no saved screenings of their own
    d = risk(cid)
    assert d["consolidated_result"] == "Verified Illicit Attribution"
    assert d["addresses"][0]["source"] == "customer_screen_all"


def test_profile_overall_ranks_insufficient_above_no_match():
    assert customers.worst(["No Direct Match Found", "Insufficient Data"]) == "Insufficient Data"
    assert customers.worst(["Insufficient Data", "High-Risk Exposure"]) == "High-Risk Exposure"
    assert customers.worst([None, "bogus"]) is None
