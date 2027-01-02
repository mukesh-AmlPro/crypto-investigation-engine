"""The transfer record (final roadmap, stage 1, W01): raw amount, decimals, place in the transaction and block hash for every family of networks;
equal transfers of one transaction stay two, and a row that was read twice stays one. TEST FIXTURE data."""
import asyncio
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.chains.account import SOLANA_TX_CACHE, Solana, Tron
from app.chains.base import NORMALISER, RepeatedRows, SourceUnavailable, transfer
from app.chains.evm import EVMChain, _position, outcome
from app.chains.registry import get_adapter
from app.chains.utxo import Bitcoin, fee_check
from app.intel import balance_changes, balance_reconciliation, behaviour, profile

A, B, C, TOKEN = ("0x" + d * 40 for d in "abcd")
TX, BLOCK_HASH = "0x" + "1" * 64, "0x" + "9" * 64
SATOSHI = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
OTHER = "12c6DSiU4Rq3P4ZxziKxzrL5LmMBrzjrJX"


def pad(address):
    return "0x" + address[2:].rjust(64, "0")


def log(index, amount, sender=A, receiver=B):
    return {"address": TOKEN, "topics": ["0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef", pad(sender), pad(receiver)],
            "data": hex(amount), "logIndex": hex(index)}


def answering(adapter, answers, decimals=6):
    async def rpc(method, params, cache=True):
        found = answers[method]
        found = found(params) if callable(found) else found
        if isinstance(found, Exception):
            raise found
        return found

    async def meta(contract):
        return "USDT", decimals
    adapter.rpc, adapter._token_meta = rpc, meta
    return adapter


def evm_transaction(logs, decimals=6, value="0x0"):
    return answering(EVMChain("ethereum"), {
        "eth_getTransactionByHash": {"hash": TX, "from": A, "to": TOKEN, "value": value, "blockNumber": "0x10", "blockHash": BLOCK_HASH, "input": "0x"},
        "eth_getTransactionReceipt": {"status": "0x1", "gasUsed": "0x1", "effectiveGasPrice": "0x1", "blockHash": BLOCK_HASH, "logs": logs},
        "eth_getBlockByNumber": {"timestamp": "0x1"}}, decimals)


def test_an_evm_transfer_keeps_its_whole_number_place_and_block():
    exact = 1234567890123456789012345678901
    first, second = asyncio.run(evm_transaction([log(3, exact), log(7, exact)])._rpc_transaction(TX))["transfers"]
    assert (first["raw_amount"], first["decimals"], first["position"], first["block_hash"], first["adapter_version"]) == (str(exact), 6, "log:3", BLOCK_HASH, NORMALISER)
    assert second["position"] == "log:7" and first["amount"] == "1234567890123456789012345.678901"


def test_unknown_decimals_leave_the_amount_empty_on_every_path():
    row, = asyncio.run(evm_transaction([log(3, 5)], decimals=None)._rpc_transaction(TX))["transfers"]
    assert (row["amount"], row["raw_amount"], row["data_quality"]) == (None, "5", ["decimals_unknown"])


def test_a_bitcoin_output_keeps_satoshi_number_and_block():
    tx = {"txid": "ab" * 32, "fee": 1000, "status": {"confirmed": True, "block_height": 5, "block_time": 1, "block_hash": "cd" * 32},
          "vin": [{"prevout": {"scriptpubkey_address": SATOSHI, "value": 100000}}],
          "vout": [{"scriptpubkey_address": OTHER, "value": 49500}, {"scriptpubkey_address": OTHER, "value": 49500}]}
    rows = Bitcoin()._normalise(tx, None)
    assert [(r["raw_amount"], r["decimals"], r["position"], r["block_hash"]) for r in rows] == [("49500", 8, "out:0", "cd" * 32), ("49500", 8, "out:1", "cd" * 32)]
    received, = Bitcoin()._normalise(tx, OTHER)
    assert (received["raw_amount"], received["position"], received["amount"]) == ("99000", "out:0,1", "0.00099")
    assert "data_quality" not in received


