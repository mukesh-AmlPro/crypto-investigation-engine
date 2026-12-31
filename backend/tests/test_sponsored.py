"""S2.14: who acted, who signed and who paid. Operations, signed transfers, relayed calls and ERC-7683 orders are proven with real public transactions
(golden/sponsored_transactions.json, read on 2026-12-25); changed copies of them and the rest are TEST FIXTURE data."""
import asyncio
import copy
import json
from pathlib import Path

import pytest

from app.chains.abi import function_selector
from app.chains.base import ChainError
from app.intel import bridge_exposure, order_fills as of, smart_account as sa, sponsored as sp
from test_monitoring import setup as monitoring_setup  # noqa: F401

REAL = json.loads((Path(__file__).parent / "golden" / "sponsored_transactions.json").read_text())
SYMBOLS = {"0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48": ("USDC", 6), "0x0b2c639c533813f4aa9d7837caf62653d097ff85": ("USDC", 6), "0xe7cd86e13ac4309349f30b3435a9d337750fc82d": ("USDT0", 6)}
A, B, C, PAYMASTER, TOKEN = ("0x" + x * 20 for x in ("aa", "bb", "cc", "dd", "ee"))
EP = "0x0000000071727de22e5e9d8baf0edac6f37da032"
pad = lambda a: "0x" + a[2:].rjust(64, "0")
num = lambda n: f"0x{n:064x}"


class Node:
    symbol, blockscout_key = "ETH", ""

    def __init__(self, case, **changes):
        self.case, self.chain_id, self.asked = copy.deepcopy(case), case["chain_id"], []
        self.codes, self.domain = changes.get("codes") or {}, changes.get("domain", case.get("domain"))

    async def rpc(self, method, params, cache=True):
        self.asked.append(method)
        if method == "eth_getTransactionByHash":
            return self.case["tx"]
        if method == "eth_getTransactionReceipt":
            return self.case["receipt"]
        if method == "eth_getCode":
            return self.codes.get(params[0], "0x6001")
        if method == "eth_call":
            if self.domain is None:
                raise ChainError("TEST FIXTURE down")
            return self.domain
        raise AssertionError(method)

    async def _token_meta(self, address):
        return SYMBOLS.get(address, ("TKN", 18))

    def source_name(self):
        return "TEST FIXTURE node"


def view(case, **changes):
    node = Node(case, **changes)
    return asyncio.run(sa.transaction_view(case["network"], case["tx"]["hash"], node))


# ---------------------------------------------------------------- user operations
@pytest.mark.parametrize("name,version", [("v0.6", "v0.6"), ("v0.7", "v0.7"), ("v0.8", "v0.8"), ("v0.9", "v0.9"), ("signed_paymaster", "v0.9")])
def test_a_real_operation_is_proven_by_its_hash(monitoring_setup, name, version):
    d = view(REAL[name])
    o = d["user_operations"][0]
    assert o["verified"] and o["entry_point_version"] == version and o["bundler"] == REAL[name]["tx"]["from"] != o["account"]
    assert o["calls"] and all(sa.ADDRESS_RE.fullmatch(c["to"]) for c in o["calls"]), o["calls_note"]
    assert o["gas_payer"] == ("paymaster" if o["paymaster"] else "account" if o["gas_cost_wei"] != "0" else "sender")
    f = d["sponsored"]["fee"]
    r = REAL[name]["receipt"]
    assert f["paid_by"] == REAL[name]["tx"]["from"] and float(f["amount"]) == pytest.approx((int(r["gasUsed"], 16) * int(r["effectiveGasPrice"], 16) + int(r.get("l1Fee") or "0x0", 16)) / 1e18)


