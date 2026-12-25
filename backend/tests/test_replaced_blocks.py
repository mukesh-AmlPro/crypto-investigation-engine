"""S2.12: rows of a replaced (reorganised) block in an explorer's history. TEST FIXTURE answers in the form that Routescan and nodes give."""
import asyncio

import pytest

from app.chains import replaced
from app.chains.base import ChainAdapter, NotConfigured, SourceUnavailable, ts_iso
from app.chains.evm import EVMChain
from app.chains.registry import get_adapter
from app.intel import history_export, profile, trace

ME, YOU, TOKEN = "0x" + "11" * 20, "0x" + "22" * 20, "0x" + "33" * 20
URL = "https://api.routescan.io/v2/network/mainnet/evm/1/etherscan/api"
h = lambda n: f"0x{n:064x}"


def row(n, block, value=5, out=True, **extra):
    return {"hash": h(n), "blockNumber": str(block), "timeStamp": str(1_700_000_000 + block * 12), "from": ME if out else YOU, "to": YOU if out else ME,
            "value": str(value), "gasUsed": "3", "gasPrice": "1", "contractAddress": TOKEN, "tokenSymbol": "GOLD", "tokenDecimal": "0", "isError": "0", "type": "call", **extra}


@pytest.fixture
def source(monkeypatch):
    """``lists`` per action, as one list of pages; ``real`` block per transaction as the node has it; ``asked`` what the node was asked."""
    state = {"lists": {}, "real": {}, "times": {}, "asked": [], "wait": 0}

    async def request(self, method, url, *, params=None, json=None, **kw):
        if json is None:
            pages = state["lists"].get(params["action"], [])
            return {"status": "1", "result": pages[params["page"] - 1] if len(pages) >= params["page"] else []}
        state["asked"].append((json["method"], json["params"][0]))
        await asyncio.sleep(state["wait"])
        if json["method"] == "eth_getBlockByNumber":
            return {"result": {"timestamp": hex(state["times"][json["params"][0]])}}
        block = state["real"].get(json["params"][0])
        if isinstance(block, Exception):
            raise block
        return {"result": block and {"transactionHash": json["params"][0], "blockNumber": hex(block)}}
    monkeypatch.setattr(ChainAdapter, "request", request)
    monkeypatch.setattr(EVMChain, "history_candidates", lambda self: [("etherscan", URL)])
    return state


read = lambda limit=50: asyncio.run(get_adapter("ethereum").history(ME, limit))
sums = lambda items: sorted((t["kind"], t["amount"], t["block"]) for t in items)


def test_only_the_rows_of_the_real_block_are_kept(source):
    source["lists"] = {"tokentx": [[row(1, 101, 9), row(1, 100), row(1, 100), row(2, 90, 7)]], "txlist": [[row(1, 101, 0), row(1, 100, 0)]]}
    source["real"] = {h(1): 100}
    page = read()
    assert sums(page["items"]) == [("token", "5", 100), ("token", "5", 100), ("token", "7", 90)]  # two equal transfers in one block are both real
    assert page["replaced_blocks"] == {"dropped": 2, "settled": [h(1)], "open": []} and "2 row(s) of a replaced block" in page["coverage_note"]
    assert page["fees_paid"] == [["100", 3]] and page["transactions_in_page"] == 1
    assert source["asked"] == [("eth_getTransactionReceipt", h(1))]  # never for a transaction that is listed in one block


def test_a_normal_history_asks_no_node_and_says_nothing(source):
    source["lists"] = {"tokentx": [[row(1, 100, 9), row(1, 100, 4, out=False)]], "txlist": [[row(1, 100)]], "txlistinternal": [[row(1, 100)]]}
    page = read()
    assert len(page["items"]) == 4 and not source["asked"] and "replaced" not in page["coverage_note"] and not page["replaced_blocks"]["dropped"]


@pytest.mark.parametrize("answer", [None, SourceUnavailable("TEST FIXTURE down"), NotConfigured("TEST FIXTURE refused"), 555])
def test_without_a_usable_answer_the_rows_stay_and_are_marked(source, answer):
    source["lists"], source["real"] = {"tokentx": [[row(1, 101, 9), row(1, 100), row(2, 90)]]}, {h(1): answer}
    page = read()
    assert [(t["amount"], bool(t.get(replaced.FIELD))) for t in page["items"]] == [("9", True), ("5", True), ("5", False)]
    assert "sums can be too high" in page["coverage_note"] and h(1) in page["coverage_note"]


