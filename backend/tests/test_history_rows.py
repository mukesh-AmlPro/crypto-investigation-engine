"""Rows that a source lists but that move no value, or another value than it seems. Shapes from real answers (2026-12-25); names are TEST FIXTURES."""
import asyncio
import json

import httpx
import pytest

from app.chains import base
from app.chains.registry import get_adapter
from app.chains.vectors import VALID

A, B, C = ("0x" + x * 32 for x in ("a1", "b2", "c3"))
SUI = "0x" + "0" * 63 + "2::sui::SUI"


@pytest.fixture
def answers(monkeypatch):
    def install(*routes):
        def reply(request):
            for part, payload in routes:
                if part in str(request.url):
                    return httpx.Response(200, json=payload(request) if callable(payload) else payload)
            return httpx.Response(404, json={})
        monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(reply))
        base.CACHE.items.clear()
    yield install
    base.CACHE.items.clear()


def rows(network, address):
    return [(i["direction"], i["amount"], i["asset"], i["from_address"], i["to_address"]) for i in asyncio.run(get_adapter(network).history(address))["items"]]


# ---------------------------------------------------------------- Sui
def sui_tx(digest, sender, changes, payer=None, status="SUCCESS", gas=(100000, 2318000, 2317768)):
    return {"digest": digest, "sender": {"address": sender}, "gasInput": {"gasSponsor": {"address": payer or sender}},
            "effects": {"status": status, "timestamp": "2026-01-01T00:00:00Z", "checkpoint": {"sequenceNumber": 5}, "gasEffects": {"gasSummary": dict(zip(("computationCost", "storageCost", "storageRebate"), gas))},
                        "balanceChanges": {"nodes": [{"owner": {"address": o}, "coinType": {"repr": SUI}, "amount": str(v)} for o, v in changes]}}}


@pytest.mark.parametrize("tx, expected", [
    (sui_tx("D1", A, [(A, -100232)]), []),  # only the network fee: every one of 30 real rows was like this
    (sui_tx("D2", A, [(A, 900)], gas=(100, 0, 1000)), []),  # a storage refund larger than the fee is no payment either
    (sui_tx("D3", A, [(A, -2_000_100_232), (B, 2_000_000_000)]), [("out", "2", "SUI", A, B)]),
    (sui_tx("D4", A, [(A, -2_000_000_000), (B, 2_000_000_000), (C, -100232)], payer=C), [("out", "2", "SUI", A, B)]),  # somebody else pays the fee
    (sui_tx("D5", B, [(A, -100232)], payer=A), []),
    (sui_tx("D6", A, [(A, -100232)], status="FAILURE"), [])])
def test_the_sui_network_fee_is_not_a_payment(answers, tx, expected):
    answers(("sui", {"data": {"transactions": {"pageInfo": {}, "nodes": [tx]}}}))
    assert rows("sui", A) == expected


# ---------------------------------------------------------------- Stellar
G, H, I = VALID["stellar"][0], "GRECEIVER", "GISSUER"
PATH = {"type": "path_payment_strict_send", "transaction_hash": "h", "created_at": "2026-01-01T00:00:00Z", "amount": "4.8569382", "asset_type": "credit_alphanum4", "asset_code": "USDZ", "asset_issuer": I,
        "source_amount": "86.5300000", "source_asset_type": "credit_alphanum4", "source_asset_code": "ZARZ", "source_asset_issuer": I, "transaction_successful": True}


def stellar(answers, *records):
    answers(("/payments", {"_embedded": {"records": list(records)}}))
    return rows("stellar", G)


def test_a_stellar_path_payment_leaves_in_the_senders_asset(answers):
    assert stellar(answers, {**PATH, "from": G, "to": H}) == [("out", "86.5300000", "ZARZ", G, H)]
    assert stellar(answers, {**PATH, "from": H, "to": G}) == [("in", "4.8569382", "USDZ", H, G)]
    assert stellar(answers, {**PATH, "from": G, "to": G})[0][0] == "self"


def test_a_stellar_token_that_calls_itself_xlm_is_a_token(answers):
    answers(("/payments", {"_embedded": {"records": [{**PATH, "type": "payment", "from": H, "to": G, "asset_code": "XLM"}]}}))
    item = asyncio.run(get_adapter("stellar").history(G))["items"][0]
    assert item["kind"] == "token" and item["contract"] == I


