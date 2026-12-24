"""S8.19.03 receipt extraction (synthetic receipts only, no network calls)."""
import sqlite3

import pytest

from app import case_receipts as cr
from app.auth import get_current_user
from app.main import app
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "O", "role": "investigator", "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "A", "role": "investigator", "tenant_id": "default", "is_active": True}
OTHER = {"id": "other-1", "email": "other@example.test", "display_name": "X", "role": "investigator", "tenant_id": "default", "is_active": True}
HEX = "ab" * 32
EVM = "0x" + "cd" * 32
TRON = "TJRabPrwbZy45sbavfcjinPJC18kjpRTv8"
EVM_ADDR = "0x" + "11" * 20

RECEIPT = f"""Withdrawal successful
Amount: 1,500.50 USDT
Network fee: 1 USDT
Network: TRC20
Address: {TRON}
TxID: {HEX}
Date: 2026-11-01 10:00:00 (UTC)
Value approx $1,500.12 · Contact support@example.test or +91 98765 43210"""


def test_extracts_a_tron_withdrawal_and_suggests_one_entry():
    r = cr.extract(RECEIPT)
    c = r["candidates"]
    assert [t["tx_hash"] for t in c["transactions"]] == [HEX] and c["transactions"][0]["networks"] == ["tron"]
    assert c["addresses"] == [{"address": TRON, "networks": ["tron"], "hint": ""}]
    assert [(a["amount"], a["asset"], a["fee"]) for a in c["amounts"]] == [("1500.5", "USDT", False), ("1", "USDT", True)]
    assert c["reported_values"] == [{"amount": "1500.12", "currency": "USD", "raw": "$1,500.12"}]
    assert [d["value"] for d in c["dates"]] == ["2026-11-01"]
    assert c["suggested_loss_entry"] == {"occurred_on": "2026-11-01", "asset": "USDT", "amount": "1500.5", "tx_hash": HEX,
                                         "network": "tron", "reported_value": "1500.12", "reported_currency": "USD"}
    assert "basis" not in c["suggested_loss_entry"]       # the analyst chooses the basis
    assert r["dropped"] == {"Indian phone number": 1, "e-mail address": 1}
    flat = str(c)
    assert "support@example.test" not in flat and "98765" not in flat


def test_evm_hash_without_named_network_is_not_assigned_one():
    c = cr.extract(f"Sent 0.25 ETH to {EVM_ADDR} on Nov 3, 2026. Transaction {EVM}")["candidates"]
    assert c["transactions"][0]["format"] == "evm" and c["transactions"][0]["networks"] == ["evm"]
    assert c["addresses"][0]["networks"] == ["evm"] and "EVM" in c["addresses"][0]["hint"]
    assert c["suggested_loss_entry"]["network"] == ""      # 'evm' is not a network: the analyst picks one
    assert c["suggested_loss_entry"]["occurred_on"] == "2026-11-03"
    c = cr.extract(f"ERC-20 transfer 10 USDC tx {EVM} date 2026-11-04")["candidates"]
    assert c["transactions"][0]["networks"] == ["ethereum"] and c["suggested_loss_entry"]["network"] == "ethereum"


@pytest.mark.parametrize("text,reason", [
    ("Paid 100 USDT on 2026-11-01, receipt attached", "no transaction hash"),
    (f"tx {HEX} and tx {'ef' * 32}, 5 USDT, 2026-11-01", "more than one transaction hash"),
    (f"tx {HEX} 5 USDT and 7 USDC on 2026-11-01", "more than one crypto amount"),
    (f"tx {HEX} 5 USDT on 03/04/2026", "date is ambiguous"),
    (f"tx {HEX} 5 USDT on 2026-11-01 and 2026-11-02", "more than one date"),
    (f"tx {HEX} INR 95,000 on 2026-11-01", "no crypto amount"),
])
def test_no_suggestion_when_ambiguous(text, reason):
    c = cr.extract(text)["candidates"]
    assert c["suggested_loss_entry"] is None and reason in c["not_suggested_because"]


