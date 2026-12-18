"""Deposit and withdrawal screening (S7.21.03, S7.21.04). All data is TEST FIXTURE data."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import ChainError, transfer
from app.db import connect
from app.intel import screening, transfer_screenings
from app.main import app
from tests.test_screening import BROKEN, CLEAN, PEER, REPORTED, SANCTIONED, SCAMMER, Fake, load_dataset
from tests.test_screening_queue import become, queue

client = TestClient(app)
DEPOSIT = "tb1-customer-deposit"
TX = "test-deposit-hash-0001"


class Chain(Fake):
    rows = None  # list of (from or [inputs], to, amount, asset)
    fail = False

    async def transaction(self, tx_hash):
        if Chain.fail:
            raise ChainError("TEST FIXTURE provider outage")
        items = []
        for sender, to, amount, asset in Chain.rows or []:
            inputs = sender if isinstance(sender, list) else [sender]
            item = transfer("bitcoin", tx_hash, from_address=inputs[0], to_address=to, amount=amount, asset=asset,
                            source="TEST FIXTURE")
            if isinstance(sender, list):
                item["input_addresses"] = inputs
            items.append(item)
        return self.tx_result(tx_hash, transfers=items, extra={"source": "TEST FIXTURE"})


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(Chain, "rows", None)
    monkeypatch.setattr(Chain, "fail", False)
    monkeypatch.setattr(screening, "get_adapter", lambda n: Chain())
    monkeypatch.setattr("app.chains.registry.get_adapter", lambda n, include_disabled=False: Chain())
    monkeypatch.setattr("app.intel.trace.get_adapter", lambda n, *a, **k: Chain())
    load_dataset()


def deposit(tx_hash=TX, address=DEPOSIT, status=200):
    r = client.post("/api/v1/intel/screen/deposit", json={"network": "bitcoin", "tx_hash": tx_hash,
                                                           "deposit_address": address})
    assert r.status_code == status, r.text
    return r.json()


def withdrawal(address, status=200):
    r = client.post("/api/v1/intel/screen/withdrawal", json={"network": "bitcoin", "address": address})
    assert r.status_code == status, r.text
    return r.json()


def history(**params):
    r = client.get("/api/v1/intel/screen/transfer/history", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_deposit_screens_only_the_senders_to_the_deposit_address():
    Chain.rows = [(SCAMMER, DEPOSIT, "0.5", "BTC"), (CLEAN, DEPOSIT, "0.25", "BTC"), (SANCTIONED, "tb1-elsewhere", "9", "BTC")]
    d = deposit()
    assert [r["address"] for r in d["results"]] == [SCAMMER, CLEAN]  # the unrelated sender is not a source of funds
    assert d["received"] == [{"asset": "BTC", "contract": None, "amount": "0.75"}]
    assert d["overall"]["status"] == "Verified Illicit Attribution"
    assert d["overall"]["review_required"] is True and d["overall"]["action"] == "Review before crediting this deposit."
    assert all(r["freshness"]["transactions_retrieved_at"] for r in d["results"])  # senders' counterparties were read
    assert "not traced" in d["scope"] and "not proof" in d["note"]
    assert d["saved"]["status"] == "saved"
    item = history(direction="deposit")["items"][0]
    assert item["id"] == d["saved"]["id"] and item["tx_hash"] == TX and item["address"] == DEPOSIT
    assert item["review_required"] is True and item["sanctions_snapshot_id"] == "v1"
    assert {s["address"] for s in item["screened"]} == {SCAMMER, CLEAN}
    # The senders enter the address screening queue, so the finding is listed for review.
    assert SCAMMER in {e["address"] for e in queue()["items"]}


def test_utxo_inputs_are_all_senders_and_a_sender_cap_never_reads_clean():
    Chain.rows = [([CLEAN, "tb1-in2"], DEPOSIT, "1", "BTC"), ([DEPOSIT], DEPOSIT, "3", "BTC")]
    d = deposit()
    assert [r["address"] for r in d["results"]] == [CLEAN, "tb1-in2"]
    assert d["received"][0]["amount"] == "1"  # change back to itself is not a deposit
    assert d["overall"]["status"] == "No Direct Match Found" and d["overall"]["review_required"] is False
    assert "not clearance" in d["overall"]["action"]
    Chain.rows = [([f"tb1-in{i}" for i in range(7)], DEPOSIT, "1", "BTC")]
    d = deposit("test-deposit-hash-0002")
    assert d["senders_found"] == 7 and len(d["results"]) == transfer_screenings.MAX_SOURCES
    assert d["senders_truncated"] is True and d["overall"]["status"] == "Insufficient Data"
    assert d["overall"]["review_required"] is True and any("sender limit" in r for r in d["overall"]["reasons"])


def test_sender_history_outage_is_insufficient_data_not_clean():
    Chain.rows = [(BROKEN, DEPOSIT, "1", "BTC")]
    d = deposit()
    assert d["overall"]["status"] == "Insufficient Data" and d["overall"]["review_required"] is True
    assert "incomplete" in d["overall"]["review_reasons"][0]


def test_deposit_refusals_and_quota_release():
    Chain.rows = [(CLEAN, "tb1-someone-else", "1", "BTC")]
    assert "does not receive funds" in deposit(status=422)["detail"]
    assert "Deposit address" in deposit(address="0xnot-bitcoin", status=422)["detail"]
    Chain.fail = True
    assert deposit(status=502)["detail"]["code"] == "provider_error"
    r = client.post("/api/v1/intel/screen/deposit", json={"network": "not-a-chain", "tx_hash": TX, "deposit_address": DEPOSIT})
    assert r.status_code == 404
    with connect() as db:
        statuses = {row["status"] for row in db.execute("SELECT status FROM search_usage WHERE metric='transaction_searches'")}
    assert "consumed" not in statuses  # failed lookups are not charged
    assert history()["items"] == []  # and nothing is saved


def test_deposit_without_attributable_sender_asks_for_review():
    Chain.rows = [("coinbase", DEPOSIT, "3.125", "BTC")]
    d = deposit()
    assert d["results"] == [] and d["overall"]["status"] == "Insufficient Data"
    assert d["overall"]["review_required"] is True
    assert any("No sending address" in r for r in d["overall"]["reasons"])


def test_withdrawal_destination_result_and_exposure():
    d = withdrawal(PEER)
    assert d["overall"]["status"] == "High-Risk Exposure"
    assert d["overall"]["action"] == "Review before releasing this withdrawal."
    assert d["results"][0]["direct_exposure"][0]["address"] == SANCTIONED
    d = withdrawal(CLEAN)
    assert d["overall"]["status"] == "No Direct Match Found" and d["overall"]["review_required"] is False
    d = withdrawal(BROKEN)
    assert d["overall"]["status"] == "Insufficient Data" and d["overall"]["review_required"] is True
    assert "Destination address" in withdrawal("0xnot-bitcoin", status=422)["detail"]
    h = history(direction="withdrawal", network="bitcoin", address=PEER)
    assert [i["status"] for i in h["items"]] == ["High-Risk Exposure"] and h["items"][0]["tx_hash"] is None
    assert len(history(direction="withdrawal")["items"]) == 3
    assert history(direction="deposit")["items"] == []


def test_workspace_policy_always_review_category_asks_for_review():
    # A community scam label gives Suspicious / Under Review already; policy adds its own reason.
    d = withdrawal(REPORTED)
    assert d["overall"]["status"] == "Suspicious / Under Review"
    assert not any("always reviews" in r for r in d["overall"]["review_reasons"])  # generic policy: no 'scam'
    pol = {"jurisdiction": "generic", "review_score": 60, "always_review": ["scam"]}
    decided = transfer_screenings.decide("withdrawal", [{"status": "No Direct Match Found", "labels": [{"category": "scam"}]}],
                                         False, pol)
    assert decided["status"] == "No Direct Match Found" and decided["review_required"] is True
    assert decided["review_reasons"] == ["Categories your review policy always reviews: scam."]
    exposure = transfer_screenings.decide("deposit", [{"status": "No Direct Match Found", "labels": [],
                                                       "direct_exposure": [{"sanctions": "Confirmed sanctions address match",
                                                                            "labels": []}]}], False,
                                          {"always_review": ["sanctioned"]})
    assert exposure["review_required"] is True


def test_history_is_private_to_the_investigator_and_append_only():
    r = client.get("/api/v1/intel/screen/transfer/history", params={"address": CLEAN})
    assert r.status_code == 422  # an address needs its network
    become("transfer-owner")
    try:
        withdrawal(CLEAN)
        assert len(history()["items"]) == 1
        become("transfer-other")
        assert history()["items"] == []
        become("transfer-owner", tenant_id="other-tenant")
        assert history()["items"] == []
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    with connect() as db, pytest.raises(sqlite3.DatabaseError):
        db.execute("UPDATE transfer_screenings SET status='No Direct Match Found'")
    with connect() as db, pytest.raises(sqlite3.DatabaseError):
        db.execute("DELETE FROM transfer_screenings")


def test_save_failure_never_hides_the_result(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("TEST FIXTURE storage failure")
    monkeypatch.setattr(transfer_screenings, "_save", broken)
    d = withdrawal(SANCTIONED)
    assert d["overall"]["status"] == "Official Sanctions Match"
    assert d["saved"]["status"] == "unavailable" and "could not be saved" in d["saved"]["warning"]