# ---------------------------------------------------------------- XRP Ledger
def test_an_xrp_ledger_payment_that_changes_the_asset_leaves_in_the_senders_asset():
    me, shop = "rME", "rSHOP"
    usd = lambda v: {"currency": "USD", "issuer": "rBANK", "value": v}
    root = {"ModifiedNode": {"LedgerEntryType": "AccountRoot", "FinalFields": {"Account": me, "Balance": "7999990"}, "PreviousFields": {"Balance": "10000000"}}}
    line = {"ModifiedNode": {"LedgerEntryType": "RippleState", "FinalFields": {"Balance": {"currency": "USD", "value": "-6"}, "LowLimit": {"issuer": "rBANK"}, "HighLimit": {"issuer": me}}, "PreviousFields": {"Balance": {"currency": "USD", "value": "-10"}}}}
    pay = lambda send_max, delivered, node, who: [(i["direction"], i["amount"], i["asset"], i["contract"]) for i in get_adapter("xrp-ledger")._payment(
        {"TransactionType": "Payment", "Account": me, "Destination": shop, "SendMax": send_max, "Fee": "10", "hash": "h"}, {"TransactionResult": "tesSUCCESS", "delivered_amount": delivered, "AffectedNodes": [node]}, who)]
    assert pay("5000000", usd("1.5"), root, me) == [("out", "2", "XRP", None)] and pay("5000000", usd("1.5"), root, shop) == [("in", "1.5", "USD", "rBANK")]
    assert pay(usd("9"), "3000000", line, me) == [("out", "4", "USD", "rBANK")]
    assert pay(usd("9"), "3000000", {}, me) == [("out", None, "USD", "rBANK")], "not in the record: unknown, not the limit"
    assert pay(usd("9"), usd("1.5"), line, me) == [("out", "1.5", "USD", "rBANK")]


# ---------------------------------------------------------------- Algorand
def test_algorand_closing_an_account_moves_the_rest_and_a_clawback_names_the_holder(answers):
    me = VALID["algorand"][0]
    pay = lambda **p: {"id": "T", "tx-type": "pay", "sender": me, "fee": 1000, "round-time": 1_700_000_000, "confirmed-round": 1, "payment-transaction": p}
    token = lambda signer, **p: {**pay(), "tx-type": "axfer", "sender": signer, "asset-transfer-transaction": {"asset-id": 7, **p}}
    answers(("/v2/assets/7", {"asset": {"params": {"unit-name": "TST", "decimals": 0}}}), ("/transactions", {"transactions": [
        pay(amount=100000, receiver="BOB", **{"close-amount": 86649603, "close-remainder-to": "CAROL"}), pay(amount=0, receiver="BOB", **{"close-amount": 5_000_000, "close-remainder-to": "BOB"}),
        token("ISSUER", amount=9, receiver="ISSUER", sender=me), token(me, amount=0, receiver="BOB", **{"close-amount": 4, "close-to": "BOB"}), token(me, amount=0, receiver=me)]}))
    assert rows("algorand", me) == [("out", "0.1", "ALGO", me, "BOB"), ("out", "86.649603", "ALGO", me, "CAROL"), ("out", "0", "ALGO", me, "BOB"), ("out", "5", "ALGO", me, "BOB"),
                                    ("out", "9", "TST", me, "ISSUER"), ("out", "4", "TST", me, "BOB")]


# ---------------------------------------------------------------- TON
ME = "0:" + "1f" * 32


def ton(answers, *txs):
    answers(("/transactions", {"transactions": [{"hash": f"h{i}", "now": 1_700_000_000, "account": ME, "total_fees": "0", "out_msgs": [], **t} for i, t in enumerate(txs)], "address_book": {}}))
    return [(i["direction"], i["status"], i["amount"]) for i in asyncio.run(get_adapter("ton").history(ME))["items"]]


def test_ton_coins_stay_with_an_address_whose_contract_did_not_run(answers):
    """11 of 100 newest real transactions were 'aborted'; the coins had been credited and were not sent back."""
    silent = {"description": {"aborted": True, "compute_ph": {"skipped": True, "reason": "no_state"}}, "in_msg": {"source": "0:S", "destination": ME, "value": "100000000", "bounce": False}}
    assert ton(answers, silent) == [("in", "success", "0.1")]
    back = {**silent, "in_msg": {**silent["in_msg"], "bounce": True}, "out_msgs": [{"source": ME, "destination": "0:S", "value": "99000000", "bounced": True}]}
    assert ton(answers, back) == [("failed", "failed", "0.1"), ("failed", "failed", "0.099")]


