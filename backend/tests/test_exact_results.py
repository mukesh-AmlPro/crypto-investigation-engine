"""Results that were wrong in the audit of 2 January 2027: long amounts, downloads, proxy payments, main-chain fees and the order of payments. TEST DATA only."""
import asyncio
import csv
import io

import openpyxl
import pytest

from app.chains.base import safe_cell, scaled, transfer
from app.chains.evm import l1_data_fee
from app.intel import balance_changes, evm_execution, history_export, reports, trace
from test_trace_golden import GoldenAdapter

A, PROXY, CODE, B = ("0x" + c * 40 for c in "1234")


# ------------------------------------------------------------------ S2.16.03: every digit of a long amount
@pytest.mark.parametrize("raw,decimals,text", [
    ("123456789012345678901234567890", 18, "123456789012.34567890123456789"),
    (2 ** 256 - 1, 18, "115792089237316195423570985008687907853269984665640564039457.584007913129639935"),
    (2 ** 256 - 1, 0, str(2 ** 256 - 1)),
    (10 ** 50, 18, "1" + "0" * 32),
    ("1000000", 6, "1"), ("0", 18, "0"), ("1", 36, "0." + "0" * 35 + "1"),
])
def test_long_amounts_keep_every_digit(raw, decimals, text):
    assert scaled(raw, decimals) == text


@pytest.mark.parametrize("raw", ["not a number at all, and quite long", "1e999999999999999999999999999999", "NaN" + "0" * 30])
def test_an_amount_that_is_no_number_is_unknown(raw):
    assert scaled(raw, 18) is None


# ------------------------------------------------------------------ S2.16: a token name must not run in a spreadsheet
@pytest.mark.parametrize("name", ['=HYPERLINK("http://evil.example","x")', "+1+1", "-1+1", "@SUM(A1)", "\t=1", "\uff1d1+1", "  =1+1"])
def test_a_hostile_token_name_is_only_text_in_both_downloads(name):
    row = {k: "" for k in history_export.FIELDS} | {"asset": name, "amount": "-5.25", "tx_hash": "0xab"}
    wallet = {"address": A, "rows": [row], "status": "ok", "transfers_retrieved": 1, "transfers_exported": 1, "pages_fetched": 1, "more_available": False, "limitations": []}
    saved = next(csv.DictReader(io.StringIO(history_export.build_csv([wallet]).decode())))
    assert saved["asset"] == "'" + name and saved["amount"] == "-5.25" and saved["tx_hash"] == "0xab"
    meta = {"network_name": "x", "extracted_at": "x", "extracted_by": "x", "date_range": {"from": None, "to": None}, "direction": "all", "assets": [], "data_sources": [], "usd_note": "", "history_note": ""}
    book = openpyxl.load_workbook(io.BytesIO(history_export.build_xlsx(meta, [wallet])))
    assert not [c for sheet in book for line in sheet.iter_rows() for c in line if c.data_type == "f"]
    saved = next(csv.DictReader(io.StringIO(reports.transfers_csv({"transfers": [{"asset": name, "amount": "3"}]}))))
    assert saved["asset"] == "'" + name and saved["amount"] == "3"


def test_ordinary_names_and_numbers_stay_as_they_are():
    for value in ("USDT", "-5", "-0.5", 12, None, "", "0xabc", "a=b"):
        assert safe_cell(value) == value


# ------------------------------------------------------------------ S4.1: a payment through a proxy is one payment
def _call(kind, source, to, value, *calls):
    return {"type": kind, "from": source, "to": to, "value": hex(value), "gas": "0x1", "gasUsed": "0x1", "input": "0x", "calls": list(calls)}


def test_a_delegatecall_moves_nothing_and_a_real_inner_payment_is_counted_once():
    one = 10 ** 18
    plain = evm_execution.normalize_call_trace(_call("CALL", A, PROXY, one, _call("DELEGATECALL", PROXY, CODE, one)), "ethereum", "0x" + "a" * 64, "TEST")
    assert plain["internal_transfers"] == [] and plain["reverted_internal_transfers"] == []
    paid = evm_execution.normalize_call_trace(_call("CALL", A, PROXY, one, _call("DELEGATECALL", PROXY, CODE, one, _call("CALL", PROXY, B, one), _call("CALLCODE", PROXY, CODE, one))), "ethereum", "0x" + "a" * 64, "TEST")
    assert [(t["from_address"], t["to_address"], t["amount"]) for t in paid["internal_transfers"]] == [(PROXY, B, "1")]


# ------------------------------------------------------------------ S4.3: the second fee of OP-stack networks
RECEIPT = {"status": "0x1", "gasUsed": hex(21000), "effectiveGasPrice": hex(10 ** 9), "logs": [], "from": A, "to": B}


@pytest.mark.parametrize("field,fee", [("0x64", 100), (100, 100), (None, None), ("?", None)])
def test_the_main_chain_fee_is_read_only_where_the_receipt_has_it(field, fee):
    assert l1_data_fee({"l1Fee": field} if field is not None else {}) == fee