def test_the_node_gets_little_time_and_few_questions(source, monkeypatch):
    monkeypatch.setattr(replaced, "SECONDS", 0.05)
    source["wait"], source["lists"] = 5, {"tokentx": [[r for n in range(1, 10) for r in (row(n, 101), row(n, 100))]]}
    page = read()
    assert len(page["items"]) == 18 and len(page["replaced_blocks"]["open"]) == 9 and len({a[1] for a in source["asked"]}) == replaced.MAX_ASKED


def test_a_row_without_a_twin_in_its_own_list_is_not_lost(source):
    source["lists"] = {"txlist": [[row(1, 101, 10 ** 18)]], "tokentx": [[row(1, 100)]]}  # the coin row is known only from the replaced block
    source["real"] = {h(1): 100}
    page = read()
    assert sums(page["items"]) == [("native", "1", 101), ("token", "5", 100)] and page["replaced_blocks"]["open"] == [h(1)]


def test_two_blocks_of_one_height_are_told_apart_by_the_time(source):
    old = row(1, 100, 9, timeStamp="1700000001")
    source["lists"], source["real"], source["times"] = {"tokentx": [[old, row(1, 100)]]}, {h(1): 100}, {hex(100): 1_700_001_200}
    assert [t["amount"] for t in read()["items"]] == ["5"]


def two_pages(source, real):
    """The replaced row ends page 1 and the real one starts page 2."""
    filler = [row(n, 5000 - n, 1) for n in range(100, 149)]
    source["lists"], source["real"] = {"tokentx": [[*filler, row(1, 101, 9)], [row(1, 100), row(2, 90)]]}, {h(1): real}


def test_two_pages_are_settled_for_trace_wallet_and_export(source):
    two_pages(source, 100)
    adapter = get_adapter("ethereum")
    items, cover = asyncio.run(profile.collect_history(adapter, ME, 3))
    assert sums(items)[-2:] == [("token", "5", 90), ("token", "5", 100)] and len(items) == 51
    assert cover["replaced_blocks"]["dropped"] == 1 and cover["coverage_note"].count("1 row(s) of a replaced block") == 1 and "settled which" not in cover["coverage_note"]
    export = asyncio.run(history_export.retrieve(history_export.HistoryRequest(network="ethereum", addresses=ME), adapter, [ME], 3))
    assert len(export[0]["rows"]) == 51 and "replaced block" in export[0]["limitations"][0]
    t = asyncio.run(trace.trace("ethereum", ME, max_hops=1))
    assert len(t["edges"]) == 51 and t["record_reconciliation"]["replaced_block_records"] == 1 and t["record_reconciliation"]["complete"]


def test_the_same_transfer_in_a_replaced_block_on_the_next_page_is_not_taken_for_a_repeat(source):
    two_pages(source, 100)
    source["lists"]["tokentx"][0][-1]["value"] = "5"  # equal amounts: only the block differs
    t = asyncio.run(trace.trace("ethereum", ME, max_hops=1))
    assert [e["block"] for e in t["edges"] if e["tx_hash"] == h(1)] == [100]


def test_an_open_case_is_said_once_and_marked_in_the_trace(source):
    two_pages(source, None)
    t = asyncio.run(trace.trace("ethereum", ME, max_hops=1))
    assert [e.get(replaced.FIELD) for e in t["edges"] if e["tx_hash"] == h(1)] == [True, True]
    assert t["nodes"][0]["coverage_note"].count("sums can be too high") == 1


def test_other_networks_and_rows_without_a_block_are_left_alone():
    class Other:
        family, history_note = "UTXO", ""
    rows = [{"tx_hash": "a", "block": 1, "timestamp": ts_iso(1)}, {"tx_hash": "a", "block": 2, "timestamp": ts_iso(2)}]
    items, found, note = asyncio.run(replaced.settle_pages(Other(), rows, [{}], "n"))
    assert len(items) == 2 and found["dropped"] == 0 and note == "n"
    kept, found = asyncio.run(replaced.settle(None, [{"b": None}, {"b": 5}, {"b": "x"}], lambda r: ("token", h(1), r["b"], 1_700_000_000)))
    assert len(kept) == 3 and not found["open"]
