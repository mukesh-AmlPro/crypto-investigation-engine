"""Saved transaction screenings and the transaction-level result (S7.21.02). All data is TEST FIXTURE data."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import transfer
from app.db import connect
from app.intel import screening, transaction_screenings
from app.main import app
from tests.test_screening import CLEAN, REPORTED, SANCTIONED, SCAMMER, Fake, load_dataset
from tests.test_screening_queue import become, queue

client = TestClient(app)
TX = "test-transaction-hash-001"


class Chain(Fake):
    participants = None  # override: list of (from, to) pairs

    async def transaction(self, tx_hash):
        if Chain.participants is None:
            return await super().transaction(tx_hash)
        return self.tx_result(tx_hash, transfers=[
            transfer("bitcoin", tx_hash, from_address=f, to_address=t, amount="1", asset="BTC", source="TEST FIXTURE")
            for f, t in Chain.participants], extra={"source": "TEST FIXTURE"})


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(Chain, "participants", None)
    monkeypatch.setattr(screening, "get_adapter", lambda n: Chain())
    monkeypatch.setattr("app.chains.registry.get_adapter", lambda n, include_disabled=False: Chain())
    load_dataset()


def screen_tx(tx_hash=TX, network="bitcoin"):
    r = client.post("/api/v1/intel/screen/transaction", json={"network": network, "tx_hash": tx_hash})
    assert r.status_code == 200, r.text
    return r.json()


def history(**params):
    r = client.get("/api/v1/intel/screen/transaction/history", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_transaction_result_is_the_most_serious_participant_and_is_saved():
    d = screen_tx()
    assert d["overall"]["status"] == "Official Sanctions Match"
    assert "3 of 4 screened participant(s) have a finding" in d["overall"]["reasons"][0]
    assert d["saved"]["status"] == "saved"
    assert "not read" in d["scope"]
    h = history(network="bitcoin", tx_hash=TX)
    assert len(h["items"]) == 1 and h["truncated"] is False
    item = h["items"][0]
    assert item["id"] == d["saved"]["id"] and item["status"] == "Official Sanctions Match"
    assert item["counts"] == {"Official Sanctions Match": 1, "Verified Illicit Attribution": 1,
                              "Suspicious / Under Review": 1, "No Direct Match Found": 1}
    assert {p["address"] for p in item["participants"]} == {CLEAN, SANCTIONED, SCAMMER, REPORTED}
    assert item["sanctions_snapshot_id"] == "v1" and item["transaction_source"] == "TEST FIXTURE"
    assert "not proof" in h["note"] and "low risk" in h["note"]


def test_clean_participants_give_no_direct_match_but_a_participant_cap_does_not():
    Chain.participants = [(CLEAN, "tb1-other")]
    d = screen_tx()
    assert d["overall"]["status"] == "No Direct Match Found"
    assert d["overall"]["reasons"] == ["None of the 2 screened participants matched."]
    Chain.participants = [(f"tb1-a{i}", f"tb1-b{i}") for i in range(20)]
    d = screen_tx("test-transaction-hash-002")
    assert d["addresses_truncated"] is True and d["addresses_screened"] == 25
    assert d["overall"]["status"] == "Insufficient Data"
    assert any("participant limit" in r for r in d["overall"]["reasons"])
    assert history(network="bitcoin", tx_hash="test-transaction-hash-002")["items"][0]["participants_truncated"] is True


def test_overall_never_reads_clean_for_unknown_or_missing_results():
    assert transaction_screenings.overall([], False)["status"] == "Insufficient Data"
    assert transaction_screenings.overall([{"status": "new-status"}, {"status": "No Direct Match Found"}],
                                          False)["status"] == "Suspicious / Under Review"
    stale = transaction_screenings.overall([{"status": "Insufficient Data"}, {"status": "No Direct Match Found"}], False)
    assert stale["status"] == "Insufficient Data" and "cannot be given" in stale["reasons"][0]
    # A finding stays the result when the cap was also reached, and the cap is still reported.
    capped = transaction_screenings.overall([{"status": "High-Risk Exposure"}], True)
    assert capped["status"] == "High-Risk Exposure" and len(capped["reasons"]) == 2


def test_participants_enter_the_review_queue_without_clearing_earlier_address_findings():
    screen_tx()
    items = {i["address"]: i for i in queue()["items"]}
    assert set(items) == {SANCTIONED, SCAMMER, REPORTED}
    assert all(i["last_screening_complete"] is False for i in items.values())
    assert queue("all")["counts"]["no_finding"] == 1  # CLEAN: incomplete screening, listed but not open


def test_history_is_newest_first_filtered_and_case_insensitive_for_hex_hashes():
    Chain.participants = [(CLEAN, "tb1-other")]
    screen_tx("0xABCDEF0123456789")
    Chain.participants = None
    screen_tx("0xabcdef0123456789")
    screen_tx("test-transaction-hash-003")
    same = history(network="bitcoin", tx_hash="0xAbCdEf0123456789")["items"]
    assert [i["status"] for i in same] == ["Official Sanctions Match", "No Direct Match Found"]
    everything = history(limit=2)
    assert len(everything["items"]) == 2 and everything["truncated"] is True
    assert everything["items"][0]["tx_hash"] == "test-transaction-hash-003"
    assert history(offset=2)["items"][0]["tx_hash"] == "0xABCDEF0123456789"


def test_history_input_validation():
    assert client.get("/api/v1/intel/screen/transaction/history", params={"network": "nope"}).status_code == 404
    assert client.get("/api/v1/intel/screen/transaction/history", params={"tx_hash": TX}).status_code == 422
    assert client.get("/api/v1/intel/screen/transaction/history", params={"limit": 101}).status_code == 422


def test_history_is_private_to_the_investigator_and_the_tenant():
    screen_tx()
    become("other-1")
    assert history()["items"] == []
    become("admin-2", tenant_id="tenant-other", role="super_admin")
    assert history(network="bitcoin", tx_hash=TX)["items"] == []


def test_saved_records_are_append_only():
    screen_tx()
    for statement in ("UPDATE transaction_screenings SET status='No Direct Match Found'",
                      "DELETE FROM transaction_screenings"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"), connect() as db:
            db.execute(statement)


def test_failed_lookup_is_not_saved():
    r = client.post("/api/v1/intel/screen/transaction", json={"network": "bitcoin", "tx_hash": "unavailable-transaction"})
    assert r.status_code == 502
    assert history()["items"] == []


def test_storage_failure_never_hides_the_screening_result(monkeypatch):
    def broken(*_):
        raise sqlite3.OperationalError("TEST FIXTURE disk full")
    monkeypatch.setattr(transaction_screenings, "record", broken)
    d = screen_tx()
    assert d["overall"]["status"] == "Official Sanctions Match"
    assert d["saved"]["status"] == "unavailable" and "disk full" not in d["saved"]["warning"]
    with connect() as db:
        usage = db.execute("SELECT status FROM search_usage WHERE metric='transaction_searches'").fetchall()
    assert [row["status"] for row in usage] == ["consumed"]


def test_history_requires_sign_in():
    saved = app.dependency_overrides.pop(get_current_user)
    try:
        assert client.get("/api/v1/intel/screen/transaction/history").status_code == 401
    finally:
        app.dependency_overrides[get_current_user] = saved


def test_mixed_participant_snapshots_do_not_inherit_the_first_version(monkeypatch):
    original = screening.screen_one

    async def varied(network, address, *args, **kwargs):
        result = await original(network, address, *args, **kwargs)
        if address == CLEAN:
            result["sanctions"]["dataset_version"] = {"id": "v2"}
        return result

    monkeypatch.setattr(screening, "screen_one", varied)
    screen_tx()
    saved = history(network="bitcoin", tx_hash=TX)["items"][0]
    assert saved["sanctions_snapshot_id"] is None
    assert any("varied across participants" in reason for reason in saved["reasons"])
    by_address = {p["address"]: p for p in saved["participants"]}
    assert by_address[CLEAN]["ofac_snapshot_id"] == "v2"
    assert by_address[SANCTIONED]["ofac_snapshot_id"] == "v1"
    assert by_address[SANCTIONED]["match_sources"] == ["confirmed: OFAC (last listed in v1)"]


def test_unknown_transfers_never_read_as_clean():
    clean = [{"status": "No Direct Match Found"}]
    result = transaction_screenings.overall(clean, False, transfers_unknown=True)
    assert result["status"] == "Insufficient Data" and "could not be read" in result["reasons"][0]
    found = transaction_screenings.overall([{"status": "Official Sanctions Match"}], False, transfers_unknown=True)
    assert found["status"] == "Official Sanctions Match" and "could not be read" in found["reasons"][1]


def test_transaction_screening_without_receipt_gives_insufficient_data(monkeypatch):
    Chain.participants = [(CLEAN, "tb1-other")]
    read = Chain.transaction

    async def without_receipt(self, tx_hash):
        return {**await read(self, tx_hash), "receipt_unavailable": True}
    monkeypatch.setattr(Chain, "transaction", without_receipt)
    assert screen_tx("test-transaction-hash-009")["overall"]["status"] == "Insufficient Data"
