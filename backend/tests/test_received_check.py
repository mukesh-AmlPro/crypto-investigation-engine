"""Received transfers of a trace compared with a node (S3.21). Invented data only; the fake node answers eth_getLogs like a real one."""
import asyncio

import pytest

from app.chains.base import ChainAdapter, SourceUnavailable
from app.chains.evm import TRANSFER_TOPIC, _read_from
from app.intel import received_check as rc
from app.intel import trace as trace_module
from app.intel.approvals import _topic_addr

W, P, TOKEN, FAKE = "0x" + "11" * 20, "0x" + "22" * 20, "0x" + "33" * 20, "0x" + "44" * 20
HEAD, NOW = 100_032, 1_800_000_000  # one block a second; the newest usable block is 100,000 at NOW
READ_AT = "2027-01-15T08:03:00+00:00"  # NOW + the margin
URL = "https://api.routescan.io/v2/x"


def h(n):
    return "0x" + f"{n:064x}"


def log(n, block, contract=TOKEN, value=5_000_000, to=W, topics=None):
    return {"transactionHash": h(n), "logIndex": hex(n), "address": contract, "blockNumber": hex(block), "data": f"0x{value:064x}",
            "topics": topics or [TRANSFER_TOPIC, _topic_addr(P), _topic_addr(to)]}


def read(rows, after=95_000, **kw):
    return {"address": W, "source": "Routescan", "source_url": URL, "read_at": READ_AT, "tokens_after": after,
            "tokens": [[b, h(n), TOKEN, P, False] for n, b in rows], "native_after": None, "native": [], **kw}


@pytest.fixture
def node(monkeypatch):
    state = {"logs": [], "receipts": {}, "refuse": None, "balance": {}, "span": 10_000, "asked": []}

    async def request(self, method, url, json=None, **kw):
        name, params = json["method"], json["params"]
        state["asked"].append((url, name))
        if state["refuse"] and state["refuse"](url, name, params):
            return {"error": {"code": -32701, "message": "Please specify an address in your request"}}
        if name == "eth_blockNumber":
            return {"result": hex(HEAD)}
        if name == "eth_getBlockByNumber":
            return {"result": {"timestamp": hex(NOW - 100_000 + int(params[0], 16))}}
        if name == "eth_getLogs":
            low, high = int(params[0]["fromBlock"], 16), int(params[0]["toBlock"], 16)
            if high - low + 1 > state["span"]:
                return {"error": {"message": f"block range exceeds the maximum of {state['span']} blocks"}}
            return {"result": [x for x in state["logs"] if low <= int(x["blockNumber"], 16) <= high and x["topics"][2] in params[0]["topics"][2]]}
        if name == "eth_getTransactionReceipt":
            return {"result": state["receipts"].get(params[0])}
        if name == "eth_getBalance":
            return {"result": hex(state["balance"][int(params[1], 16)])} if int(params[1], 16) in state["balance"] else {"error": {"message": "missing trie node"}}
        if name == "eth_call":
            symbol = "UЅDT" if params[0]["to"] == FAKE else "ABC"  # the fake one has a Cyrillic letter
            text = symbol.encode()
            return {"result": h(6) if params[0]["data"] == "0x313ce567" else "0x" + f"{32:064x}{len(text):064x}" + text.hex().ljust(64, "0")}
        raise AssertionError(name)
    monkeypatch.setattr(ChainAdapter, "request", request)
    return state


def run(reads, network="ethereum", **kw):
    return asyncio.run(rc.check(network, reads, **kw))


def test_the_same_transfers_and_a_missing_one(node):
    node["logs"] = [log(1, 99_000), log(2, 99_500)]
    r = run([read([(1, 99_000), (2, 99_500)])])["results"][0]
    assert (r["state"], r["same"], r["blocks_searched"], r["blocks_in_range"]) == ("SAME", 2, 5_000, 5_000)
    r = run([read([(1, 99_000)])])["results"][0]
    assert r["state"] == "MISSING" and r["missing_count"] == 1
    assert (r["missing"][0]["tx_hash"], r["missing"][0]["asset"], r["missing"][0]["amount"]) == (h(2), "ABC", "5")


def test_two_equal_payments_in_one_transaction_need_two_rows(node):
    node["logs"] = [log(1, 99_000), {**log(1, 99_000), "logIndex": "0x9"}]
    assert run([read([(1, 99_000), (1, 99_000)])])["results"][0]["state"] == "SAME"
    assert run([read([(1, 99_000)])])["results"][0]["missing_count"] == 1


def test_noise_and_nfts_are_not_missing_and_newer_or_older_transfers_are_not_compared(node):
    nft = log(4, 99_000, topics=[TRANSFER_TOPIC, _topic_addr(P), _topic_addr(W), h(7)])
    node["logs"] = [log(1, 99_000, value=0), log(2, 99_000, contract=FAKE), log(3, 99_000, value=0, contract=FAKE), nft, log(5, 95_000), log(6, 100_010)]
    r = run([read([])])["results"][0]
    assert (r["state"], r["left_out"], r["missing"]) == ("SAME", 3, [])