def test_a_ton_message_to_oneself_is_no_income(answers):
    note = {"source": ME, "destination": ME, "value": "5000000"}
    assert [r[0] for r in ton(answers, {"in_msg": note}, {"out_msgs": [note]})] == ["self", "self"]


# ---------------------------------------------------------------- Solana
def solana(address, before, after):
    side = lambda held: [{"mint": "MINT", "owner": o, "uiTokenAmount": {"uiAmountString": str(v), "decimals": 0}} for o, v in held.items()]
    tx = {"slot": 1, "blockTime": 1_700_000_000, "meta": {"err": None, "fee": 5000, "preTokenBalances": side(before), "postTokenBalances": side(after)}, "transaction": {"message": {"accountKeys": [], "instructions": []}}}
    return [(i["direction"], i["amount"], i["from_address"], i["to_address"]) for i in get_adapter("solana")._movements("s", tx, address)]


@pytest.mark.parametrize("address, expected", [
    ("P", [("out", "5", "P", "R")]), ("Q", [("out", "3", "Q", "R")]), ("R", [("in", "5", "P", "R"), ("in", "3", "Q", "R")])])
def test_solana_two_senders_each_send_their_own_part(address, expected):
    assert solana(address, {"P": 5, "Q": 3, "R": 0}, {"P": 0, "Q": 0, "R": 8}) == expected


def test_solana_names_no_counterparty_when_several_send_and_several_receive():
    before, after = {"P": 5, "Q": 3, "R": 0, "S": 0}, {"P": 0, "Q": 0, "R": 4, "S": 4}
    assert solana("P", before, after) == [("out", "5", "P", None)] and solana("S", before, after) == [("in", "4", None, "S")]


def test_solana_tokens_made_or_destroyed_have_one_side():
    assert solana("P", {"P": 5}, {"P": 2}) == [("out", "3", "P", None)] and solana("P", {"P": 0}, {"P": 2}) == [("in", "2", None, "P")]


# ---------------------------------------------------------------- NEAR
def test_near_history_reads_the_new_service(answers):
    """NearBlocks switched its first version off on 2026-11-22; every NEAR history ended in HTTP 410."""
    seen = []

    def page(request):
        seen.append(str(request.url))
        base_row = {"block": {"block_height": "9"}, "block_timestamp": "1700000000000000000", "signer_account_id": "alice.near", "receiver_account_id": "wrap.near", "outcomes": {"status": True}}
        return {"data": [{**base_row, "transaction_hash": "N1", "actions": [{"action": "TRANSFER"}], "actions_agg": {"deposit": str(15 * 10 ** 23)}},
                         {**base_row, "transaction_hash": "N2", "actions": [{"action": "FUNCTION_CALL", "method": "ft_transfer"}], "actions_agg": {"deposit": "1"}},
                         {**base_row, "transaction_hash": "N3", "actions": [{"action": "FUNCTION_CALL", "method": "near_deposit"}], "actions_agg": {"deposit": str(10 ** 24)}},
                         {**base_row, "transaction_hash": "N4", "actions": [{"action": "TRANSFER"}], "actions_agg": {"deposit": "5"}, "outcomes": {"status": False}}], "meta": {"next_page": "eyJhIjoxfQ=="}}
    answers(("/v3/accounts/wrap.near/txns", page))
    near = get_adapter("near")
    d = asyncio.run(near.history("wrap.near", 4))
    assert [(i["tx_hash"], i["direction"], i["amount"]) for i in d["items"]] == [("N1", "in", "1.5"), ("N4", "failed", "0.000000000000000000000005")]
    assert "1 contract call" in d["coverage_note"] and d["complete_history"] is False
    asyncio.run(near.history("wrap.near", 4, d["next_cursor"]))
    assert "next=eyJhIjoxfQ%3D%3D" in seen[-1]
    with pytest.raises(base.InvalidCursor):
        asyncio.run(near.history("wrap.near", 4, "2"))
