"""S4.15.05: deployer funding inside contract calls and with tokens. Fixture explorer answers only."""
import pytest

from app.chains import base
from app.chains.base import SourceUnavailable
from app.chains.evm import EVMChain
from test_contract_forensics import A, FUNDER, OWNER, TX, chain, check  # noqa: F401

USDT = "0xdac17f958d2ee523a2206206994597c13d831ec7"
TX2, TX3 = "0x" + "2" * 64, "0x" + "3" * 64


@pytest.fixture()
def lists(monkeypatch):
    answers = {}
    original = EVMChain.request

    async def request(self, method, url, *args, **kwargs):
        action = (kwargs.get("params") or {}).get("action")
        if action in ("txlistinternal", "tokentx"):
            value = answers.get(action, {"status": "0", "message": "No transactions found", "result": []})
            if isinstance(value, Exception):
                raise value
            return value
        return await original(self, method, url, *args, **kwargs)
    monkeypatch.setattr(EVMChain, "request", request)
    return answers


def funding(chain_state):
    chain_state["code"][A], chain_state["creator"] = "0x6001", OWNER
    base.CACHE.items.clear()
    return check()["deployer_funding"]


def test_funding_inside_a_call_and_with_tokens_is_found_in_block_order(chain, lists):  # noqa: F811
    lists["txlistinternal"] = {"status": "1", "result": [{"from": FUNDER, "to": OWNER, "value": "9", "blockNumber": "5", "hash": TX2, "isError": "0"}]}
    lists["tokentx"] = {"status": "1", "result": [
        {"from": FUNDER, "to": OWNER, "value": "2500000", "blockNumber": "3", "hash": TX3, "contractAddress": USDT, "tokenSymbol": "USDT", "tokenDecimal": "6"},
        {"from": FUNDER, "to": OWNER, "value": "1", "blockNumber": "4", "hash": TX3, "contractAddress": "<img>", "tokenSymbol": "X", "tokenDecimal": "6"}]}
    out = funding(chain)
    assert out["status"] == "found" and out["not_read"] == []
    assert [(t["kind"], t["block"]) for t in out["transfers"]] == [("token", 3), ("internal", 5)]
    token = out["transfers"][0]
    assert (token["amount"], token["token_symbol"], token["token_contract"], token["value_wei"]) == ("2.5", "USDT", USDT, None)
    assert "inside contract calls" in out["note"]


def test_a_list_that_could_not_be_read_is_named_and_nothing_found_stays_unknown(chain, lists):  # noqa: F811
    lists["txlistinternal"] = SourceUnavailable("TEST FIXTURE down")
    lists["tokentx"] = {"status": "0", "message": "NOTOK", "result": "rate limit"}
    out = funding(chain)
    assert out["status"] == "unknown" and out["not_read"] == ["transfers inside contract calls", "token transfers"]
    assert "Not read: transfers inside contract calls, token transfers." in out["note"] and "unknown" in out["note"]


def test_direct_funding_still_found_and_later_or_outgoing_rows_ignored(chain, lists):  # noqa: F811
    chain["txs"] = [{"from": FUNDER, "to": OWNER, "value": "5", "blockNumber": "7", "hash": TX, "isError": "0"}]
    lists["tokentx"] = {"status": "1", "result": [{"from": OWNER, "to": FUNDER, "value": "1", "blockNumber": "2", "hash": TX3, "contractAddress": USDT, "tokenDecimal": "6"}]}
    out = funding(chain)
    assert [t["kind"] for t in out["transfers"]] == ["direct"] and out["transfers"][0]["from"] == FUNDER
