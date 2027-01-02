"""What was read of each list of a history: native coin, tokens, internal transfers (S2.16; final roadmap S01-06, S07-07). TEST FIXTURE data."""
import asyncio

import pytest

from app.chains.base import RateLimited, list_states, read_lists
from app.chains.evm import EVMChain, _lists
from app.chains.registry import ORDER, get_adapter
from app.intel import profile

A = "0x" + "a" * 40


def states(lists):
    return {k: v["state"] for k, v in lists.items()}


@pytest.mark.parametrize("complete,cursor,expected", [(True, None, "complete"), (False, None, "partial"), (None, "x", "partial"), (True, "x", "partial"), (None, None, "unknown")])
def test_one_list_source(complete, cursor, expected):
    assert states(list_states({"native": True, "token": False, "internal": None}, complete, cursor)) == {"native": expected, "token": "unsupported", "internal": "absent"}


def test_every_network_says_what_its_source_lists():
    for network in ORDER:
        listed = get_adapter(network).history_lists
        assert set(listed) == {"native", "token", "internal"} and all(v in (True, False, None) for v in listed.values()), network
    assert get_adapter("tron").history_lists["internal"] is False and get_adapter("bitcoin").history_lists["token"] is None


def test_block_numbers_of_an_explorer():
    assert _lists({"native": 0, "token": 120, "internal": None}) == {"native": {"state": "complete", "from_block": None}, "token": {"state": "partial", "from_block": 120},
                                                                     "internal": {"state": "unknown", "from_block": None}}


def page(**methods):
    return {"methods": {k: {"state": v, "from_block": None} for k, v in methods.items()}}


def test_a_hole_in_one_page_stays_and_rows_are_counted_per_list():
    rows = [{"kind": "native", "timestamp": "2026-01-02T00:00:00+00:00"}, {"kind": "nft", "timestamp": "2026-01-05T00:00:00+00:00"}, {"kind": "token", "timestamp": "2026-01-03T00:00:00+00:00"}, {"kind": "internal", "timestamp": None}]
    found = read_lists([page(native="partial", token="partial", internal="unknown"), page(native="complete", token="partial", internal="complete")], rows)
    assert states(found) == {"native": "complete", "token": "partial", "internal": "unknown"}
    assert (found["token"]["rows"], found["token"]["oldest"][:10], found["token"]["newest"][:10]) == (2, "2026-01-03", "2026-01-05") and found["internal"]["oldest"] is None
    assert states(read_lists([{}], rows)) == dict.fromkeys(("native", "token", "internal"), "unknown"), "a source that says nothing is unknown, never complete"
    assert states(read_lists([], [])) == dict.fromkeys(("native", "token", "internal"), "unknown")


def explorer(answers):
    chain = EVMChain("ethereum")
    chain.history_url, chain.etherscan_key = "https://api.etherscan.io/v2/api", "test-key"

    async def request(method, url, params=None, **more):
        found = answers[params["action"]]
        if isinstance(found, Exception):
            raise found
        return {"status": "1", "result": found}
    chain.request = request
    return chain


def test_each_list_of_an_explorer_is_told_apart_when_one_fails_and_one_is_cut():
    row = {"hash": "0x" + "1" * 64, "from": A, "to": "0x" + "b" * 40, "value": "1", "timeStamp": "1767225600", "blockNumber": "500", "gasUsed": "1", "gasPrice": "1", "isError": "0"}
    chain = explorer({"txlist": [row], "tokentx": [{**row, "contractAddress": "0x" + "c" * 40, "tokenSymbol": "X", "tokenDecimal": "0", "value": str(n)} for n in range(1, 11)], "txlistinternal": RateLimited("busy")})
    found = asyncio.run(chain._etherscan_history(A, 10, None, chain.history_url))
    assert states(found["methods"]) == {"native": "complete", "token": "partial", "internal": "unknown"} and found["methods"]["token"]["from_block"] == 500
    assert found["complete_history"] is not True


def test_the_wallet_page_gets_the_lists():
    class Source:
        history_note = ""

        async def history(self, address, limit, cursor):
            return {**page(native="partial", token="unsupported", internal="absent"), "items": [{"kind": "native", "tx_hash": "1"}], "source": "s", "complete_history": None}
    _, coverage = asyncio.run(profile.collect_history(Source(), "a", 1))
    assert states(coverage["lists"]) == {"native": "partial", "token": "unsupported", "internal": "absent"} and coverage["lists"]["native"]["rows"] == 1