def test_changed_call_data_proves_nothing(monitoring_setup):
    case = copy.deepcopy(REAL["v0.7"])
    data = case["tx"]["input"]
    called = view(case)["user_operations"][0]["calls"][0]["to"][2:]
    case["tx"]["input"] = data.replace(called, "ab" * 20)
    o = view(case)["user_operations"][0]
    assert called in data and o["calls"] is None and "could not be proven" in o["calls_note"]
    case["tx"]["input"] = "0x"
    assert view(case)["user_operations"][0]["calls"] is None


def test_an_unknown_entry_point_says_nothing_about_who_paid(monitoring_setup):
    case = copy.deepcopy(REAL["v0.8"])
    for log in case["receipt"]["logs"]:
        if log["topics"][0] == sa.USER_OP_TOPIC:
            log["address"] = C
    d = view(case)
    o = d["user_operations"][0]
    assert not o["verified"] and o["gas_payer"] is None and o["calls"] is None and "moves" not in o and d["sponsored"]["fee"]["paid_back"] is None


def bundle(ops, extra=()):
    """TEST FIXTURE: logs of one bundle. ops: (account, paymaster, cost, [(token, from, to, amount)]); extra stands before the first operation runs."""
    logs = [{"address": t, "topics": [sp.TRANSFER, pad(a), pad(b)], "data": num(n)} for t, a, b, n in extra] + [{"address": EP, "topics": [sp.BEFORE], "data": "0x"}]
    for i, (account, paymaster, cost, moves) in enumerate(ops):
        logs += [{"address": t, "topics": [sp.TRANSFER, pad(a), pad(b)], "data": num(n)} for t, a, b, n in moves]
        logs.append({"address": EP, "topics": [sa.USER_OP_TOPIC, num(i + 1), pad(account), pad(paymaster)], "data": "0x" + "".join(num(x)[2:] for x in (0, 1, cost, 21000))})
    return {"network": "ethereum", "chain_id": 1, "tx": {"hash": "0x" + "12" * 32, "from": B, "to": EP, "input": "0x", "value": "0x0", "type": "0x2", "blockNumber": "0x10"}, "receipt": {"status": "0x1", "gasUsed": "0x5208", "effectiveGasPrice": "0x3b9aca00", "logs": logs}}


ZERO = "0x" + "0" * 40


def test_moves_belong_to_the_operation_between_the_markers(monitoring_setup):
    case = bundle([(A, PAYMASTER, 5, [(TOKEN, A, C, 7 * 10 ** 18)]), (C, ZERO, 10 ** 13, [(TOKEN, A, C, 1), (TOKEN, C, B, 2 * 10 ** 18)])], extra=[(TOKEN, A, PAYMASTER, 3 * 10 ** 18)])
    first, second = view(case)["user_operations"]
    assert [(m["way"], m["other"], m["amount"], m["symbol"]) for m in first["moves"]] == [("sent", C, "7", "TKN")]
    assert first["gas_payer"] == "paymaster" and first["paid_to_paymaster"] == [{"token": TOKEN, "symbol": "TKN", "amount": "3", "raw": str(3 * 10 ** 18)}], "the paymaster took its token before the operations ran"
    assert [(m["way"], m["amount"]) for m in second["moves"]] == [("received", "0.000000000000000001"), ("sent", "2")] and second["gas_payer"] == "account" and "paid_to_paymaster" not in second


def test_two_operations_of_one_account_do_not_share_an_early_payment(monitoring_setup):
    d = view(bundle([(A, PAYMASTER, 5, []), (A, PAYMASTER, 5, [(TOKEN, A, PAYMASTER, 4)])], extra=[(TOKEN, A, PAYMASTER, 3)]))
    assert [[p["raw"] for p in o["paid_to_paymaster"]] for o in d["user_operations"]] == [[], ["4"]]


def test_an_operation_that_paid_nothing_was_paid_by_the_sender(monitoring_setup):
    d = view(bundle([(A, ZERO, 0, [])]))
    assert d["user_operations"][0]["gas_payer"] == "sender" and d["sponsored"]["fee"] == {"paid_by": B, "amount": "0.000021", "symbol": "ETH", "at_least": False, "paid_back": "0", "paid_back_to": None}


