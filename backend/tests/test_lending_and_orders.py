"""S5.10: rates and largest accounts of a lending market, and orders that others filled. Orders are proven with real calldata (golden/order_fills.json); the rest is TEST FIXTURE data."""
import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.chains.abi import function_selector
from app.chains.base import NotFound, SourceUnavailable
from app.intel import bridge_ids as ids, lending_market as lm, order_fills as of
from app.main import app
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from test_protocol_checks import ALICE, BOB, DOWN, HEAD, USDC, X, Y, Chain, _with

REAL = json.loads((Path(__file__).parent / "golden" / "order_fills.json").read_text())
num = lambda n: f"0x{n:064x}"
pad = lambda a: "0x" + a[2:].rjust(64, "0")
BLOCK = "0x" + "0" * 64


# ---------------------------------------------------------------- lending market
class Market(Chain):
    """``held``: (contract, account) -> balance."""
    held, borrowed = {}, {}

    async def rpc(self, method, params, cache=True):
        if method == "eth_call" and params[0]["data"][:10] in (function_selector("balanceOf(address)"), function_selector("borrowBalanceOf(address)")):
            table = self.held if params[0]["data"][:10] == function_selector("balanceOf(address)") else self.borrowed
            value = table.get((params[0]["to"], "0x" + params[0]["data"][-40:]), 0)
            if value is DOWN:
                raise SourceUnavailable("TEST FIXTURE down")
            return num(value)
        return await super().rpc(method, params, cache)


AAVE, COMET, SUPPLY, DEBT = "0x" + "11" * 20, "0x" + "22" * 20, "0x" + "33" * 20, "0x" + "44" * 20


def moved(contract, a, b, amount, n, signature=lm.TRANSFER):
    return {"address": contract, "topics": [signature, pad(a), pad(b)], "data": num(amount), "blockNumber": hex(HEAD - 50), "logIndex": hex(n), "transactionHash": num(n)}


@pytest.fixture
def market(monkeypatch):
    flags = 1 << 56 | 1 << 58
    reserve = lambda s: "0x" + "".join(f"{v:064x}" for v in (flags, 0, 35 * 10 ** 24, 0, 45 * 10 ** 24, 0, 0, 0, int(s, 16), 0, int(DEBT, 16), 0, 0, 0, 0))
    chain = _with(Market(meta={USDC: ("USDC", 6)}, logs=[moved(SUPPLY, ALICE, "0x" + "0" * 40, 9, 1), moved(SUPPLY, BOB, X, 5, 2), moved(DEBT, "0x" + "0" * 40, Y, 5, 3), moved(COMET, ALICE, BOB, 5, 4), moved(COMET, X, X, 5, 5, lm.WITHDRAW)]), {
        (AAVE, "getReserveData(address)"): reserve(SUPPLY), (SUPPLY, "totalSupply()"): num(1000 * 10 ** 6), (DEBT, "totalSupply()"): num(800 * 10 ** 6), (COMET, "baseToken()"): pad(USDC), (COMET, "getUtilization()"): num(5 * 10 ** 17),
        (COMET, "totalSupply()"): num(100 * 10 ** 6), (COMET, "totalBorrow()"): num(50 * 10 ** 6), (COMET, "getSupplyRate(uint256)"): num(10 ** 9), (COMET, "getBorrowRate(uint256)"): num(2 * 10 ** 9), (COMET, "isWithdrawPaused()"): num(0)})
    chain.held = {(SUPPLY, ALICE): 400 * 10 ** 6, (SUPPLY, BOB): 100 * 10 ** 6, (DEBT, Y): 200 * 10 ** 6, (COMET, ALICE): 60 * 10 ** 6}
    chain.borrowed = {(COMET, X): 25 * 10 ** 6}
    monkeypatch.setattr(lm, "_markets", lambda: [{"network": "ethereum", "address": AAVE, "label": "Aave V3 Pool"}, {"network": "ethereum", "address": COMET, "label": "Compound V3 USDC market (Comet)"}])
    monkeypatch.setattr(lm, "_Reader", lambda a: a)
    chain.explorer = None

    async def explorer(adapter, contract):
        return {}, chain.explorer, "TEST FIXTURE", None
    monkeypatch.setattr(lm, "_explorer", explorer)
    return chain


def read(chain, asset=USDC):
    return asyncio.run(lm.read("ethereum", asset, adapter=chain))


def test_rates_use_and_largest_accounts_without_a_holder_list_are_at_least(market):
    d = read(market)
    aave, comet = d["markets"]
    assert (aave["supply_rate_percent"], aave["borrow_rate_percent"], aave["used_percent"], aave["state"]) == ("3.5", "4.5", "80.00", [])
    s = aave["suppliers"]
    assert (s["top1_percent"], s["top5_percent"], s["at_least"], s["basis"], s["total"]) == ("40.00", None, True, lm.RECENT, "1000") and s["accounts"][0]["address"] == ALICE
    assert (comet["supply_rate_percent"], comet["used_percent"]) == ("3.1536", "50") and comet["borrowers"]["top1_percent"] == "50.00" and "not a forecast and not advice" in d["notes"][0]


