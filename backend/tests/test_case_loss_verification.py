"""S8.19.04 on-chain verification of loss schedule entries (synthetic transactions only, no network calls)."""
import sqlite3

import pytest

from app import case_loss_verification as clv
from app.auth import get_current_user
from app.chains.base import NotFound, RateLimited
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "other-1", "email": "other@example.test", "display_name": "X", "role": "investigator", "tenant_id": "default", "is_active": True}
TX1 = "0x" + "ab" * 32
VICTIM = "0x" + "11" * 20
DEST = "0x" + "22" * 20


def _tx(status="success", timestamp="2026-11-01T10:00:00+00:00", transfers=None):
    if transfers is None:
        transfers = [{"from_address": VICTIM, "to_address": DEST, "amount": "1500.5", "asset": "USDT", "kind": "token"}]
    return {"network": "ethereum", "tx_hash": TX1, "status": status, "timestamp": timestamp, "transfers": transfers,
            "source": "Synthetic RPC", "source_url": "https://rpc.example.test", "retrieved_at": "2026-12-24T00:00:00+00:00"}


class FakeAdapter:
    def __init__(self, result):
        self.result, self.calls = result, 0

    async def transaction(self, tx_hash):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


ENTRY = {"occurred_on": "2026-11-01", "asset": "USDT", "amount": "1500.5"}


def _checks(result):
    return {c["check"]: c["result"] for c in result["checks"]}


def test_compare_consistent_and_partial():
    r = clv.compare(ENTRY, _tx())
    assert r["outcome"] == "consistent" and _checks(r) == {"executed": "pass", "date": "pass", "asset": "pass", "amount": "pass"}
    assert r["transfers"][0]["from_address"] == VICTIM
    # one day apart (time zone) still passes; unknown status makes it partial, not consistent
    r = clv.compare({**ENTRY, "occurred_on": "2026-10-31"}, _tx(status=None))
    assert _checks(r)["date"] == "pass" and _checks(r)["executed"] == "unknown" and r["outcome"] == "partial"
    # unix seconds, and an amount split over two transfers
    split = [{"amount": "1000", "asset": "usdt"}, {"amount": "500.50", "asset": "USDT"}, {"amount": "3", "asset": "ETH"}]
    r = clv.compare(ENTRY, _tx(timestamp=1793527200, transfers=split))
    assert r["outcome"] == "consistent" and "together" in r["checks"][3]["detail"]
    # an unknown-amount entry: amount is not checked and does not block a consistent outcome
    r = clv.compare({**ENTRY, "amount": None}, _tx())
    assert _checks(r)["amount"] == "not_checked" and r["outcome"] == "consistent"


@pytest.mark.parametrize("tx,check", [
    (_tx(status="failed"), "executed"),
    (_tx(timestamp="2026-11-05T00:00:00Z"), "date"),
    (_tx(transfers=[{"amount": "1500.5", "asset": "USDC"}]), "asset"),
    (_tx(transfers=[{"amount": "1500.49", "asset": "USDT"}, {"amount": "7", "asset": "USDT"}]), "amount"),
])
def test_compare_inconsistent(tx, check):
    r = clv.compare(ENTRY, tx)
    assert r["outcome"] == "inconsistent" and _checks(r)[check] == "fail"


def test_compare_no_transfers_or_time_is_partial():
    r = clv.compare(ENTRY, _tx(timestamp=None, transfers=[]))
    assert r["outcome"] == "partial" and _checks(r)["date"] == "unknown" and _checks(r)["asset"] == "unknown"
    assert "amount" not in _checks(r)


def _case(client, monkeypatch, adapter):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    monkeypatch.setattr(clv, "get_adapter", lambda network: adapter)
    cid = client.post("/api/v1/cases", json={"title": "Loss case"}).json()["id"]
    url = f"/api/v1/cases/{cid}/losses"
    entry = client.post(url, json={"occurred_on": "2026-11-01", "asset": "USDT", "basis": "confirmed", "amount": "1500.50",
                                   "network": "ethereum", "tx_hash": TX1}).json()
    return cid, url, entry