def test_without_the_marker_the_moves_are_unknown(monitoring_setup):
    case = bundle([(A, PAYMASTER, 5, [(TOKEN, A, C, 7)])])
    case["receipt"]["logs"] = [x for x in case["receipt"]["logs"] if x["topics"][0] != sp.BEFORE]
    assert "moves" not in view(case)["user_operations"][0]


def words(*parts):
    return b"".join(p if isinstance(p, bytes) else sp._pad(p) for p in parts)


def test_call_forms():
    to, data = C, bytes.fromhex("a9059cbb") + bytes(64)
    one = words(to, 5, 96, len(data), data, bytes(-len(data) % 32))
    code = lambda signature: bytes.fromhex(function_selector(signature)[2:])
    want = [{"to": C, "value": "0.000000000000000005", "selector": "0xa9059cbb", "function": "transfer(address,uint256)", "runs_foreign_code": False}]
    assert sp.calls_of(code("execute(address,uint256,bytes)") + one) == want
    batch = words(32, 1, 32) + one
    assert sp.calls_of(code("executeBatch((address,uint256,bytes)[])") + batch) == want
    assert sp.calls_of(code("execute(bytes32,bytes)") + words(b"\x01" + bytes(31), 64, len(batch), batch)) == want
    assert sp.calls_of(code("execute(bytes32,bytes)") + words(bytes(32), 64, 52 + len(data), bytes.fromhex(to[2:]) + bytes(31) + b"\x05" + data, bytes(20))) == want
    assert sp.calls_of(code("execute(bytes32,bytes)") + words(b"\xff" + bytes(31), 64, 20 + len(data), bytes.fromhex(to[2:]) + data, bytes(20)))[0]["runs_foreign_code"] is True
    assert sp.calls_of(code("executeUserOp(address,uint256,bytes,uint8)") + words(to, 0, 128, 1, 0))[0]["runs_foreign_code"] is True
    assert sp.calls_of(b"") == [] and sp.calls_of(b"\x01\x02\x03\x04" + batch) is None
    # A function without a known name: only the exact standard form of a list of calls counts.
    assert sp.calls_by_form(b"\x01\x02\x03\x04" + batch) == want
    for bad in (batch + bytes(32), batch[:-32], words(32, 1, 32) + b"\x01" + one[1:], words(32, 0), one):
        assert sp.calls_by_form(b"\x01\x02\x03\x04" + bad) is None


# ---------------------------------------------------------------- signed by one, sent by another
def test_a_real_signed_transfer_belongs_to_its_signer(monitoring_setup):
    case = REAL["eip3009"]
    x = view(case)["sponsored"]["signed"][0]
    assert x["kind"] == "signed transfer" and x["proven"] and x["sponsored"] and x["sent_by"] == case["tx"]["from"] != x["signer"] and (x["amount"], x["symbol"]) == ("1940.112605", "USDC")
    # The same transaction with one changed digit in the amount, another signing domain, or a node that does not answer: reported, not proven.
    changed = copy.deepcopy(case)
    raw = f"{1940112605:064x}"
    assert raw in changed["tx"]["input"]
    changed["tx"]["input"] = changed["tx"]["input"].replace(raw, f"{1940112606:064x}")
    for case_, extra in ((changed, {}), (case, {"domain": num(5)}), (case, {"domain": None})):
        y = view(case_, **extra)["sponsored"]["signed"][0]
        assert y["proven"] is False and y["signer"] == x["signer"] and y["amount"] == "1940.112605", "the amount then comes from the token's own transfer event"


def test_a_real_signature_in_one_piece_is_read_too(monitoring_setup):
    x = view(REAL["eip3009_bytes"])["sponsored"]["signed"][0]
    assert x["proven"] and x["signer"] != x["to"] and x["amount"] is not None and REAL["eip3009_bytes"]["tx"]["input"].startswith("0xcf092995")