def test_solana_and_tron_rows_name_their_instruction_and_event():
    pay = lambda amount: {"program": "system", "parsed": {"type": "transfer", "info": {"source": "S", "destination": "D", "lamports": amount}}}
    balance = lambda owner, amount: {"mint": "M", "owner": owner, "uiTokenAmount": {"amount": amount, "decimals": 3, "uiAmountString": "rounded"}}
    tx = {"slot": 9, "blockTime": 1, "meta": {"err": None, "fee": 5, "innerInstructions": [{"index": 1, "instructions": [pay(7)]}],
                                              "preTokenBalances": [balance("S", "1500")], "postTokenBalances": [balance("D", "1500")]},
          "transaction": {"message": {"accountKeys": [], "instructions": [pay(7), {"program": "other"}]}}}
    rows = Solana()._movements("sig", tx, None)
    assert [(r.get("position"), r["raw_amount"]) for r in rows] == [("ix:0", "7"), ("ix:1.0", "7"), (None, "1500")]
    assert rows[2]["amount"] == "1.5"
    tron = Tron()

    async def request(method, url, **kwargs):
        if url.endswith("gettransactionbyid"):
            return {"txID": "e" * 64, "raw_data": {"contract": []}}
        event = {"address": "a614f803b6fd780986a42c78ec9c7f77e6ded13c", "data": "0f4240",
                 "topics": ["ddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef", "0" * 24 + "1" * 40, "0" * 24 + "2" * 40]}
        return {"blockNumber": 4, "log": [event, event]}
    tron.request = request
    rows = asyncio.run(tron._node_transaction("e" * 64))["transfers"]
    assert [(r["position"], r["raw_amount"], r["amount"]) for r in rows] == [("log:0", "1000000", "1"), ("log:1", "1000000", "1")]


def row(position=None, **more):
    return transfer("ethereum", TX, from_address=A, to_address=B, raw=5, decimals=0, asset="USDT", contract=TOKEN, kind=more.pop("kind", "token"), position=position,
                    address=A, **more)


def test_equal_transfers_on_two_pages_stay_two_and_a_repeated_page_adds_nothing():
    read = RepeatedRows()
    assert len(read.page([row("log:3")])) == 1
    assert [r["position"] for r in read.page([row("log:3"), row("log:7")])] == ["log:7"]
    assert read.page([row("log:3"), row("log:7")]) == []
    assert read.page([row()]) == [], "a row without a place cannot be told from the ones that were read"
    other = RepeatedRows()
    assert len(other.page([row(), row()])) == 2, "one page lists both"
    assert len(other.page([row("log:3"), row("log:3")])) == 0
    assert len(other.page([{"tx_hash": None}, {"tx_hash": None}])) == 2


def test_a_payment_listed_again_as_an_internal_call_counts_once():
    native = dict(raw=5, decimals=18, asset="ETH", from_address=A, to_address=B, timestamp="2026-01-01T00:00:00+00:00", address=A)
    rows = [transfer("ethereum", TX, kind="native", **native), transfer("ethereum", TX, kind="internal", position="call:0", **native),
            transfer("ethereum", TX, kind="internal", position="call:4", **{**native, "to_address": C})]
    kept = RepeatedRows().page(rows)
    assert [(r["kind"], r["to_address"]) for r in kept] == [("native", B), ("internal", C)]
    window, = behaviour.velocity(kept)
    assert window["transfers"] == 2


def test_the_busiest_window_has_exact_sums():
    def at(day, hour, amount):
        return transfer("ethereum", f"h{day}-{hour}", from_address=A, to_address=B, amount=amount, asset="ETH", timestamp=f"2026-01-{day:02d}T{hour:02d}:00:00+00:00", address=A)
    window, = behaviour.velocity([at(1, 0, "0.1"), at(5, 0, "1"), at(5, 23, "2"), at(6, 1, "3.000000000000000000000000000001")])
    assert (window["amount"], window["transfers"], window["transaction_hashes"]) == ("5.000000000000000000000000000001", 2, ["h5-23", "h6-1"])
    assert window["share_of_read_percent"] == "82.0"


def test_position_forms():
    assert [_position("log", v) for v in ("0xc", 12, "12", None, "")] == ["log:12"] * 3 + [None, None]
    assert _position("trace", "0_1_1") == "trace:0_1_1" and _position("trace", "0") == "trace:0"


# ---------------------------------------------------------------- fee (T02-03)
@pytest.mark.parametrize("reported,ins,outs,state", [
    (1000, [100], [90], "different"), (10, [100], [90], "matches"), (None, [100], [90], "matches"), (0, [100], [110], "impossible"), (10, [None], [90], "not_checked"),
    ("x", [100], [90], "different"), (10, [], [90], "not_checked")])
def test_the_fee_is_checked_in_satoshi(reported, ins, outs, state):
    assert fee_check(reported, [("a", v) for v in ins], [("b", v) for v in outs])["state"] == state