def test_with_the_explorers_list_the_shares_are_exact(market):
    market.explorer = {"items": [{"address": {"hash": a}, "value": "1"} for a in (BOB, ALICE)]}
    s = read(market)["markets"][0]["suppliers"]
    assert (s["basis"], s["at_least"], s["top1_percent"], s["top5_percent"]) == (lm.LIST, False, "40.00", "50.00"), "balances are asked again; the explorer's own number is not used"
    market.held[SUPPLY, BOB] = DOWN
    s = read(market)["markets"][0]["suppliers"]
    assert s["at_least"] and s["unread"] == 1


def test_what_cannot_be_read_is_not_readable(market):
    market.refuse, market.logs = HEAD + 1, []
    s = read(market)["markets"][0]["suppliers"]
    assert s["basis"] == lm.UNREAD and s["top1_percent"] is None and s["accounts"] == []
    market.refuse, market.logs = None, [moved(SUPPLY, ALICE, BOB, 5, 1)]
    market.held[SUPPLY, ALICE] = 5000 * 10 ** 6
    s = read(market)["markets"][0]["suppliers"]
    assert "more than the total" in s["basis"] and s["top1_percent"] is None


def test_states_other_tokens_and_unread_markets(market):
    frozen = 1 << 56 | 1 << 57 | 1 << 60
    market.calls[AAVE, function_selector("getReserveData(address)")] = "0x" + f"{frozen:064x}" + market.calls[AAVE, function_selector("getReserveData(address)")][66:]
    assert read(market)["markets"][0]["state"] == ["frozen: no new deposits or loans", "paused", "borrowing is off"]
    market.calls[COMET, function_selector("getUtilization()")] = DOWN
    d = read(market)
    assert [m["market"] for m in d["markets"]] == ["Aave V3 Pool"] and d["not_read"][0]["market"].startswith("Compound")
    with pytest.raises(ValueError, match="official list"):
        asyncio.run(lm.read("polygon", USDC, adapter=market))


# ---------------------------------------------------------------- orders
def fill(name):
    v = REAL[name]
    t = v["log"]["topics"]
    return bytes.fromhex(v["data"]), v["log"]["address"].lower(), "0x" + t[3][-40:], int(v["log"]["data"], 16), t[1]


@pytest.mark.parametrize("name, sell, buy", [("v2", 6580 * 10 ** 6, 13003588), ("v1", 18801905009015513451, 741231261551420389881)])
def test_a_real_uniswapx_order_is_proven_by_its_hash(name, sell, buy):
    data, reactor, swapper, nonce, order_hash = fill(name)
    order = of.dutch_order(b"\x01" * 100 + data, reactor, swapper, nonce, order_hash)
    assert order["sell_most"] == sell and [b["least"] for b in order["buy"]] == [buy] and order["buy"][0]["receiver"] == swapper
    changed = bytearray(data)
    changed[32 * 3 + 31 if name == "v2" else 32 * 6 + 31] ^= 1  # another amount in the call data
    assert of.dutch_order(bytes(changed), reactor, swapper, nonce, order_hash) is None and of.dutch_order(data, reactor, swapper, nonce, "0x" + "0" * 64) is None and of.dutch_order(data[:300], reactor, swapper, nonce, order_hash) is None


def test_a_real_cow_order_is_proven_by_its_hash():
    trade, data = REAL["cow"]["trade"], bytes.fromhex(REAL["cow"]["data"])
    uid = of._Words(bytes.fromhex(trade["data"][2:]))
    order_hash = "0x" + uid.dynamic(uid.number(160))[:32].hex()
    terms = of.cow_orders(data, 42161)
    assert terms[order_hash]["sell"] == 2 * 10 ** 6 and terms[order_hash]["buy"] == 1999400 and terms[order_hash]["kind"] == "sell"
    assert order_hash not in of.cow_orders(data, 1) and of.cow_orders(b"\0\0\0\0" + data[4:], 42161) == {}
    for broken in (data[:200], data[:4] + b"\xff" * 400):
        with pytest.raises((ValueError, IndexError)):
            of.cow_orders(broken, 42161)


class Tx(Chain):
    logs_, tx, status = [], {}, "0x1"

    async def rpc(self, method, params, cache=True):
        if method == "eth_getTransactionByHash":
            return self.tx
        if method == "eth_getTransactionReceipt":
            return self.tx and {"status": self.status, "blockNumber": "0x64", "logs": self.logs_, "transactionHash": BLOCK}
        return await super().rpc(method, params, cache)


def paid(token, a, b, amount):
    return {"address": token, "topics": [of.TRANSFER, pad(a), pad(b)], "data": num(amount)}


def order(chain, network="ethereum"):
    return asyncio.run(of.read(network, "0x" + "1" * 64, adapter=chain))