def test_verify_stores_check_and_shows_it_on_the_schedule(client, monkeypatch):
    adapter = FakeAdapter(_tx())
    cid, url, entry = _case(client, monkeypatch, adapter)
    r = client.post(f"{url}/{entry['id']}/verify")
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["outcome"] == "consistent" and v["source"] == "Synthetic RPC" and v["created_by"] == OWNER["email"]
    assert [c["check"] for c in v["checks"]] == ["found", "executed", "date", "asset", "amount"]
    assert adapter.calls == 1
    d = client.get(url).json()
    assert d["items"][0]["verification"]["outcome"] == "consistent"
    assert d["items"][0]["basis"] == "confirmed"   # the check never changes the analyst's basis
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{cid}/events").json()]
    assert "loss_entry_verified" in events
    lst = client.get(f"/api/v1/cases/{cid}/loss-verifications").json()
    assert lst["latest_counts"]["consistent"] == 1 and "does not show who controlled" in lst["note"]


def test_disagreeing_check_becomes_a_reconciliation_issue(client, monkeypatch):
    adapter = FakeAdapter(_tx(transfers=[{"amount": "15", "asset": "USDT"}]))
    cid, url, entry = _case(client, monkeypatch, adapter)
    assert client.post(f"{url}/{entry['id']}/verify").json()["outcome"] == "inconsistent"
    issues = client.get(url).json()["reconciliation"]["issues"]
    assert any(i["kind"] == "onchain_check_disagrees" and i["entry_ids"] == [entry["id"]] for i in issues)
    # a later consistent check clears the issue; both checks stay in the history
    adapter.result = _tx()
    assert client.post(f"{url}/{entry['id']}/verify").json()["outcome"] == "consistent"
    issues = client.get(url).json()["reconciliation"]["issues"]
    assert not any(i["kind"] == "onchain_check_disagrees" for i in issues)
    assert len(client.get(f"/api/v1/cases/{cid}/loss-verifications").json()["items"]) == 2


def test_not_found_and_unavailable(client, monkeypatch):
    adapter = FakeAdapter(NotFound("no such transaction"))
    cid, url, entry = _case(client, monkeypatch, adapter)
    v = client.post(f"{url}/{entry['id']}/verify").json()
    assert v["outcome"] == "not_found" and v["checks"][0]["result"] == "fail"
    adapter.result = RateLimited("slow down secret-token-abc")
    v = client.post(f"{url}/{entry['id']}/verify").json()
    assert v["outcome"] == "unavailable" and "rate limited" in v["checks"][0]["detail"]
    assert "secret-token" not in str(v)   # provider error text is not stored
    adapter.result = RuntimeError("boom")
    assert client.post(f"{url}/{entry['id']}/verify").json()["outcome"] == "unavailable"
    issues = client.get(url).json()["reconciliation"]["issues"]
    assert not any(i["kind"] == "onchain_check_disagrees" for i in issues)   # unavailable concludes nothing


