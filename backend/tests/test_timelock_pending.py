"""S5.12.04: every waiting operation of one timelock, from its events and checked with the contract. Fixture data except PLANNED."""
import asyncio

import pytest

from app.chains.abi import function_selector
from app.chains.base import SourceUnavailable
from app.intel import governance, safe_signers
from app.intel import timelock as tl
from test_timelock import OP, PLANNED, compound, topic, w

TL = PLANNED["address"]
OP2 = "0x" + "2" * 64


def oz(step, op, block, index=0):
    """TEST FIXTURE: an executed or cancelled event, or a planned copy of PLANNED under another operation id."""
    if step == "planned":
        log = {**PLANNED, "topics": [PLANNED["topics"][0], op, PLANNED["topics"][2]]}
    elif step == "carried out":
        log = {"address": TL, "topics": [topic(tl.OZ, step), op, "0x" + "0" * 64],
               "data": "0x" + ("e" * 40).rjust(64, "0") + w(0) + w(96) + w(0)}
    else:
        log = {"address": TL, "topics": [topic(tl.OZ, step), op], "data": "0x"}
    return {**log, "blockNumber": hex(block), "logIndex": hex(index), "transactionHash": "0x" + format(block, "064x")}


class Node:
    def __init__(self, stamps):
        self.stamps = stamps

    async def rpc(self, method, params, cache=True):
        data = params[0]["data"]
        if data[:10] in (function_selector("getMinDelay()"), function_selector("delay()")):
            return "0x" + w(43200)
        value = self.stamps.get("0x" + data[10:74])
        if isinstance(value, Exception):
            raise value
        return "0x" + w(value if value is not None else 0)


@pytest.fixture()
def chain(monkeypatch):
    state = {"logs": [], "from": 0, "error": None, "stamps": {}}

    async def contract(network, address, adapter):
        return Node(state["stamps"]), address.lower(), 1000

    async def read(adapter, address, first, latest, events=(), explorer=True):
        assert set(events) == set(tl.OZ) | set(tl.COMPOUND) and first == 0 and latest == 1000
        return {"logs": state["logs"], "from": state["from"], "source": "TEST FIXTURE", "error": state["error"]}
    monkeypatch.setattr(governance, "_contract", contract)
    monkeypatch.setattr(safe_signers, "_read", read)
    return state


def run(address=TL):
    return asyncio.run(tl.pending("ethereum", address))


def test_only_operations_still_planned_are_listed_and_checked_with_the_contract(chain):
    chain["logs"] = [oz("planned", OP, 10), oz("planned", OP2, 11), oz("carried out", OP2, 20), oz("planned", "0x" + "3" * 64, 12),
                     oz("cancelled", "0x" + "3" * 64, 13)]
    chain["stamps"] = {OP: 1_800_000_000}
    out = run()
    assert out["complete"] and out["waiting_count"] == 1 and out["operations_seen"] == 3
    item = out["items"][0]
    assert (item["operation"], item["state_now"], item["confirmed"]) == (OP, "waiting or ready", True)
    assert item["calls"][0]["function"] == "grantRole(bytes32,address)" and item["calls"][0]["delay_seconds"] == 43200
    assert item["planned_tx"] == "0x" + format(10, "064x") and out["notes"] == []


def test_replanned_after_cancel_is_waiting_again_and_newest_comes_first(chain):
    chain["logs"] = [oz("planned", OP, 10), oz("cancelled", OP, 11), oz("planned", OP, 30), oz("planned", OP2, 20)]
    chain["stamps"] = {OP: 1_800_000_000, OP2: 1_800_000_000}
    assert [i["operation"] for i in run()["items"]] == [OP, OP2]


def test_contract_disagreement_partial_read_and_bad_events_are_said(chain):
    chain["logs"] = [oz("planned", OP, 10), {**oz("planned", OP2, 11), "data": "0x12"}, {**oz("planned", OP2, 12), "address": "0x" + "9" * 40}]
    chain["from"], chain["stamps"] = 500, {OP: 1}  # the contract says carried out
    out = run()
    assert not out["complete"] and [i["operation"] for i in out["items"]] == [OP]
    joined = " ".join(out["notes"])
    assert "Only blocks from 500" in joined and "1 timelock event(s) could not be read" in joined and "disagree" in joined


def test_compound_queue_and_an_unanswering_contract(chain):
    chain["logs"] = [{**compound("setDelay(uint256)"), "blockNumber": "0x5", "logIndex": "0x0", "transactionHash": "0x" + "5" * 64}]
    chain["stamps"] = {"0x" + "1" * 64: SourceUnavailable("TEST FIXTURE down")}
    item = asyncio.run(tl.pending("ethereum", "0x" + "c" * 40))["items"][0]
    assert item["style"] == "Compound Timelock" and item["calls"][0]["function"] == "setDelay(uint256)" and item["state_now"] == "unknown"


def test_nothing_read_is_an_error_not_an_empty_list(chain):
    chain["from"], chain["error"] = None, "TEST FIXTURE node refused"
    with pytest.raises(SourceUnavailable, match="waiting operations are unknown"):
        run()


def test_list_is_bounded(chain, monkeypatch):
    monkeypatch.setattr(tl, "MAX_PENDING", 1)
    chain["logs"] = [oz("planned", OP, 10), oz("planned", OP2, 11)]
    out = run()
    assert len(out["items"]) == 1 and out["waiting_count"] == 2 and not out["complete"]
