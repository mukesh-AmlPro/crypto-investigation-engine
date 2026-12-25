"""S7.17: wallets that go round in one pool. TEST FIXTURE chain reads only."""
import asyncio

import pytest

from app.intel import round_trades as rt
from app.chains.base import SourceUnavailable
from test_governance import adr, w
from test_protocol_checks import ALICE, BOB, CONTRACT, FACTORY2, HEAD, POOL, X, Y, Chain, tx


def swap(n, block, gain):
    ins, outs = [max(0, g) for g in gain], [max(0, -g) for g in gain]
    return {"address": POOL, "topics": [rt.SWAP["v2"], "0x" + adr(X), "0x" + adr(Y)], "data": "0x" + "".join(w(v) for v in ins + outs), "blockNumber": hex(block),
            "transactionHash": tx(n), "transactionIndex": "0x0", "logIndex": hex(n), "blockHash": tx(block), "removed": False}


class Pool(Chain):
    signers: dict = {}

    async def request(self, method, url, *, params=None, json=None, **more):
        if json["method"] == "eth_getTransactionByHash":
            who = self.signers.get(json["params"][0])
            return {"result": {"hash": json["params"][0], "from": who} if who else None}
        return {"result": await self.rpc(json["method"], json["params"])}


def pool(trades):
    """trades: (signer, gain of the pool)"""
    c = Pool({(POOL, "token0()"): "0x" + adr(X), (POOL, "token1()"): "0x" + adr(Y), (POOL, "factory()"): "0x" + adr(FACTORY2), (POOL, "getReserves()"): "0x" + w(1000) + w(1000) + w(1)},
             {POOL: CONTRACT}, {X: ("AAA", 0), Y: ("BBB", 0)}, [swap(i, HEAD - 5 * i, g) for i, (_, g) in enumerate(trades)])
    c.signers = {tx(i): s for i, (s, _) in enumerate(trades) if s}
    return c


run = lambda c: asyncio.run(rt.trades("ethereum", POOL, adapter=c))  # noqa: E731
BACK_AND_FORTH = [(ALICE, (100, -100)), (ALICE, (-99, 99))]


def test_a_wallet_that_goes_round_is_counted_and_a_buyer_is_not():
    d = run(pool(BACK_AND_FORTH * 15 + [(BOB, (-50, 50))] * 10))
    top = d["people"][0]
    assert (top["address"], top["bought"], top["sold"], top["round"], top["kept_percent"]) == (ALICE, 15, 15, True, "0.50")
    assert d["going_round"] == 1 and d["trades"] == 40 and d["going_round_share_percent"] == format(2985 * 100 / 3485, ".1f") and not d["people"][1]["round"]
    assert any("not proof" in n for n in d["notes"]) and d["pool"]["factory_official"]


def test_too_few_trades_and_unread_signers_give_no_share():
    d = run(pool(BACK_AND_FORTH * 3))
    assert d["people"][0]["round"] and d["going_round_share_percent"] is None and any("too few" in n for n in d["notes"])
    d = run(pool([(None, (1, -1))] * 40))
    assert d["trades"] == 0 and d["going_round_share_percent"] is None and any("signer could not be read" in n for n in d["notes"])


def test_one_transaction_counts_once_and_negative_v3_amounts():
    people, volume = rt.rounds([{"tx_hash": "t", "signer": ALICE, "gain": g} for g in ([10, -10], [-10, 10])] * 1)
    assert (people[0]["bought"], people[0]["sold"], people[0]["net"], volume) == (1, 1, [0, 0], [20, 20])
    log = {**swap(1, 50, (1, 1)), "topics": [rt.SWAP["v3"], "0x" + adr(X), "0x" + adr(Y)], "data": "0x" + w((1 << 256) - 7) + w(9) + w(1) + w(1) + w(0)}
    assert rt.decode(log, {"address": POOL, "kind": "v3"}, 0, 100)["gain"] == [-7, 9]
    with pytest.raises(ValueError):
        rt.decode({**log, "data": "0x"}, {"address": POOL, "kind": "v3"}, 0, 100)


def test_unread_events_are_an_error_not_an_empty_answer():
    c = pool(BACK_AND_FORTH)
    c.refuse = HEAD + 1
    with pytest.raises(SourceUnavailable):
        run(c)