def test_refusals_and_access(client, monkeypatch):
    adapter = FakeAdapter(_tx())
    cid, url, entry = _case(client, monkeypatch, adapter)
    est = client.post(url, json={"occurred_on": "2026-11-02", "asset": "USDT", "basis": "estimated", "amount": "10",
                                 "basis_note": "Bank statement"}).json()
    assert client.post(f"{url}/{est['id']}/verify").status_code == 422      # no transaction cited
    assert client.post(f"{url}/missing/verify").status_code == 404
    client.post(f"/api/v1/cases/{cid}/members", json={"email": "analyst@example.test", "access": "viewer"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert client.post(f"{url}/{entry['id']}/verify").status_code == 404   # viewers read, do not run checks
    assert client.get(f"/api/v1/cases/{cid}/loss-verifications").status_code == 200
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.post(f"{url}/{entry['id']}/verify").status_code == 404
    assert client.get(f"/api/v1/cases/{cid}/loss-verifications").status_code == 404
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    client.post(f"{url}/{entry['id']}/retract", json={"reason": "Entered in error"})
    assert client.post(f"{url}/{entry['id']}/verify").status_code == 409
    assert adapter.calls == 0


def test_checks_are_append_only(client, monkeypatch, tmp_path):
    adapter = FakeAdapter(_tx())
    cid, url, entry = _case(client, monkeypatch, adapter)
    client.post(f"{url}/{entry['id']}/verify")
    from app.db import connect
    with connect() as db:
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("UPDATE case_loss_verifications SET outcome='consistent'")
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("DELETE FROM case_loss_verifications")


class FakeEVM(FakeAdapter):
    symbol, chain_id, etherscan_key, history_kind, history_url = "ETH", 1, None, "blockscout", "https://explorer.example.test"

    def __init__(self, result, internal):
        super().__init__(result)
        self.internal, self.asked = internal, []

    async def request(self, method, url, params=None, source=None):
        self.asked.append(params)
        if isinstance(self.internal, Exception):
            raise self.internal
        return self.internal


def test_native_coin_moved_inside_a_contract_call_is_found(client, monkeypatch):
    """2027-01-01 production: the Ronin bridge ETH withdrawal checked as partial, because its ETH left the bridge in an internal call."""
    bridge, thief = "0x" + "1a" * 20, "0x" + "09" * 20
    rows = {"status": "1", "result": [
        {"from": bridge, "to": thief, "value": str(173600 * 10 ** 18), "type": "call", "isError": "0"},
        {"from": bridge, "to": thief, "value": "5", "type": "delegatecall", "isError": "0"},     # repeats a value, moves nothing
        {"from": bridge, "to": DEST, "value": str(10 ** 18), "type": "call", "isError": "1"}]}   # failed call moved nothing
    adapter = FakeEVM(_tx(transfers=[]), rows)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    monkeypatch.setattr(clv, "get_adapter", lambda network: adapter)
    cid = client.post("/api/v1/cases", json={"title": "Bridge case"}).json()["id"]
    url = f"/api/v1/cases/{cid}/losses"
    entry = client.post(url, json={"occurred_on": "2026-11-01", "asset": "ETH", "basis": "estimated", "amount": "173600", "basis_note": "publicly reported amount",
                                   "network": "ethereum", "tx_hash": TX1}).json()
    v = client.post(f"{url}/{entry['id']}/verify").json()
    assert v["outcome"] == "consistent" and _checks(v)["amount"] == "pass"
    assert v["transfers"] == [{"from_address": bridge, "to_address": thief, "amount": "173600", "asset": "ETH", "contract": None, "kind": "internal"}]
    assert "transfers inside contract calls: Blockscout" in v["source"] and adapter.asked[0]["txhash"] == TX1


@pytest.mark.parametrize("internal", [{"status": "0", "message": "No transactions found", "result": []}, RateLimited("busy")])
def test_no_internal_transfer_or_no_explorer_keeps_the_check_partial(client, monkeypatch, internal):
    adapter = FakeEVM(_tx(transfers=[]), internal)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    monkeypatch.setattr(clv, "get_adapter", lambda network: adapter)
    cid = client.post("/api/v1/cases", json={"title": "Bridge case"}).json()["id"]
    url = f"/api/v1/cases/{cid}/losses"
    entry = client.post(url, json={"occurred_on": "2026-11-01", "asset": "ETH", "basis": "estimated", "amount": "1", "basis_note": "reported by the client",
                                   "network": "ethereum", "tx_hash": TX1}).json()
    v = client.post(f"{url}/{entry['id']}/verify").json()
    assert v["outcome"] == "partial" and _checks(v)["asset"] == "unknown" and v["source"] == "Synthetic RPC"


def test_token_entries_do_not_read_internal_transfers(client, monkeypatch):
    adapter = FakeEVM(_tx(), {"status": "1", "result": []})
    _cid, url, entry = _case(client, monkeypatch, adapter)
    assert client.post(f"{url}/{entry['id']}/verify").json()["outcome"] == "consistent" and adapter.asked == []