def test_a_real_relayed_call_belongs_to_its_signer(monitoring_setup):
    case = REAL["forwarder"]
    x = view(case)["sponsored"]["signed"][0]
    assert x["kind"] == "relayed call" and x["proven"] and x["sponsored"] and x["success"] and x["call"]["function"] == "transfer(address,uint256)"
    foreign = case["domain"].replace(x["contract"][2:], "ab" * 20)
    assert foreign != case["domain"]
    for domain in (foreign, None, "0x"):
        y = view(case, domain=domain)["sponsored"]["signed"][0]
        assert y["proven"] is False and y["call"] is None and y["to"] is None


def test_a_failed_transaction_and_a_plain_one_name_no_signer(monitoring_setup):
    failed = copy.deepcopy(REAL["eip3009"])
    failed["receipt"]["status"] = "0x0"
    assert view(failed)["sponsored"]["signed"] == []
    plain = bundle([])
    plain["receipt"]["logs"] = []
    assert view(plain)["sponsored"] == {"signed": [], "signed_total": 0, "fee": None, "labels": {}, "symbol": "ETH", "notes": []}


def test_hostile_logs_do_not_break_the_answer(monitoring_setup):
    case = bundle([(A, PAYMASTER, 5, [])])
    case["receipt"]["logs"] += [{"address": C, "topics": [sp.FORWARDED, num(1)], "data": "0x"}, {"address": C, "topics": [sp.AUTHORIZED, pad(A), num(3)], "data": "0x"}, {"address": C, "topics": [], "data": "0x"}, None]
    signed = view(case, domain="0x" + "ff" * 256)["sponsored"]["signed"]
    assert [x["proven"] for x in signed] == [False, False] and signed[1]["amount"] is None


def test_the_fee_is_unknown_when_it_was_paid_in_a_token_or_not_reported(monitoring_setup):
    case = bundle([(A, ZERO, 5, [])])
    case["tx"]["feeCurrency"] = TOKEN
    assert view(case)["sponsored"]["fee"] is None
    case = bundle([(A, ZERO, 5, [])])
    del case["receipt"]["effectiveGasPrice"]
    assert view(case)["sponsored"]["fee"] is None


# ---------------------------------------------------------------- ERC-7683
@pytest.fixture
def orders(monitoring_setup, monkeypatch):
    state = {"found": True}

    async def header(adapter, block):
        return {"time": 1_798_000_000}

    async def find(where, moment):
        state["where"] = where
        return state["tx"] if state["found"] else None

    def read(name, change=None):
        case = copy.deepcopy(REAL[name])
        if change:
            change(case)
        state["tx"] = case["fill"]["tx"]
        far = Node({**case, "receipt": case["fill"]["receipt"]})
        monkeypatch.setattr(bridge_exposure, "get_adapter", lambda n: far)
        return asyncio.run(of.read(case["network"], case["tx"]["hash"], "default", Node(case)))["orders"]
    monkeypatch.setattr(of.governance, "_header", header)
    monkeypatch.setattr(bridge_exposure, "_find", find)
    return state, read


def test_a_real_standard_order_and_its_fill(orders):
    state, read = orders
    r, = read("open_uint64")
    assert r["protocol"] == "ERC-7683 order" and r["recognised"] is False and (r["sell_network"], r["buy_network"]) == ("optimism", "flare") and r["filler"] == REAL["open_uint64"]["fill"]["receipt"]["from"]
    assert (r["asked"]["sell"]["means"], r["asked"]["sell"]["amount"], r["left"]["amount"]) == ("at least", "15.764914", "15.7728")
    assert [(a["amount"], a["state"]) for a in r["arrived"]] == [("15.655449", "at most what was named")] and r["fill_tx"] == state["tx"]
    assert state["where"]["topics"] == [None, r["order"]] and state["where"]["address"] == "0x8ae90a91842a47f68bd0e7b96553e52404433731", "only the contract that the order itself names is searched"