def test_a_wrong_fee_marks_the_rows_and_a_new_coin_transaction_has_none():
    tx = {"txid": "ab" * 32, "fee": 5, "status": {"confirmed": True}, "vin": [{"prevout": {"scriptpubkey_address": SATOSHI, "value": 100}}], "vout": [{"scriptpubkey_address": OTHER, "value": 110}]}
    assert Bitcoin()._normalise(tx, OTHER)[0]["data_quality"] == ["fee_impossible"]
    assert fee_check(0, [], [("a", 1)], coinbase=True)["detail"] == "A new-coin transaction pays no fee."


# ---------------------------------------------------------------- balance (E01-02)
def test_the_balance_names_its_block_and_whole_number():
    asked = []

    def balance(params):
        asked.append(params[1])
        return hex(1500000000000000001)
    chain = answering(EVMChain("mantle"), {"eth_blockNumber": "0x64", "eth_getBalance": balance})
    chain.history_candidates = lambda: []
    found = asyncio.run(chain.balance(A))
    assert (found["balance"], found["raw_balance"], found["block"], found["block_note"], asked) == ("1.500000000000000001", "1500000000000000001", 100, None, ["0x64"])


def test_a_node_without_that_block_answers_with_its_latest_state_and_names_no_block():
    chain = answering(EVMChain("mantle"), {"eth_blockNumber": "0x64", "eth_getBalance": lambda p: "0x0" if p[1] == "latest" else SourceUnavailable("header not found")})
    chain.history_candidates = lambda: []
    found = asyncio.run(chain.balance(A))
    assert (found["balance"], found["raw_balance"], found["block"]) == ("0", "0", None) and "does not say" in found["block_note"]


def test_an_unread_balance_is_not_zero():
    chain = answering(EVMChain("mantle"), {"eth_blockNumber": SourceUnavailable("down"), "eth_getBalance": SourceUnavailable("down")})
    with pytest.raises(SourceUnavailable):
        asyncio.run(chain.balance(A))


# ---------------------------------------------------------------- totals against the balance (E01-07)
def native(direction, raw, tx="t1", **more):
    ends = (B, A) if direction == "in" else (A, B)
    return transfer("ethereum", tx, from_address=ends[0], to_address=ends[1], raw=raw, decimals=18, asset="ETH", status="success", address=A, **more)


def compared(rows, raw_balance, complete=True, fees="7", exact=True):
    return balance_reconciliation.compare(EVMChain("ethereum"), rows, {"balance": "x", "raw_balance": str(raw_balance)},
                                          {"complete_history": complete, "fees_paid": {"raw": fees, "transactions": 1, "exact": exact}})


def test_the_transfers_explain_the_balance_or_say_that_they_do_not():
    rows = [native("in", 100), native("out", 40, "t2"), native("in", 5, "t3", kind="internal")]
    good = compared(rows, 58)
    assert good["state"] == "MATCHES" and good["fees"] == "0.000000000000000007"
    bad = compared(rows, 60)
    assert bad["state"] == "DIFFERENT" and bad["difference"] == "0.000000000000000002" and "validator withdrawals" in bad["detail"]
    assert compared(rows, 58, complete=False)["state"] == "NOT_CHECKED" and compared(rows, 58, exact=False)["state"] == "NOT_CHECKED"
    assert balance_reconciliation.compare(EVMChain("ethereum"), rows, {"error": "down"}, {"complete_history": True, "fees_paid": {"raw": "7", "exact": True}})["state"] == "NOT_CHECKED"
    assert balance_reconciliation.compare(Solana(), [], {"balance": "1", "raw_balance": "1"}, {"complete_history": True})["state"] == "NOT_CHECKED"


def test_a_bitcoin_balance_is_explained_with_change_and_shared_payments():
    chain = Bitcoin()

    def tx(txid, fee, ins, outs):
        return {"txid": txid, "fee": fee, "status": {"confirmed": True, "block_height": 1, "block_time": 1},
                "vin": [{"prevout": {"scriptpubkey_address": a, "value": v}} for a, v in ins], "vout": [{"scriptpubkey_address": a, "value": v} for a, v in outs]}
    txs = [tx("a", 10, [(OTHER, 110)], [(SATOSHI, 100)]),                                  # +100
           tx("b", 5, [(SATOSHI, 100)], [(OTHER, 60), (SATOSHI, 35)]),                      # -65, 35 came back
           tx("c", 5, [(SATOSHI, 35), (OTHER, 50)], [(OTHER, 60), (SATOSHI, 20)])]           # paid together with another address: -15
    rows = [r for t in txs for r in chain._normalise(t, SATOSHI)]
    found = balance_reconciliation.compare(chain, rows, {"balance": "0.0000002", "raw_balance": "20"}, {"complete_history": True})
    assert found["state"] == "MATCHES", found