def test_dates_numbers_and_fiat():
    c = cr.extract("On 03/04/2026 and 25/10/2026 and 1 Nov 2026 we paid ₹95,000 (Rs 95000) for 1,000 USDT; USDT: 2.5")["candidates"]
    amb = [d for d in c["dates"] if d["ambiguous"]]
    assert amb and amb[0]["readings"] == ["2026-03-04", "2026-04-03"] and amb[0]["value"] is None
    assert {d["value"] for d in c["dates"] if not d["ambiguous"]} == {"2026-10-25", "2026-11-01"}
    assert {(f["amount"], f["currency"]) for f in c["reported_values"]} == {("95000", "INR")}   # fiat never a crypto amount
    assert {(a["amount"], a["asset"]) for a in c["amounts"]} == {("1000", "USDT"), ("2.5", "USDT")}
    # time zone words and network labels are not assets
    c = cr.extract("10:00 UTC 5 TRC20 7 BEP20")["candidates"]
    assert c["amounts"] == []


def test_format_only_addresses_need_the_network_named():
    sol = "7EcDhSYGxXyscszYEp35KHN8vvw3svAuLKTzXwCFLtV"
    assert cr.extract(f"Sent to {sol} yesterday")["candidates"]["addresses"] == []
    assert cr.extract(f"Solana transfer to {sol}")["candidates"]["addresses"][0]["networks"] == ["solana"]


def test_secrets_are_refused():
    with pytest.raises(ValueError, match="private key"):
        cr.extract("private key: " + "1f" * 32 + " amount 5 USDT")


def _case(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Receipt case"}).json()["id"]
    return cid, f"/api/v1/cases/{cid}/receipts"


def test_api_stores_hash_not_text_and_records_event(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    r = client.post(url, json={"label": "Exchange withdrawal e-mail", "text": RECEIPT})
    assert r.status_code == 201, r.text
    rec = r.json()
    import hashlib
    assert rec["text_sha256"] == hashlib.sha256(RECEIPT.encode()).hexdigest() and rec["char_count"] == len(RECEIPT)
    assert rec["candidates"]["suggested_loss_entry"]["tx_hash"] == HEX and "not stored" in rec["note"]
    assert "text" not in rec
    from app.db import connect
    with connect() as db:
        row = dict(db.execute("SELECT * FROM case_receipt_extractions WHERE id=?", (rec["id"],)).fetchone())
    assert "Withdrawal successful" not in str(row) and "support@example.test" not in str(row)
    assert client.get(url).json()["items"][0]["id"] == rec["id"]
    events = client.get(f"/api/v1/cases/{cid}/events").json()
    ev = [e for e in events if e["event_type"] == "receipt_extracted"]
    assert ev and "support@example.test" not in str(ev)
    # nothing was added to the loss schedule automatically
    assert client.get(f"/api/v1/cases/{cid}/losses").json()["items"] == []


def test_api_refusals_and_access(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    assert client.post(url, json={"label": "x", "text": RECEIPT}).status_code == 422               # label too short
    assert client.post(url, json={"label": "From a@example.test", "text": RECEIPT}).status_code == 422
    r = client.post(url, json={"label": "Wallet screen", "text": "private key: " + "1f" * 32})
    assert r.status_code == 422 and "1f1f" not in r.text
    assert client.post(url, json={"label": "Long", "text": "a" * (cr.MAX_TEXT + 1)}).status_code == 422
    assert client.post(url, json={"label": "Receipt", "text": RECEIPT, "extra": 1}).status_code == 422
    client.post(f"/api/v1/cases/{cid}/members", json={"email": "analyst@example.test", "access": "viewer"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: MATE)
    assert client.post(url, json={"label": "Receipt", "text": RECEIPT}).status_code == 404   # viewers read only
    assert client.get(url).status_code == 200
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OTHER)
    assert client.get(url).status_code == 404
    assert client.post(url, json={"label": "Receipt", "text": RECEIPT}).status_code == 404
    assert client.get("/api/v1/cases/missing/receipts").status_code == 404


def test_extractions_are_append_only(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    client.post(url, json={"label": "Receipt", "text": RECEIPT})
    from app.db import connect
    with connect() as db:
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("UPDATE case_receipt_extractions SET label='changed'")
        with pytest.raises(sqlite3.DatabaseError):
            db.execute("DELETE FROM case_receipt_extractions")
