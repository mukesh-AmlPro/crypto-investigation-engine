"""Sui and Aptos adapters against recorded-format responses (TEST DATA, not investigation results)."""
import asyncio
import json

import httpx
import pytest

from app.chains import base
from app.chains.registry import get_adapter
from app.chains.validation import InvalidAddress, validate

A = "0x" + "a1" * 32
B = "0x" + "b2" * 32
C = "0x" + "c3" * 32


def run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def transport(monkeypatch):
    def install(handler):
        monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
        base.CACHE.items.clear()
    yield install
    base.CACHE.items.clear()


def test_move_address_validation():
    assert validate("sui", A.upper().replace("0X", "0x")) == A
    assert validate("aptos", "0x1") == "0x" + "0" * 63 + "1"
    for bad in ("0x1234", A + "00", "a1" * 32):
        with pytest.raises(InvalidAddress):
            validate("sui", bad)
    with pytest.raises(InvalidAddress):
        validate("aptos", "0xzz")


SUI_FULL = "0x0000000000000000000000000000000000000000000000000000000000000002::sui::SUI"  # GraphQL spells out the full package id


def _bc(owner, amount, coin=SUI_FULL):
    return {"owner": {"address": owner}, "coinType": {"repr": coin}, "amount": amount}


SUI_TX = {"digest": "DigestOne", "sender": {"address": A},
          "effects": {"status": "SUCCESS", "timestamp": "2026-01-01T00:00:00Z", "checkpoint": {"sequenceNumber": 1000},
                      "gasEffects": {"gasSummary": {"computationCost": "1000000", "storageCost": "0", "storageRebate": "0"}},
                      "balanceChanges": {"nodes": [_bc(A, "-2001000000"), _bc(B, "2000000000")]}}}
SUI_SPLIT = {"digest": "DigestTwo", "sender": {"address": A},
             "effects": {"status": "SUCCESS", "timestamp": "2025-12-31T23:58:20Z", "checkpoint": {"sequenceNumber": 999},
                         "gasEffects": {"gasSummary": {}},
                         "balanceChanges": {"nodes": [_bc(A, "-3000000000"), _bc(B, "1000000000"), _bc(C, "2000000000")]}}}


def test_sui_history_pairs_counterparty_only_when_unambiguous(transport):
    seen = []

    def handler(request):
        q = json.loads(request.content)["query"]
        seen.append(q)
        assert "affectedAddress" in q and A in q
        # GraphQL returns the page oldest first; the adapter shows newest first.
        return httpx.Response(200, json={"data": {"transactions": {
            "pageInfo": {"hasPreviousPage": True, "startCursor": "CUR1"}, "nodes": [SUI_SPLIT, SUI_TX]}}})
    transport(handler)
    page = run(get_adapter("sui").history(A))
    one, two = page["items"]
    assert one["tx_hash"] == "DigestOne" and one["to_address"] == B and one["amount"] == "2"  # 2.001 left, of which 0.001 is the network fee
    assert one["direction"] == "out" and one["fee"] == "0.001" and one["block"] == 1000
    assert two["tx_hash"] == "DigestTwo" and two["to_address"] is None  # two recipients: never guessed
    assert page["next_cursor"] and page["complete_history"] is False
    run(get_adapter("sui").history(A, cursor=page["next_cursor"]))
    assert 'before: "CUR1"' in seen[-1]


def test_sui_balance_status_and_transaction(transport):
    def handler(request):
        q = json.loads(request.content)["query"]
        if "balances" in q:
            data = {"address": {"balances": {"nodes": [{"coinType": {"repr": SUI_FULL}, "totalBalance": "1500000000"},
                                                       {"coinType": {"repr": "0xdba::usdc::USDC"}, "totalBalance": "2500000"}]}}}
        elif "coinMetadata" in q:
            data = {"coinMetadata": {"symbol": "USDC", "decimals": 6}}
        elif "transaction(digest" in q:
            data = {"transaction": SUI_TX}
        else:
            data = {"checkpoint": {"sequenceNumber": 12345}}
        return httpx.Response(200, json={"data": data})
    transport(handler)
    bal = run(get_adapter("sui").balance(A))
    assert bal["balance"] == "1.5" and bal["tokens"] == [{"asset": "USDC", "contract": "0xdba::usdc::USDC", "balance": "2.5"}]
    assert run(get_adapter("sui").status())["latest_block"] == 12345
    tx = run(get_adapter("sui").transaction("4JdTM2hVCyJ31hLnDxGfKtyztuT1tFPSZ6JxkPxVgAVh"))
    assert tx["status"] == "success" and tx["block"] == 1000 and tx["transfers"][0]["to_address"] == B