def test_an_extra_row_needs_the_nodes_own_receipt(node):
    other = {"address": TOKEN, "topics": [TRANSFER_TOPIC], "data": "0x" + _topic_addr(P)[2:] + _topic_addr(W)[2:] + h(5)[2:]}
    node["receipts"] = {h(1): {"logs": []}, h(2): {"logs": [other]}, h(4): {"logs": [log(4, 99_000)]}}
    r = run([read([(1, 99_000)])])["results"][0]
    assert r["state"] == "EXTRA" and r["extra"][0]["tx_hash"] == h(1)
    assert run([read([(2, 99_000)])])["results"][0]["state"] == "SAME"          # an event that cannot be searched by receiver
    r = run([read([(3, 99_000)])])["results"][0]
    assert (r["state"], r["unclear"]) == ("PARTIAL", 1)                          # no receipt: not proof of an error
    assert run([read([(4, 99_000)])])["results"][0]["state"] == "NOT_CHECKABLE"  # the search itself left it out


def test_a_long_or_unanswered_range_is_never_the_same(node, monkeypatch):
    monkeypatch.setattr(rc, "MAX_LOG_REQUESTS", 2)
    node["logs"] = [log(1, 45_000)]
    r = run([read([(1, 45_000)], after=0)])["results"][0]
    assert (r["state"], r["same"], r["blocks_searched"]) == ("PARTIAL", 1, 20_000)  # the stretch with a known row was read first
    node["refuse"] = lambda url, name, params: name == "eth_getLogs" and int(params[0]["fromBlock"], 16) == 95_001
    r = run([read([])])["results"][0]
    assert r["state"] == "NOT_CHECKABLE" and r["same"] == 0


def test_the_node_is_another_operator_and_refusals_are_said(node):
    node["refuse"] = lambda url, name, params: name == "eth_getLogs" and "publicnode" in url
    assert "mevblocker" in run([read([])])["second_source"] or "llamarpc" in run([read([])])["second_source"]
    node["asked"].clear()
    run([read([], source_url="https://x.publicnode.com/api")])
    assert not any("publicnode" in url for url, _ in node["asked"])
    node["refuse"] = lambda url, name, params: name == "eth_getLogs"
    r = run([read([])])
    assert r["results"] == [] and "refuse" in r["message"]
    assert run([read([], source="Ethereum JSON-RPC (logs)")])["results"] == []  # the history came from a node
    assert run([], "bitcoin") is None


def test_a_node_with_a_small_limit_is_asked_within_it(node):
    node["span"] = 100
    assert run([read([], after=99_800)])["results"][0]["state"] == "SAME"


def test_limits_on_requests_hold_and_a_hanging_node_is_no_answer(node, monkeypatch):
    monkeypatch.setattr(rc, "MAX_REQUESTS", 6)
    r = run([read([], after=0)])
    assert r["requests"] <= 6 and r["results"][0]["state"] in ("PARTIAL", "NOT_CHECKABLE")

    async def hang(self, *a, **kw):
        raise SourceUnavailable("X is unreachable (ReadTimeout)")
    monkeypatch.setattr(ChainAdapter, "request", hang)
    assert run([read([])])["results"] == []


def test_native_coin_is_compared_by_balance_or_not_at_all(node):
    node["balance"] = {96_000: 10**18, 100_000: 3 * 10**18}
    row = read([], native_after=96_000, native=[[95_500, "9"], [97_000, str(2 * 10**18)], [100_020, "9"]])
    assert run([row])["results"][0]["native"]["state"] == "SAME"
    r = run([{**row, "native": []}])["results"][0]["native"]
    assert (r["state"], r["difference"]) == ("DIFFERENT", "2")
    node["balance"] = {}
    assert run([row])["results"][0]["native"]["state"] == "NOT_CHECKED"
    assert run([{**row, "native_after": None}])["results"][0]["native"]["state"] == "NOT_CHECKED"
    assert run([row], "optimism")["results"][0]["native"]["state"] == "NOT_CHECKED"