def uniswap(*moves, extra=(), emitter=None):
    data, reactor, swapper, nonce, _ = fill("v2")
    terms = of.dutch_order(data, reactor, swapper, nonce, REAL["v2"]["log"]["topics"][1])
    chain = Tx(meta={terms["sell_token"]: ("USDT", 6), terms["buy"][0]["token"]: ("WBTC", 8)})
    chain.tx, chain.logs_ = {"input": "0x" + data.hex(), "to": X}, [{"address": Y, "topics": [], "data": "0x"}, {**REAL["v2"]["log"], **({"address": emitter} if emitter else {})}, *(paid(terms["sell_token"] if way == "out" else terms["buy"][0]["token"], swapper if way == "out" else X, X if way == "out" else swapper, n) for way, n in moves), *extra]
    return chain


@pytest.mark.parametrize("arrived, state", [(13003588, "exactly as asked"), (13098951, "better than asked"), (13003587, "less than asked"), (0, "less than asked")])
def test_what_arrived_is_compared_with_what_was_asked(monitoring_setup, arrived, state):
    o = order(uniswap(("out", 6580 * 10 ** 6), ("in", arrived)))["orders"][0]
    assert o["recognised"] and o["filler"] == "0x" + REAL["v2"]["log"]["topics"][2][-40:] and o["arrived"][0]["state"] == state and o["left"]["state"] == "within what was asked" and o["asked"]["buy"][0]["amount"] == "0.13003588"


def test_an_event_of_another_contract_or_a_second_order_proves_nothing(monitoring_setup):
    o = order(uniswap(("in", 13098951), emitter=X))["orders"][0]
    assert not o["recognised"] and o["asked"] is None and o["arrived"] == [] and "not known" in o["why"]
    d = order(uniswap(("in", 13098951), extra=[REAL["v2"]["log"]]))
    assert d["orders_total"] == 2 and all(x["arrived"] == [] and "cannot be told apart" in x["why"] for x in d["orders"])


def test_cow_order_with_its_receiver(monitoring_setup):
    trade = REAL["cow"]["trade"]
    chain = Tx(meta={})
    chain.id = "arbitrum-one"
    chain.tx, chain.logs_ = {"input": "0x" + REAL["cow"]["data"], "to": of.COW}, [trade, REAL["cow"]["settlement"]]
    owner, words = "0x" + trade["topics"][1][-40:], trade["data"][2:]
    chain.logs_ = [*chain.logs_, paid("0x" + words[64 + 24:128], of.COW, owner, 2001061)]
    o = order(chain, "arbitrum-one")["orders"][0]
    assert o["asked"]["buy"][0]["raw"] == "1999400" and o["arrived"][0]["state"] == "better than asked" and o["arrived"][0]["note"] is None and o["filler"] == "0x" + REAL["cow"]["settlement"]["topics"][1][-40:] and "part" not in o["asked"]
    chain.logs_ = chain.logs_[:2]
    assert "transfers to the receiver show 0" in order(chain, "arbitrum-one")["orders"][0]["arrived"][0]["note"]
    chain.tx = {**chain.tx, "to": X}  # through another contract: the terms cannot be proven
    o = order(chain, "arbitrum-one")["orders"][0]
    assert o["asked"] is None and o["arrived"][0]["state"] == "unknown" and "not known" in o["why"]


def test_an_across_deposit_without_a_fill_is_not_called_unpaid(monitoring_setup, monkeypatch):
    from test_bridge_ids import across
    sent, done = across()
    fixed = lambda r, n: [{**r["logs"][0], "transactionHash": BLOCK}]
    chain = Tx(meta={})
    chain.id, chain.tx, chain.logs_ = "arbitrum-one", {"input": "0x", "to": X}, fixed(sent, 1)

    async def nothing(where, moment):
        return None
    monkeypatch.setattr(of.bridge_exposure, "_find", nothing)
    o = order(chain, "arbitrum-one")["orders"][0]
    assert o["protocol"] == ids.ACROSS and o["filler"] is None and "not proof that there was none" in o["why"] and o["asked"]["buy"][0]["raw"] == "99" and (o["sell_network"], o["buy_network"]) == ("arbitrum-one", "base")


def test_no_order_a_failed_and_an_unknown_transaction(monitoring_setup):
    chain = Tx()
    chain.tx = {"input": "0x", "to": X}
    assert order(chain)["orders"] == []
    chain.status = "0x0"
    assert "failed" in order(chain)["status"]
    chain.tx = None
    with pytest.raises(NotFound):
        order(chain)


@pytest.mark.parametrize("path", ["defi/ethereum/lending-market/" + USDC, "order-fill/ethereum/0x" + "1" * 64])
def test_the_routes_need_a_sign_in(monitoring_setup, path):
    app.dependency_overrides.clear()
    assert TestClient(app).get("/api/v1/intel/" + path).status_code == 401
    as_user(INV)
    assert TestClient(app).get("/api/v1/intel/" + path[:-3]).status_code == 422