def test_the_senders_loss_includes_the_main_chain_fee():
    tx = {"from": A, "to": B, "value": "0x0"}
    without, with_fee = (balance_changes.compute_changes(tx, r) for r in (RECEIPT, RECEIPT | {"l1Fee": hex(5 * 10 ** 12)}))
    assert without["fee"] == 21000 * 10 ** 9 and with_fee["fee"] == without["fee"] + 5 * 10 ** 12


# ------------------------------------------------------------------ S3.1: money cannot leave before it arrives
class Dated(GoldenAdapter):
    def __init__(self, rows):
        super().__init__({})
        self.rows = rows

    async def history(self, address, limit=50, cursor=None):
        items = [transfer("bitcoin", tx, from_address=a, to_address=b, amount="1", asset="BTC", source="TEST", address=address, timestamp=day and f"2026-01-{day:02d}T00:00:00+00:00", block=block)
                 for tx, a, b, day, block in self.rows if address in (a, b)]
        return self.history_result(address, items, next_cursor=None, complete=True)


def run(monkeypatch, rows, **options):
    monkeypatch.setattr(trace, "get_adapter", lambda _network: Dated(rows))
    return asyncio.run(trace.trace("bitcoin", options.pop("seed", "A"), **{"max_hops": 3, **options}))


def moves(result):
    return sorted(e["tx_hash"] for e in result["edges"])


def test_an_earlier_payment_is_left_out_and_counted(monkeypatch):
    r = run(monkeypatch, [("t1", "A", "B", 10, None), ("old", "B", "C", 5, None), ("t2", "B", "D", 11, None), ("same", "B", "E", 10, None)], target="C")
    assert moves(r) == ["same", "t1", "t2"] and r["target_found"] is False and r["path_to_target"] is None
    assert r["record_reconciliation"]["time_order_records"] == 1 and r["record_reconciliation"]["complete"] is True
    assert any("1 transfer(s) were left out because they left a wallet before" in text for text in r["limitations"])


def test_going_back_a_later_arrival_is_left_out(monkeypatch):
    r = run(monkeypatch, [("t1", "B", "A", 10, None), ("late", "C", "B", 15, None), ("t0", "D", "B", 9, None)], direction="backward")
    assert moves(r) == ["t0", "t1"] and r["record_reconciliation"]["time_order_records"] == 1
    assert any("after the last known payment" in text for text in r["limitations"])


def test_a_second_way_that_arrives_earlier_brings_the_payment_back(monkeypatch):
    rows = [("t1", "A", "B", 10, None), ("t2", "A", "D", 1, None), ("t3", "D", "B", 3, None), ("t4", "B", "C", 5, None), ("t5", "C", "F", 6, None), ("old", "B", "G", 2, None)]
    r = run(monkeypatch, rows, target="F", max_hops=4)
    assert moves(r) == ["t1", "t2", "t3", "t4", "t5"] and r["target_found"] and r["record_reconciliation"]["time_order_records"] == 1
    assert len({n["address"] for n in r["nodes"]}) == 5


def test_an_unknown_time_excludes_nothing_and_a_loop_ends(monkeypatch):
    r = run(monkeypatch, [("t1", "A", "B", None, None), ("t2", "B", "C", 1, None)])
    assert moves(r) == ["t1", "t2"]
    r = run(monkeypatch, [("t1", "A", "B", 1, None), ("t2", "B", "A", 2, None), ("t3", "A", "C", 3, None)])
    assert moves(r) == ["t1", "t2", "t3"]


def test_the_block_order_is_believed_when_block_times_run_backwards(monkeypatch):
    r = run(monkeypatch, [("t1", "A", "B", 10, 700), ("t2", "B", "C", 9, 701), ("old", "B", "D", 9, 699)])
    assert moves(r) == ["t1", "t2"]


def test_a_trace_in_both_directions_keeps_every_contact(monkeypatch):
    r = run(monkeypatch, [("t1", "A", "B", 10, None), ("old", "B", "C", 5, None)], direction="both")
    assert moves(r) == ["old", "t1"] and r["record_reconciliation"]["time_order_records"] == 0


def test_the_transaction_page_adds_the_main_chain_fee(monkeypatch):
    from app.chains.evm import EVMChain
    chain, h = EVMChain("optimism"), "0x" + "e" * 64
    answers = {"eth_getTransactionByHash": {"hash": h, "from": A, "to": B, "value": hex(10 ** 18), "blockNumber": "0x10"},
               "eth_getTransactionReceipt": RECEIPT | {"l1Fee": hex(4 * 10 ** 12)}, "eth_getBlockByNumber": {"timestamp": hex(1767225600)}}

    async def rpc(method, params, **_):
        return answers.get(method)
    monkeypatch.setattr(chain, "rpc", rpc)
    result = asyncio.run(chain._rpc_transaction(h))
    assert result["fee"] == "0.000025" and result["transfers"][0]["fee"] == "0.000025"
