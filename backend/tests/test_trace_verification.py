"""Independent trace check (S3.21), failed transactions and cut history pages. Invented data only."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.chains import utxo
from app.chains.base import ChainAdapter, SourceUnavailable, transfer
from app.chains.registry import get_adapter
from app.intel import trace as trace_module
from app.intel import trace_verification as tv
from app.intel.profile import summarise
from app.main import app

H = "ab" * 32


def edge(**kw):
    return {"from": "A", "to": "B", "tx_hash": H, "amount": "1.5", "asset": "BTC", "source": "Blockstream Esplora", "hop": 1, **kw}


def raw(outputs, sender="A"):
    return {"vin": [{"prevout": {"scriptpubkey_address": sender}}], "vout": [{"scriptpubkey_address": a, "value": v} for a, v in outputs]}


def test_bitcoin_payment_is_one_output_or_all_outputs_to_the_receiver():
    ins, one, two = [("A", None)], [("B", 1), ("C", 2)], [("B", 1), ("B", 2)]
    assert tv.compare_utxo(edge(amount="1"), ins, one)[0] == "CONFIRMED"
    assert tv.compare_utxo(edge(amount="3"), ins, two)[0] == "CONFIRMED"
    assert tv.compare_utxo(edge(amount="2"), ins, one)[0] == "DIFFERENT"
    assert "sender" in tv.compare_utxo(edge(amount="1"), [("Z", None)], one)[1]
    assert "receiver" in tv.compare_utxo(edge(amount="1"), ins, [("C", 1)])[1]
    assert tv.compare_utxo(edge(amount="1"), ins, [("C", 1)], complete=False)[0] == "NOT_CHECKABLE"


def test_account_transfer_needs_success_and_the_same_parties_asset_and_amount():
    e = edge(**{"from": "0xAA", "to": "0xBB"}, contract="0xCC", kind="token", amount="10")
    row = {"from_address": "0xaa", "to_address": "0xbb", "contract": "0xcc", "amount": "10.0", "asset": "USDT"}
    assert tv.compare_account(e, {"status": "success", "transfers": [row]})[0] == "CONFIRMED"
    assert tv.compare_account(e, {"status": "failed", "transfers": [row]})[0] == "DIFFERENT"
    assert tv.compare_account(e, {"status": None, "transfers": [row]})[0] == "UNAVAILABLE"
    assert tv.compare_account(e, {"status": "success", "transfers": [{**row, "contract": "0xdd"}]})[0] == "DIFFERENT"
    assert tv.compare_account(e, {"status": "success", "transfers": [{**row, "amount": "11"}]})[0] == "DIFFERENT"
    assert tv.compare_account(e, {"status": "success", "transfers": [{**row, "amount": "10000000", "asset": "TOKEN"}]})[0] == "NOT_CHECKABLE"
    assert tv.compare_account({**e, "kind": "internal"}, {"status": "success", "transfers": []})[0] == "NOT_CHECKABLE"


def test_verify_reads_each_transaction_once_and_keeps_failures_apart(monkeypatch):
    asked = []

    async def request(self, method, url, **kw):
        asked.append(url)
        if "bb" * 32 in url:
            raise SourceUnavailable("down")
        if "cc" * 32 in url:
            return None
        return raw([("B", 150_000_000), ("C", 5)])
    monkeypatch.setattr(ChainAdapter, "request", request)
    r = asyncio.run(tv.verify("bitcoin", [edge(), edge(to="C", amount="9"), edge(tx_hash="bb" * 32), edge(tx_hash="cc" * 32)]))
    assert [x["state"] for x in r["results"]] == ["CONFIRMED", "DIFFERENT", "UNAVAILABLE", "NOT_FOUND"]
    assert len(asked) == 3 and all(u.startswith("https://mempool.space/") for u in asked)
    assert r["status"] == "DIFFERENCES" and r["summary"]["compared"] == 2 and r["summary"]["confirmed_pct"] == 50.0


def test_no_answer_is_never_reported_as_confirmed(monkeypatch):
    async def request(self, method, url, **kw):
        raise SourceUnavailable("down")
    monkeypatch.setattr(ChainAdapter, "request", request)
    r = asyncio.run(tv.verify("bitcoin", [edge()]))
    assert r["status"] == "NOT_VERIFIED" and r["summary"]["confirmed_pct"] is None


def test_second_source_is_never_the_first_one(monkeypatch):
    monkeypatch.setenv("AMLPRO_SOURCE_BITCOIN_URL", "https://mempool.space/api")
    assert tv.reader_for("bitcoin", {"x"})[0] == "Blockstream Esplora"
    monkeypatch.delenv("AMLPRO_SOURCE_BITCOIN_URL")
    assert tv.reader_for("bitcoin", {"x"})[0] == "mempool.space"
    assert tv.reader_for("solana", {"x"})[0] is None
    assert "JSON-RPC" in tv.reader_for("ethereum", {"Blockscout"})[0]
    assert tv.reader_for("ethereum", {"Ethereum JSON-RPC"})[0] == "Blockscout"
    assert tv.reader_for("ethereum", {"Blockscout", "Ethereum JSON-RPC"})[0] is None


def test_paths_and_flagged_wallets_are_read_before_other_transfers():
    edges = [edge(tx_hash=f"{i:064d}", to=f"T{i}", hop=1) for i in range(40)] + [edge(tx_hash="ee" * 32, to="WANTED", hop=3)]
    chosen, total = tv.choose(edges, ["WANTED"])
    assert chosen[0][0] == "ee" * 32 and len(chosen) == tv.MAX_TRANSACTIONS and total == 41


def test_endpoint_checks_input_and_answers_without_a_second_source(monkeypatch):
    client = TestClient(app)
    ends = {"from": "TFixtureSender", "to": "TFixtureReceiver"}
    ok = {"network": "xrp-ledger", "edges": [edge(**ends, source="x")]}
    r = client.post("/api/v1/intel/trace/verify", json=ok)
    assert r.status_code == 200 and r.json()["status"] == "NO_SECOND_SOURCE"
    assert client.post("/api/v1/intel/trace/verify", json={"network": "ethereum", "edges": [edge(**ends, tx_hash="not-a-hash")]}).status_code == 422
    assert client.post("/api/v1/intel/trace/verify", json={"network": "nowhere", "edges": [edge(**ends)]}).status_code == 404
    assert client.post("/api/v1/intel/trace/verify", json={"network": "bitcoin", "edges": []}).status_code == 422


# --- transfers that never happened -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("status,expected", [("failed", "failed"), ("error", "failed"), ("success", "out"), ("pending", "out"), (None, "out")])
def test_a_failed_transaction_has_no_direction(status, expected):
    t = transfer("ethereum", H, from_address="0xA", to_address="0xB", amount="5", asset="ETH", status=status, address="0xa")
    assert t["direction"] == expected


def test_failed_transactions_do_not_count_as_money_moved(monkeypatch):
    rows = [transfer("bitcoin", f"{i:064d}", from_address="S", to_address=to, amount=a, asset="BTC", status=s, address="S",
                     timestamp="2026-01-01T00:00:00+00:00") for i, (to, a, s) in enumerate([("X", "5", "failed"), ("Y", "2", "success")])]
    summary = summarise(rows, "S")
    assert summary["volumes"][0]["outgoing"] == "2" and [c["address"] for c in summary["counterparties"]] == ["Y"]
    assert summary["transfers_in_sample"] == 2  # still listed

    class Chain(ChainAdapter):
        id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
        sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": ""}]

        def validate(self, a):
            return a

        async def history(self, address, limit=50, cursor=None):
            return self.history_result(address, rows if address == "S" else [], complete=True)
    monkeypatch.setattr(trace_module, "get_adapter", lambda n: Chain())
    t = asyncio.run(trace_module.trace("bitcoin", "S", max_hops=1))
    assert [e["to"] for e in t["edges"]] == ["Y"]
    assert t["record_reconciliation"]["failed_transaction_records"] == 1 and t["record_reconciliation"]["complete"] is True


def test_a_cut_bitcoin_page_says_so_and_is_not_complete(monkeypatch):
    address = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
    tx = {"txid": H, "status": {"confirmed": True}, **raw([(f"R{i}", 1) for i in range(utxo.MAX_ROWS_PER_PAGE + 7)], sender=address)}

    async def request(self, method, url, **kw):
        return [tx]
    monkeypatch.setattr(ChainAdapter, "request", request)
    page = asyncio.run(get_adapter("bitcoin").history(address, 50))
    assert len(page["items"]) == utxo.MAX_ROWS_PER_PAGE and page["complete_history"] is False
    assert page["history_coverage"] == "bounded" and "7 transfers" in page["coverage_note"]




# --- TRON: a second node that keeps only recent transactions, and a key that must stay with TronGrid ----------------------------------

def test_the_trongrid_key_is_never_sent_to_the_second_node(monkeypatch):
    from app.chains.account import Tron, TronSecondNode
    monkeypatch.setenv("TRON_API_KEY", "secret-for-trongrid")
    seen = []

    async def send(self, method, url, params, json, headers, host, *rest, **kw):
        seen.append((host, headers.get("TRON-PRO-API-KEY")))
        if host == "api.trongrid.io":
            raise SourceUnavailable("down")
        return {"txID": H, "ret": [{"contractRet": "SUCCESS"}], "raw_data": {"contract": []}} if url.endswith("byid") and "info" not in url else {"blockNumber": 1}
    monkeypatch.setattr(ChainAdapter, "_send", send)
    tx = asyncio.run(Tron().transaction(H))
    assert tx["source"] == "PublicNode TRON node" and "TronGrid did not answer" in tx["fallback_reason"]
    assert ("api.trongrid.io", "secret-for-trongrid") in seen
    assert {key for host, key in seen if host != "api.trongrid.io"} == {None}
    assert not TronSecondNode().api_key and tv.reader_for("tron", {"TronGrid"})[0] == "PublicNode TRON node"


def test_when_both_tron_nodes_fail_the_first_error_is_reported(monkeypatch):
    from app.chains.account import Tron

    async def request(self, method, url, **kw):
        raise SourceUnavailable("first" if "trongrid" in url else "second")
    monkeypatch.setattr(ChainAdapter, "request", request)
    with pytest.raises(SourceUnavailable, match="first"):
        asyncio.run(Tron().transaction(H))


def test_recent_only_sources_read_the_newest_transactions_first():
    edges = [edge(tx_hash=f"{i:064d}", timestamp=f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}T00:00:00+00:00") for i in range(60)] + [edge(tx_hash="aa" * 32)]
    chosen, _ = tv.choose(edges, newest_first=True)
    assert [c[0] for c in chosen[:2]] == [f"{59:064d}", f"{58:064d}"] and "aa" * 32 not in [c[0] for c in chosen]


def test_amounts_of_any_size_can_be_shown():
    from decimal import Decimal

    from app.intel.destinations import _fmt
    assert _fmt(Decimal("1" + "0" * 60)) == "1" + "0" * 60
    assert _fmt(Decimal("1.500000001")) == "1.5" and _fmt(Decimal("100")) == "100" and _fmt(Decimal("0")) == "0"


def test_tronscan_is_used_only_with_its_own_key_and_reads_its_format(monkeypatch):
    from app.chains.account import Tronscan
    seen = []
    record = {"hash": H, "contractRet": "SUCCESS", "contractType": 31, "block": 7, "timestamp": 1797999567000, "revert": False, "trc20TransferInfo": [
        {"from_address": "TA", "to_address": "TB", "contract_address": "TC", "symbol": "USDT", "decimals": 6, "amount_str": "480000"}]}

    async def send(self, method, url, params, json, headers, host, *rest, **kw):
        seen.append((host, headers.get("TRON-PRO-API-KEY")))
        return record
    monkeypatch.setattr(ChainAdapter, "_send", send)
    monkeypatch.setenv("TRON_API_KEY", "secret-for-trongrid")
    monkeypatch.delenv("AMLPRO_TRONSCAN_API_KEY", raising=False)
    assert tv.reader_for("tron", {"TronGrid"})[0] == "PublicNode TRON node"
    monkeypatch.setenv("AMLPRO_TRONSCAN_API_KEY", "secret-for-tronscan")
    name, read = tv.reader_for("tron", {"TronGrid"})
    e = edge(**{"from": "TA", "to": "TB"}, contract="TC", kind="token", amount="0.48")
    assert name == "Tronscan" and asyncio.run(read([e]))[0][0] == "CONFIRMED"
    assert seen == [("apilist.tronscanapi.com", "secret-for-tronscan")]
    record.update(contractRet="REVERT")
    monkeypatch.setattr("app.chains.base.CACHE.items", {})
    assert asyncio.run(Tronscan().transaction(H))["status"] == "failed"
    record.update(contractRet="SUCCESS", contractType=1, trc20TransferInfo=[], ownerAddress="TA", contractData={"to_address": "TB", "amount": 1500000})
    monkeypatch.setattr("app.chains.base.CACHE.items", {})
    assert [(t["to_address"], t["amount"], t["asset"]) for t in asyncio.run(Tronscan().transaction(H))["transfers"]] == [("TB", "1.5", "TRX")]


def test_an_empty_tronscan_answer_is_not_found(monkeypatch):
    from app.chains.account import Tronscan

    async def request(self, method, url, **kw):
        return {}
    monkeypatch.setenv("AMLPRO_TRONSCAN_API_KEY", "k")
    monkeypatch.setattr(ChainAdapter, "request", request)
    r = asyncio.run(tv.verify("tron", [edge(source="TronGrid")]))
    assert r["second_source"] == "Tronscan" and r["results"][0]["state"] == "NOT_FOUND" and Tronscan().api_key == "k"


def test_history_count_says_what_was_not_read():
    assert tv.compare_history(12, 12, True)[0] == "ALL_READ"
    assert tv.compare_history(11, 12, True)[0] == "MISSING"
    state, text = tv.compare_history(125, 1194, False)
    assert state == "PARTIAL" and "other 1069" in text
    assert tv.compare_history(13, 12, True)[0] == "NOT_COMPARABLE"


def test_history_counts_come_from_the_other_operator_and_an_unclear_answer_is_not_complete(monkeypatch):
    good, odd = "1BoatSLRHtKNngkdXEeobR76b53LETtpyT", "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
    asked = []

    async def request(self, method, url, **kw):
        asked.append(url)
        return {"chain_stats": {"tx_count": 3}, "mempool_stats": {"tx_count": 1}} if good in url else {"chain_stats": {}}
    monkeypatch.setattr(ChainAdapter, "request", request)
    rows = [{"address": good, "transactions_read": 4, "history_complete": True}, {"address": odd, "transactions_read": 4, "history_complete": True},
            {"address": "../../evil", "transactions_read": 1, "history_complete": True}]
    r = asyncio.run(tv.verify_histories("bitcoin", rows))
    assert [x["state"] for x in r["results"]] == ["ALL_READ", "UNAVAILABLE", "UNAVAILABLE"]
    assert r["second_source"] == "mempool.space" and len(asked) == 2 and all(u.startswith("https://mempool.space/api/address/1") for u in asked)
    assert asyncio.run(tv.verify_histories("solana", rows)) is None  # no source counts there: say nothing rather than "complete"


def test_trace_counts_whole_transactions_only_when_the_source_does(monkeypatch):
    page = [{"txid": H, "status": {"confirmed": True}, **raw([("B", 5)])}, {"txid": "cd" * 32, "status": {"confirmed": True}, **raw([("A", 5)])}]

    async def request(self, method, url, **kw):
        return page
    monkeypatch.setattr(ChainAdapter, "request", request)
    seed = "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"
    t = asyncio.run(trace_module.trace("bitcoin", seed, max_hops=1))
    assert t["nodes"][0]["transactions_read"] == 2  # a payment to itself is a transaction too, although it is no transfer


def test_a_node_counts_what_an_evm_wallet_sent_and_contracts_are_not_compared(monkeypatch):
    from app.chains.evm import EVMChain
    full, short, contract, delegated, silent = ("0x" + c * 40 for c in "12345")

    async def rpc(self, method, params, cache=True):
        if method == "eth_getCode":
            return {contract: "0x6080", delegated: "0xef0100" + "a" * 40, silent: None}.get(params[0].lower(), "0x")
        return hex({full: 7, short: 9, delegated: 3}[params[0].lower()])
    monkeypatch.setattr(EVMChain, "rpc", rpc)
    rows = [{"address": a, "transactions_read": n, "history_complete": done} for a, n, done in
            ((full, 7, True), (short, 7, True), (short, 7, False), (contract, 0, True), (delegated, 3, True), (silent, 1, True))]
    r = asyncio.run(tv.verify_histories("ethereum", rows))
    assert [x["state"] for x in r["results"]] == ["ALL_READ", "MISSING", "PARTIAL", "NOT_COMPARABLE", "ALL_READ", "UNAVAILABLE"]
    assert "sent transactions" in r["results"][0]["detail"] and "Received coins and tokens are not counted" in r["note"]


@pytest.mark.parametrize("path", ["blockscout", "etherscan"])
def test_only_transactions_the_wallet_sent_are_counted_even_without_value(monkeypatch, path):
    from app.chains.evm import EVMChain
    me, you = "0x" + "a" * 40, "0x" + "b" * 40

    async def request(self, method, url, params=None, **kw):
        if path == "blockscout":
            rows = [{"hash": "0x1", "from": {"hash": me.upper().replace("X", "x")}, "to": {"hash": you}, "value": "0"},
                    {"hash": "0x2", "from": {"hash": you}, "to": {"hash": me}, "value": "5"}]
            return {"items": rows if url.endswith("/transactions") else []}
        rows = [{"hash": "0x1", "from": me, "to": you, "value": "0"}, {"hash": "0x2", "from": you, "to": me, "value": "5"}]
        return {"status": "1", "message": "OK", "result": rows if params["action"] == "txlist" else []}
    monkeypatch.setattr(EVMChain, "request", request)
    adapter = EVMChain("ethereum")
    adapter.etherscan_key = "TEST"
    page = asyncio.run(adapter._blockscout_history(me, 50, None, "https://b.test/api/v2") if path == "blockscout" else adapter._etherscan_history(me, 50, None, "https://e.test/api"))
    assert page["transactions_in_page"] == 1 and page["count"] == 1
