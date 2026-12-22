"""S8.19.05/.13 loss schedule: confirmed, estimated and unknown losses reconciled per asset, never mixed."""
from app.auth import get_current_user
from app.case_losses import reconcile
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "other-1", "email": "other@example.test", "display_name": "X", "role": "investigator", "tenant_id": "default", "is_active": True}
TX1 = "0x" + "ab" * 32
TX2 = "0x" + "cd" * 32


def _case(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Loss case"}).json()["id"]
    return cid, f"/api/v1/cases/{cid}/losses"


def test_schedule_reconciles_per_asset_and_basis(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    client.post(f"/api/v1/cases/{cid}/incident-setup", json={"loss_transactions": [
        {"network": "ethereum", "reference": TX1.upper().replace("0X", "0x")}, {"network": "ethereum", "reference": TX2}]})
    r = client.post(url, json={"occurred_on": "2026-11-01", "asset": "usdt", "basis": "confirmed", "amount": "1500.50",
                               "network": "ethereum", "tx_hash": TX1.upper().replace("0X", "0x"), "reported_value": "1500.50", "reported_currency": "USD"})
    assert r.status_code == 201, r.text
    assert r.json()["tx_hash"] == TX1 and r.json()["asset"] == "USDT" and r.json()["amount"] == "1500.5"
    client.post(url, json={"occurred_on": "2026-11-02", "asset": "USDT", "basis": "estimated", "amount": "200", "network": "ethereum",
                           "basis_note": "Client bank statement shows purchase; wallet export not yet supplied"})
    client.post(url, json={"occurred_on": "2026-11-03", "asset": "BTC", "basis": "unknown", "basis_note": "Client cannot recall the amount"})
    d = client.get(url).json()
    rec = d["reconciliation"]
    usdt = next(g for g in rec["by_asset"] if g["asset"] == "USDT")
    assert usdt == {"asset": "USDT", "network": "ethereum", "confirmed": "1500.5", "estimated": "200", "unknown_count": 0, "entries": 2}
    btc = next(g for g in rec["by_asset"] if g["asset"] == "BTC")
    assert btc["confirmed"] == "0" and btc["unknown_count"] == 1
    assert rec["counts"] == {"confirmed": 1, "estimated": 1, "unknown": 1}
    assert rec["reported_value_by_currency"] == {"USD": {"confirmed": "1500.50", "estimated": "0.00"}}
    kinds = {i["kind"] for i in rec["issues"]}
    assert kinds == {"linked_transaction_not_scheduled", "unknown_amount"}   # TX2 linked but unscheduled; TX1 matched case-insensitively
    assert next(i for i in rec["issues"] if i["kind"] == "linked_transaction_not_scheduled")["tx_hash"] == TX2
    assert rec["complete"] is False and "never mix" in d["note"]
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{cid}/events").json()]
    assert events.count("loss_entry_added") == 3


def test_duplicates_unlinked_and_withdrawal(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    a = client.post(url, json={"occurred_on": "2026-11-01", "asset": "ETH", "basis": "confirmed", "amount": "1", "network": "ethereum", "tx_hash": TX1}).json()
    client.post(url, json={"occurred_on": "2026-11-01", "asset": "ETH", "basis": "confirmed", "amount": "1", "network": "ethereum", "tx_hash": TX1})
    rec = client.get(url).json()["reconciliation"]
    assert {i["kind"] for i in rec["issues"]} == {"duplicate_transaction", "transaction_not_linked"}
    assert client.post(f"{url}/{a['id']}/retract", json={"reason": "x"}).status_code == 422
    w = client.post(f"{url}/{a['id']}/retract", json={"reason": "Entered twice"})
    assert w.status_code == 200 and w.json()["withdrawn_by"] == OWNER["email"]
    assert client.post(f"{url}/{a['id']}/retract", json={"reason": "Entered twice"}).status_code == 409
    assert client.post(f"{url}/missing/retract", json={"reason": "Entered twice"}).status_code == 404
    d = client.get(url).json()
    assert len(d["items"]) == 2 and d["reconciliation"]["withdrawn"] == 1
    assert d["reconciliation"]["by_asset"][0]["confirmed"] == "1"
    assert {i["kind"] for i in d["reconciliation"]["issues"]} == {"transaction_not_linked"}


def test_validation_rejects_unsupported_claims(client, monkeypatch):
    _, url = _case(client, monkeypatch)
    base = {"occurred_on": "2026-11-01", "asset": "USDT"}
    bad = [
        {**base, "basis": "confirmed", "amount": "10"},                                                  # no tx
        {**base, "basis": "confirmed", "amount": "10", "network": "ethereum", "tx_hash": "0x1234"},     # bad hash
        {**base, "basis": "confirmed", "amount": "10", "network": "nowhere", "tx_hash": TX1},           # unknown network
        {**base, "basis": "estimated", "amount": "10"},                                                  # no basis note
        {**base, "basis": "unknown", "amount": "10", "basis_note": "Unclear"},                          # unknown with amount
        {**base, "basis": "estimated", "basis_note": "Statement"},                                       # no amount
        {**base, "basis": "estimated", "amount": "-1", "basis_note": "Statement"},
        {**base, "basis": "estimated", "amount": "10", "basis_note": "Statement", "reported_value": "10"},  # value without currency
        {"occurred_on": "2999-01-01", "asset": "USDT", "basis": "unknown", "basis_note": "Unclear"},    # future
        {"occurred_on": "2026-02-30", "asset": "USDT", "basis": "unknown", "basis_note": "Unclear"},    # not a date
        {**base, "basis": "unknown", "basis_note": "Unclear", "tx_hash": TX1},                           # tx without network
        {**base, "basis": "guess", "amount": "1", "basis_note": "Unclear"},
        {**base, "basis": "unknown", "basis_note": "Unclear", "extra": 1},
    ]
    for body in bad:
        assert client.post(url, json=body).status_code == 422, body
    assert client.get(url).json()["items"] == []


def test_access_controls(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    client.post(f"/api/v1/cases/{cid}/members", json={"email": "analyst@example.test", "access": "viewer"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.get(url).status_code == 404
    assert client.post(url, json={"occurred_on": "2026-11-01", "asset": "BTC", "basis": "unknown", "basis_note": "Unclear"}).status_code == 404
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert client.get(url).status_code == 200   # viewer reads
    assert client.post(url, json={"occurred_on": "2026-11-01", "asset": "BTC", "basis": "unknown", "basis_note": "Unclear"}).status_code == 404


def test_reconcile_pure_function_edge_cases():
    assert reconcile([], [])["complete"] is False
    one = [{"id": "e1", "asset": "BTC", "network": "bitcoin", "tx_hash": "aa" * 32, "amount": "0.5", "basis": "confirmed",
            "reported_value": None, "reported_currency": "", "withdrawn_at": None}]
    rec = reconcile(one, [{"network": "bitcoin", "reference": ("AA" * 32)}])
    assert rec["complete"] is True and rec["entries_without_reported_value"] == 1
    assert rec["by_asset"][0]["confirmed"] == "0.5"