def test_totals_show_net_and_count_unknown_amounts_apart():
    rows = [native("in", 10 ** 18), native("out", 4 * 10 ** 17, "t2"), transfer("ethereum", "t3", from_address=B, to_address=A, raw=9, decimals=None, asset="ODD", contract=TOKEN, kind="token", address=A)]
    found = profile.summarise(rows, A)
    assert [(v["asset"], v["net"]) for v in found["volumes"]] == [("ETH", "0.6")]
    assert found["unknown_amounts"] == [{"asset": "ODD", "contract": TOKEN, "transfers": 1}]


# ---------------------------------------------------------------- wrapped coins (D02-10)
WETH, ROUTER = "0x" + "e" * 40, "0x" + "f" * 40


def wrap(event, who, amount, contract=WETH):
    return {"address": contract, "topics": [event, pad(who)], "data": "0x" + format(amount, "064x")}


def deltas(logs, value=0, to=ROUTER, wrapped=WETH):
    found = balance_changes.compute_changes({"from": A, "to": to, "value": hex(value)}, {"status": "0x1", "gasUsed": "0x0", "logs": logs}, wrapped)
    return {k: v for k, v in found["deltas"].items() if v}, found


def test_a_router_that_wraps_what_it_received_keeps_no_coin():
    found, _ = deltas([wrap(balance_changes.WETH_DEPOSIT, ROUTER, 50)], value=50)
    assert found == {(A, "native"): -50, (WETH, "native"): 50, (ROUTER, WETH): 50}


def test_wrapping_with_the_transaction_itself_is_booked_once():
    found, _ = deltas([wrap(balance_changes.WETH_DEPOSIT, A, 50)], value=50, to=WETH)
    assert found == {(A, "native"): -50, (WETH, "native"): 50, (A, WETH): 50}


def test_unwrapping_gives_coin_and_a_foreign_contract_cannot_pretend():
    found, whole = deltas([wrap(balance_changes.WETH_WITHDRAWAL, ROUTER, 50)])
    assert found == {(ROUTER, WETH): -50, (ROUTER, "native"): 50, (WETH, "native"): -50} and whole["unwrapped"] == {ROUTER: 50}
    found, _ = deltas([wrap(balance_changes.WETH_DEPOSIT, A, 50, TOKEN)])
    assert found == {(A, TOKEN): 50}
    assert balance_changes.wrap_contracts({"logs": [wrap(balance_changes.WETH_DEPOSIT, A, 1, TOKEN), {"address": 5}, None]}) == {TOKEN}


# ---------------------------------------------------------------- real transactions (S07-03)
RECORDED = json.loads((Path(__file__).parent / "golden" / "recorded_transactions.json").read_text(encoding="utf-8"))


def _question(method, url, params, body):
    return json.dumps([method, url, {k: v for k, v in (params or {}).items() if k not in ("apikey", "token")},
                       {k: v for k, v in body.items() if k != "id"} if isinstance(body, dict) else body], sort_keys=True)


def _numbers(value) -> set:
    """Every whole number in a recorded answer, also those written as hex words or as text."""
    found = set(map(int, re.findall(r"\d+", json.dumps(value))))
    return found | {int(word, 16) for word in re.findall(r'"(?:0x)?([0-9a-fA-F]{1,64})"', json.dumps(value))}


@pytest.mark.parametrize("name", sorted(RECORDED))
def test_a_recorded_real_transaction_is_read_exactly(name, monkeypatch):
    """One real answer per family of networks, recorded on 2027-01-02 from the free public sources that AMLPro uses. Nothing here is invented."""
    case = RECORDED[name]
    adapter = get_adapter(case["network"])
    SOLANA_TX_CACHE.items.clear()

    answers = {}
    for question, answer in case["answers"].items():  # which of several nodes is asked first can change, so the question alone counts
        method, url, params, body = json.loads(question)
        key = _question(method, "" if isinstance(body, dict) and "jsonrpc" in body else url, params, body)
        if answers.get(key) is None or answers[key].get("result", True) is None:
            answers[key] = answer

    async def request(method, url, **kwargs):
        body = kwargs.get("json")
        return answers[_question(method, "" if isinstance(body, dict) and "jsonrpc" in body else url, kwargs.get("params"), body)]
    monkeypatch.setattr(adapter, "request", request)
    found = asyncio.run(adapter.transaction(case["tx"]))
    assert [[t["from_address"], t["to_address"], t["asset"], t["contract"], t["amount"], t.get("raw_amount"), t.get("decimals"), t.get("position")]
            for t in found["transfers"]] == case["transfers"]
    assert (found["fee"], found["status"]) == (case["fee"], case["status"])
    known = _numbers(list(case["answers"].values())) | {int(Decimal(found["fee"] or 0).scaleb(adapter.decimals))}
    for t in found["transfers"]:
        raw = int(t["raw_amount"])
        assert raw in known or any(raw + other in known for other in known), "the whole number stands in the answer, or is the difference of two numbers in it (or of one and the fee)"
        if t["decimals"] is None:
            assert t["amount"] is None and t["data_quality"] == ["decimals_unknown"]
        else:
            assert Decimal(t["amount"]) == Decimal(raw).scaleb(-t["decimals"])