def test_the_side_follows_the_network_not_the_name_of_the_list(orders):
    r, = orders[1]("open_uint256")  # this operator puts what the user gives into "maxSpent"
    assert (r["asked"]["sell"]["means"], r["asked"]["sell"]["amount"], r["asked"]["buy"][0]["means"], r["asked"]["buy"][0]["amount"]) == ("at most", "1.2103", "at least", "1.2084774106271209")
    assert r["left"]["amount"] == "1.2103" and r["arrived"][0]["state"] == "unknown" and "not visible in the receipt" in r["arrived"][0]["note"]


def test_a_missing_fill_is_not_called_unpaid(orders):
    state, read = orders
    state["found"] = False
    r, = read("open_uint64")
    assert r["filler"] is None and r["arrived"] == [] and "fill_tx" not in r and "not proof that there was none" in r["why"]


def test_an_order_with_a_false_id_or_another_network_is_not_used(orders):
    _, read = orders

    def other_id(case):
        next(x for x in case["receipt"]["logs"] if x["topics"][0] in of.OPEN)["topics"][1] = num(9)

    def cut(case):
        log = next(x for x in case["receipt"]["logs"] if x["topics"][0] in of.OPEN)
        log["data"] = log["data"][:700]

    def other_chain(case):
        log = next(x for x in case["receipt"]["logs"] if x["topics"][0] in of.OPEN)
        log["data"] = log["data"][:2 + 64 * 2] + num(1)[2:] + log["data"][2 + 64 * 3:]
    for change in (other_id, cut, other_chain):
        r, = read("open_uint64", change)
        assert r["user"] is None and r["asked"] is None and "nothing in it is used" in r["why"], change


def test_only_a_few_orders_of_one_transaction_are_followed(orders):
    def many(case):
        log = next(x for x in case["receipt"]["logs"] if x["topics"][0] in of.OPEN)
        case["receipt"]["logs"] += [copy.deepcopy(log) for _ in range(5)]
    rows = orders[1]("open_uint64", many)
    assert len(rows) == of.MAX_OPENED and all(r["left"] is None for r in rows), "with several orders the transfers are not divided among them"


# ---------------------------------------------------------------- S4.13.03: beneficiary of a handleOps call made through another contract
@pytest.mark.parametrize("name", ["v0.6", "v0.7", "v0.8"])
def test_a_wrapped_handle_ops_call_still_shows_its_beneficiary(monitoring_setup, name):
    direct = view(REAL[name])["user_operations"][0]
    assert direct["beneficiary"] and not direct.get("beneficiary_basis")
    case = copy.deepcopy(REAL[name])
    inner = case["tx"]["input"][2:]
    # TEST FIXTURE wrapper: some router's execute(address,bytes) holding the real handleOps call data.
    padded = inner + "0" * (-len(inner) % 64)
    case["tx"]["input"] = function_selector("execute(address,bytes)") + pad(case["tx"]["to"])[2:] + num(64)[2:] + num(len(inner) // 2)[2:] + padded
    case["tx"]["to"] = C
    o = view(case)["user_operations"][0]
    assert o["verified"] and o["beneficiary"] == direct["beneficiary"] and "matched by the operation's hash" in o["beneficiary_basis"]


def test_a_wrapped_call_with_changed_data_names_no_beneficiary(monitoring_setup):
    case = copy.deepcopy(REAL["v0.7"])
    account = view(REAL["v0.7"])["user_operations"][0]["account"][2:]
    inner = case["tx"]["input"][2:]
    assert account in inner
    inner = inner.replace(account, C[2:], 1)  # the sender word of the operation: it no longer hashes to the event
    case["tx"]["input"], case["tx"]["to"] = function_selector("execute(bytes)") + num(32)[2:] + num(len(inner) // 2)[2:] + inner, C
    o = view(case)["user_operations"][0]
    assert o["beneficiary"] is None and not o.get("beneficiary_basis")
