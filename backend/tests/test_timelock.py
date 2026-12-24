"""S5.12.04: timelock steps in a transaction receipt."""
import asyncio

import pytest

from app.chains.abi import function_selector
from app.chains.base import SourceUnavailable
from app.intel import timelock as tl

# Public chain data, not a fixture: CallScheduled of Ethereum transaction
# 0x47af4f6a4d2291bb68ca84822b37f6e5bd06256b9b9a37d58b876740258c5cb6.
OP = "0xf33e1c221c8ae951af4bb734fffe5466f9880c6d54aa4cb71ecaf6ff79e232e2"
PLANNED = {"address": "0xd48ea6df9d3cdb6e3a68fb12fa6c62f66e2d9a38",
           "topics": ["0x4cf4410cc57040e44862ef0f45f3dd5a5e02db8eb8add648d4b0e236f1d07dca", OP, "0x" + "0" * 64],
           "data": "0x" + "c15bbf1ad6129859628d06115a64581006ec62ac".rjust(64, "0") + "0" * 64 + "a0".rjust(64, "0") + "0" * 64
                   + "a8c0".rjust(64, "0") + "44".rjust(64, "0")
                   + "2f2ff15d9f2df0fed2c77648de5860a4cc508cd0818c85b8b8a1ab4ceeef8d981c8956a6"
                   + "3060252214a1d0abf5000b0d9182e7d684336bc0".rjust(64, "0") + "0" * 56}
w = lambda n: format(n, "x").rjust(64, "0")


def topic(contracts, step):
    return next(t for t, s in contracts.items() if s == step)


def compound(signature, step="planned", eta=1_800_000_000):
    """TEST FIXTURE in the Compound Timelock layout."""
    text = signature.encode().hex()
    body = w(5) + w(128) + w(192) + w(eta) + w(len(signature)) + text.ljust(64, "0") + w(32) + w(7)
    return {"address": "0x" + "c" * 40, "topics": [topic(tl.COMPOUND, step), "0x" + "1" * 64, "0x" + ("d" * 40).rjust(64, "0")],
            "data": "0x" + body}


class Node:
    def __init__(self, stamp=1, delay=43200, dead=False):
        self.stamp, self.delay, self.dead = stamp, delay, dead

    async def rpc(self, method, params, cache=True):
        if self.dead:
            raise SourceUnavailable("TEST FIXTURE down")
        first = params[0]["data"][:10] in (function_selector("getMinDelay()"), function_selector("delay()"))
        return "0x" + w(self.delay if first else self.stamp)


def steps(*logs, **node):
    return asyncio.run(tl.steps(Node(**node), {"logs": list(logs)}))


def test_a_real_planned_role_grant():
    item = steps(PLANNED)["items"][0]
    assert (item["operation"], item["step"], item["function"], item["delay_seconds"]) == (OP, "planned", "grantRole(bytes32,address)", 43200)
    assert item["target"] == "0xc15bbf1ad6129859628d06115a64581006ec62ac" and item["confirmed"] and item["state_now"] == "carried out"


@pytest.mark.parametrize("stamp,state", [(0, "not planned"), (1, "carried out"), (1_800_000_000, "waiting or ready")])
def test_state_now_comes_from_the_contract(stamp, state):
    item = steps(PLANNED, stamp=stamp)["items"][0]
    assert item["state_now"].startswith(state) and bool(item["ready_at"]) == (stamp > 1)


def test_a_contract_that_does_not_answer_is_not_confirmed():
    item = steps(PLANNED, dead=True)["items"][0]
    assert not item["confirmed"] and item["state_now"] == "unknown" and item["minimum_delay_seconds"] is None


def test_compound_form_and_cancelling():
    item = steps(compound("setDelay(uint256)"))["items"][0]
    assert (item["style"], item["function"], item["value_wei"], item["target"]) == ("Compound Timelock", "setDelay(uint256)", "5", "0x" + "d" * 40)
    assert item["selector"] == function_selector("setDelay(uint256)") and item["earliest_at"].startswith("2027-01-15")
    assert "not in the queue" in steps(compound("x()", "cancelled"), stamp=0)["items"][0]["state_now"]
    gone = {"address": "0x" + "c" * 40, "topics": [topic(tl.OZ, "cancelled"), OP], "data": "0x"}
    assert steps(gone)["items"][0]["step"] == "cancelled" and steps(gone)["items"][0]["target"] is None


def test_nothing_broken_and_many():
    assert steps({"address": "0x" + "c" * 40, "topics": ["0x" + "9" * 64], "data": "0x"}, {"topics": []}, None) is None
    cut = steps({**PLANNED, "data": PLANNED["data"][:200]})
    assert cut["items"] == [] and cut["unreadable"] == 1
    many = steps(*[PLANNED] * 25)
    assert len(many["items"]) == 20 and many["omitted"] == 5