def test_two_well_known_transactions_have_their_published_values():
    """The first Bitcoin payment between people and the first Ethereum payment, whose values are public knowledge."""
    bitcoin, ethereum = RECORDED["bitcoin"]["transfers"], RECORDED["ethereum"]["transfers"]
    assert [t[4] for t in bitcoin] == ["10", "40"] and RECORDED["bitcoin"]["fee"] == "0"
    assert ethereum[0][5] == "31337" and RECORDED["ethereum"]["status"] == "success"


def test_an_input_without_an_address_is_not_called_new_coin():
    """Found with the first Bitcoin payment: coins paid to a public key have no address, and they are no mining reward."""
    def first(vin):
        return Bitcoin()._normalise({"txid": "ab" * 32, "status": {"confirmed": True}, "vin": vin, "vout": [{"scriptpubkey_address": OTHER, "value": 5}]}, OTHER)[0]["from_address"]
    assert first([{"prevout": {"value": 9}}]) is None and first([{}]) is None
    assert first([{"is_coinbase": True}]) == "coinbase"


def test_a_tron_list_that_ended_is_not_started_again():
    """Found with a real wallet on 2027-01-02: after the token list ended, the page after the next one read it from the start again."""
    tron, asked = Tron(), []

    async def request(method, url, params=None, **more):
        name = "t" if url.endswith("/trc20") else "n"
        asked.append((name, (params or {}).get("fingerprint")))
        page = sum(1 for n, _ in asked if n == name)
        return {"data": [], "meta": {"fingerprint": f"n{page}"} if name == "n" and page < 4 else {}}
    tron.request = request
    cursor, pages = None, 0
    while pages < 9:
        found = asyncio.run(tron.history("TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t", 50, cursor))
        cursor, pages = found["next_cursor"], pages + 1
        if not cursor:
            break
    assert pages == 4 and [n for n, _ in asked].count("t") == 1 and found["complete_history"] is True
    assert found["methods"]["token"]["state"] == found["methods"]["native"]["state"] == "complete"


# ---------------------------------------------------------------- the result of old Ethereum transactions
@pytest.mark.parametrize("tx,receipt,expected", [
    ({"gas": "0x5208"}, {"status": "0x1"}, "success"), ({"gas": "0x5208"}, {"status": "0x0"}, "failed"), ({"gas": "0x5208"}, {}, None),
    ({"gas": "0x9000"}, {"root": "0x1", "gasUsed": "0x5208"}, "success"), ({"gas": "0x9000"}, {"root": "0x1", "gasUsed": "0x9000", "logs": []}, None),
    ({"gas": "0x9000"}, {"root": "0x1", "gasUsed": "0x9000", "logs": [{}]}, "success")])
def test_an_old_receipt_without_a_result_is_not_called_failed(tx, receipt, expected):
    assert outcome(tx, receipt) == expected


def test_an_old_transaction_that_used_all_its_gas_in_a_contract_is_unknown():
    chain = evm_transaction([], value="0x5")
    answers = {"eth_getTransactionByHash": {"hash": TX, "from": A, "to": TOKEN, "value": "0x5", "gas": "0x9000", "blockNumber": "0x10", "input": "0x12345678"},
               "eth_getTransactionReceipt": {"root": "0x1", "gasUsed": "0x9000", "gasPrice": "0x1", "logs": []}, "eth_getBlockByNumber": {"timestamp": "0x1"}}
    found = asyncio.run(answering(chain, answers)._rpc_transaction(TX))
    assert found["status"] is None and "may have failed" in found["status_note"] and found["transfers"][0]["amount"] == "0.000000000000000005"