def test_sui_graphql_errors_are_source_errors(transport):
    transport(lambda request: httpx.Response(200, json={"errors": [{"message": "Unknown field"}]}))
    with pytest.raises(base.SourceUnavailable):
        run(get_adapter("sui").status())


def _apt_row(version, owner, amount, kind, gas=False):
    return {"transaction_version": version, "owner_address": owner, "amount": amount, "type": kind,
            "asset_type": "0x1::aptos_coin::AptosCoin", "is_gas_fee": gas, "is_transaction_success": True,
            "transaction_timestamp": "2026-01-01T00:00:00", "metadata": {"symbol": "APT", "decimals": 8}}


def test_aptos_history_from_indexer(transport):
    rows = [_apt_row(500, A, "250000000", "0x1::coin::WithdrawEvent"), _apt_row(500, A, "1000", "0x1::aptos_coin::GasFeeEvent", gas=True)]
    every = rows + [_apt_row(500, B, "250000000", "0x1::coin::DepositEvent")]

    def handler(request):
        body = json.loads(request.content)
        data = every if "_in" in body["query"] else rows
        return httpx.Response(200, json={"data": {"fungible_asset_activities": data}})
    transport(handler)
    page = run(get_adapter("aptos").history(A))
    assert len(page["items"]) == 1
    item = page["items"][0]
    assert item["from_address"] == A and item["to_address"] == B and item["amount"] == "2.5" and item["asset"] == "APT"
    assert item["direction"] == "out" and item["tx_hash"] == "500" and page["complete_history"] is True


def test_aptos_transaction_and_not_found(transport):
    def handler(request):
        url = str(request.url)
        if "/transactions/by_hash/0xabc" in url:
            return httpx.Response(200, json={"version": "500", "hash": "0xabc", "timestamp": "1767225600000000",
                                             "success": True, "gas_used": "10", "gas_unit_price": "100", "sender": A})
        if url.endswith("/graphql"):
            return httpx.Response(200, json={"data": {"fungible_asset_activities": [
                _apt_row(500, A, "100000000", "0x1::coin::WithdrawEvent"), _apt_row(500, B, "100000000", "0x1::coin::DepositEvent")]}})
        return httpx.Response(404, json={})
    transport(handler)
    tx = run(get_adapter("aptos").transaction("0xabc"))
    assert tx["block"] == 500 and tx["fee"] == "0.00001" and tx["status"] == "success"
    assert [(t["from_address"], t["to_address"], t["amount"]) for t in tx["transfers"]] == [(A, B, "1")]
    with pytest.raises(base.NotFound):
        run(get_adapter("aptos").transaction("0xdef"))


def test_aptos_history_falls_back_to_node_when_indexer_is_rate_limited(transport):
    def handler(request):
        url = str(request.url)
        if url.endswith("/graphql"):
            return httpx.Response(429, json={})
        if url.endswith(f"/accounts/{A}"):
            return httpx.Response(200, json={"sequence_number": "3"})
        if f"/accounts/{A}/transactions" in url:
            return httpx.Response(200, json=[{"version": "77", "timestamp": "1767225600000000", "success": True,
                                              "gas_used": "10", "gas_unit_price": "100",
                                              "payload": {"function": "0x1::aptos_account::transfer", "arguments": [B, "150000000"]}}])
        return httpx.Response(404, json={})
    transport(handler)
    page = run(get_adapter("aptos").history(A))
    assert page["complete_history"] is False and "SENT" in page["coverage_note"]
    assert [(t["from_address"], t["to_address"], t["amount"]) for t in page["items"]] == [(A, B, "1.5")]