def test_the_digest_covers_only_what_the_history_says_it_read():
    page = {"native": 0, "token": 50, "internal": 40}
    rows = [{"kind": "token", "from_address": P, "to_address": W, "tx_hash": h(1), "contract": TOKEN, "block": 60, "amount": "0", "flags": ["zero_value"]},
            {"kind": "token", "from_address": W, "to_address": P, "tx_hash": h(2), "contract": TOKEN, "block": 61, "amount": "1"},
            {"kind": "native", "from_address": W, "to_address": P, "tx_hash": h(3), "block": 62, "amount": "1.5", "direction": "out"},
            {"kind": "native", "from_address": W, "to_address": P, "tx_hash": h(4), "block": 63, "amount": "1", "direction": "failed"}]
    got = {"items": rows, "read_from": [page], "fees_paid": [["62", 7], [63, "8"]], "source": "Routescan", "source_url": URL, "pages": [{"retrieved_at": READ_AT}]}
    d = rc.digest(W, got)
    assert d["tokens"] == [[60, h(1), TOKEN, P, True]] and d["tokens_after"] == 50 and d["native_after"] == 40
    assert d["native"] == [[62, str(-15 * 10**17 - 7)], [63, "-8"]]
    assert rc.digest(W, {**got, "read_from": [{**page, "internal": None}, page]})["native_after"] is None  # one page without internal transfers
    assert rc.digest(W, {**got, "fees_paid": [[62, None]]})["native_after"] is None
    assert rc.digest(W, {**got, "read_from": [None]}) is None and rc.digest(W, {**got, "read_from": []}) is None
    assert (_read_from([{"b": "9"}, {"b": 7}], True, "b"), _read_from([{"b": 7}], False, "b"), _read_from([{}], True, "b")) == (7, 0, None)


def test_the_trace_hands_over_what_it_read(monkeypatch):
    item = {"kind": "token", "from_address": P, "to_address": W, "tx_hash": h(1), "contract": TOKEN, "block": 60, "amount": "1", "asset": "ABC", "direction": "in"}

    class Adapter:
        family, history_note, id = "EVM", "", "ethereum"
        validate = staticmethod(lambda a: a)
        source_name = staticmethod(lambda: "node")

        async def history(self, address, limit, cursor):
            return {"items": [item], "next_cursor": None, "complete_history": True, "source": "Routescan", "source_url": URL, "retrieved_at": READ_AT,
                    "read_from": {"native": 0, "token": 0, "internal": 0}, "fees_paid": []}
    monkeypatch.setattr(trace_module, "get_adapter", lambda n: Adapter())
    t = asyncio.run(trace_module.trace("ethereum", W, direction="forward", max_hops=1))
    assert t["edges"] == [] and t["received_reads"][0]["tokens"] == [[60, h(1), TOKEN, P, False]]  # a forward trace leaves it out, the check has it


def test_blockscout_says_how_far_each_list_was_read_and_what_fees_were_paid(monkeypatch):
    from app.chains.registry import get_adapter
    pages = {"transactions": {"items": [{"hash": h(1), "from": {"hash": W}, "to": {"hash": P}, "value": "0", "status": "ok", "block_number": 90, "fee": {"value": "21"}},
                                        {"hash": h(2), "from": {"hash": P}, "to": {"hash": W}, "value": "5", "status": "ok", "block_number": 80, "fee": {"value": "9"}}],
                              "next_page_params": {"block_number": 80}},
             "token-transfers": {"items": [], "next_page_params": None}, "internal-transactions": {"items": [], "next_page_params": None}}

    async def request(self, method, url, **kw):
        page = pages[url.rsplit("/", 1)[1]]
        if isinstance(page, Exception):
            raise page
        return page
    monkeypatch.setattr(ChainAdapter, "request", request)
    adapter = get_adapter("ethereum")
    r = asyncio.run(adapter._blockscout_history(W, 50, None, "https://eth.blockscout.com/api/v2"))
    assert r["read_from"] == {"native": 80, "token": 0, "internal": 0} and r["fees_paid"] == [[90, "21"]]
    pages["internal-transactions"] = SourceUnavailable("down")
    r = asyncio.run(adapter._blockscout_history(W, 50, None, "https://eth.blockscout.com/api/v2"))
    assert r["read_from"]["internal"] is None


def test_adverts_are_named_and_real_tokens_are_not():
    """Names seen on production 2026-12-25 in tokens that Blockscout leaves out of a wallet's history."""
    from app.intel.poisoning import annotate, is_noise

    def flagged(asset, direction="in"):
        item = {"kind": "token", "direction": direction, "asset": asset, "amount": "5", "from_address": "0x1", "to_address": "0x2", "contract": "0x3"}
        annotate("0x2", [item])
        return is_noise(item)
    for name in ("Duhash.games", "Visit website yieldusd .us to claim rewards", "Visit website nanoeth .network to claim rewards",
                 "Visit https://get-usdc.com to claim rewards", "$ get-usdc.com"):
        assert flagged(name) and not flagged(name, "out")
    for name in ("USDC", "USDC.e", "WETH.e", "crvUSD", "ETHFI", "yDAI+yUSDC", "3Crv", "UNI-V2", "stkAAVE", "BTC.b", "axlUSDC", "Cake-LP", "USD0++", "IO", "NETWORK"):
        assert not flagged(name), name
