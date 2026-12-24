"""Signer history of a Safe (roadmap S5.12.03). All logs and answers below are TEST FIXTURES, not real Safe data."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import ChainError
from app.intel import safe_monitor, safe_signers as ss
from app.main import app

SAFE = safe_monitor.to_checksum("0x" + "5a" * 20)
A, B, C = ("0x" + x * 20 for x in ("a1", "b2", "c3"))
LATEST = 50_000
CREATED = 45_000
TX = {n: "0x" + format(n, "064x") for n in range(1, 9)}
TOPIC = {name: t for t, name in ss.SIGNER_EVENTS.items()}


def word(v):
    return v[2:].rjust(64, "0") if isinstance(v, str) else format(v, "064x")


def log(event, block, tx, index=0, *, owner=None, threshold=None, owners=None, indexed=False, **extra):
    topics, data = [TOPIC[event]], ""
    if event == "setup":
        topics.append("0x" + word(A))
        data = word(0x80) + word(threshold) + word(0) + word(0) + word(len(owners)) + "".join(word(o) for o in owners)
    elif owner and indexed:
        topics.append("0x" + word(owner))
    else:
        data = word(owner or threshold)
    return {"address": SAFE.lower(), "topics": topics, "data": "0x" + data, "blockNumber": hex(block), "logIndex": hex(index),
            "transactionHash": TX[tx], **extra}


FULL = [log("setup", CREATED, 1, owners=[A, B], threshold=1),
        log("owner_added", 46_000, 2, 0, owner=C), log("threshold_changed", 46_000, 2, 1, threshold=2),
        log("owner_removed", 47_000, 3, 4, owner=B, indexed=True)]


class Chain:
    id, name = "ethereum", "Ethereum"

    def __init__(self, logs, owners=(A, C), threshold=2, oldest=0, code="0x60"):
        self.logs, self.owners, self.threshold, self.oldest, self.code, self.ranges = logs, owners, threshold, oldest, code, []

    async def rpc(self, method, params, cache=True):
        if method == "eth_blockNumber":
            return hex(LATEST)
        if method == "eth_getCode":
            return self.code
        if method == "eth_call":
            if self.owners is None:
                raise ChainError("execution reverted")
            return "0x" + (word(32) + word(len(self.owners)) + "".join(word(o) for o in self.owners)
                           if params[0]["data"] == ss.GET_OWNERS else word(self.threshold))
        if method == "eth_getTransactionReceipt":
            return {"blockNumber": hex(CREATED), "logs": [x for x in FULL if x["transactionHash"] == params[0]]}
        if method == "eth_getBlockByNumber":
            return {"timestamp": hex(1_760_000_000 + int(params[0], 16))}
        assert method == "eth_getLogs"
        start, end = int(params[0]["fromBlock"], 16), int(params[0]["toBlock"], 16)
        if start < self.oldest:
            raise ChainError("archive range refused")
        self.ranges.append((start, end))
        return [x for x in self.logs if start <= int(x["blockNumber"], 16) <= end]


class Service:
    def __init__(self, tx=TX[1]):
        self.tx = tx

    async def creation(self, safe):
        if self.tx is None:
            raise ChainError("no answer")
        return {"transactionHash": self.tx}


@pytest.fixture(autouse=True)
def no_explorer(monkeypatch):
    monkeypatch.setattr(ss, "explorer_apis", lambda adapter: [])
    monkeypatch.setattr(ss, "RETRY_SECONDS", 0)


def run(chain, service=None):
    return asyncio.run(ss.history(chain, service or Service(), SAFE))


def test_complete_history_from_the_setup_to_now_with_signers_after_each_change():
    r = run(Chain(FULL))
    assert r["state"] == "complete" and r["unread"] == [] and r["read"] == {"from_block": CREATED, "to_block": LATEST}
    assert [[e["event"] for e in c["events"]] for c in r["changes"]] == [["setup"], ["owner_added", "threshold_changed"], ["owner_removed"]]
    assert [(c["owners_after"], c["threshold_after"]) for c in r["changes"]] == [([A, B], 1), ([A, B, C], 2), ([A, C], 2)]
    assert r["changes"][2]["tx_hash"] == TX[3] and r["changes"][2]["block"] == 47_000 and r["changes"][2]["timestamp"]


def test_an_unread_range_is_unknown_and_never_no_change():
    # The node refuses blocks below 48,000, and nothing happened after them.
    r = run(Chain(FULL, oldest=48_000), Service(None))
    assert r["state"] == "unavailable" and r["read"] is None and r["unread"] == [{"from_block": 0, "to_block": LATEST, "status": "unknown"}]
    assert r["changes"] == [] and any("signer history is unknown" in n for n in r["notes"])
    r = run(Chain([log("owner_removed", 47_000, 3, owner=B)], oldest=40_002), Service(None))
    assert r["state"] == "incomplete" and r["read"]["from_block"] == 40_002
    assert r["unread"] == [{"from_block": 0, "to_block": 40_001, "status": "unknown"}] and "archive range refused" in " ".join(r["notes"])
    assert r["at_start"] == {"owners": [A, B, C], "threshold": 2}


def test_the_setup_transaction_shows_that_something_changed_in_the_blocks_that_were_not_read(monkeypatch):
    monkeypatch.setattr(ss, "_windows", lambda first, end, limit: iter([(49_000, end)]))
    r = run(Chain(FULL))
    assert r["state"] == "incomplete" and r["unread"] == [{"from_block": CREATED, "to_block": 48_999, "status": "unknown"}]
    assert [c["events"][0]["event"] for c in r["changes"]] == ["setup"]
    assert any("at least one change is in the blocks that were not read" in n for n in r["notes"])
    same = run(Chain([], owners=(A, B), threshold=1))
    assert same["state"] == "incomplete" and any("undone in between would not show" in n for n in same["notes"])


def test_time_limit_leaves_the_rest_unknown(monkeypatch):
    monkeypatch.setattr(ss, "READ_SECONDS", -1)
    r = run(Chain(FULL), Service(None))
    assert r["unread"][0]["to_block"] == r["read"]["from_block"] - 1 and "limit was reached" in " ".join(r["notes"])


def test_missing_event_is_a_contradiction_not_a_guess():
    r = run(Chain(FULL[:1] + FULL[3:]))  # the addition of C and the new threshold are missing
    assert r["state"] == "incomplete" and all(c["owners_after"] is None and c["threshold_after"] is None for c in r["changes"])
    assert any("do not add up" in n for n in r["notes"])


def test_malformed_and_foreign_records_are_counted():
    bad = [{**FULL[1], "data": "0x12", "logIndex": "0x9"}, {**FULL[1], "address": "0x" + "77" * 20, "logIndex": "0xa"},
           {**FULL[0], "data": "0x" + word(0x80) + word(1) + word(0) + word(0) + word(10 ** 9), "logIndex": "0xb"}]
    r = run(Chain(FULL + bad))
    assert r["state"] == "incomplete" and any(n.startswith("3 records were malformed") for n in r["notes"])


def test_old_safe_without_setup_event_and_a_contract_that_is_no_safe():
    r = run(Chain([], owners=(A,), threshold=1), Service(TX[8]))  # a transaction that does not mention this Safe is not its creation
    assert r["created_block"] is None and r["state"] == "complete" and r["read"]["from_block"] == 0
    assert any("before version 1.3.0" in n for n in r["notes"])
    r = run(Chain([], owners=None))
    assert r["state"] == "incomplete" and any("may not be a Safe" in n for n in r["notes"])
    assert run(Chain([], code="0x")) is None


def test_explorer_answer_covers_everything_and_a_cut_one_does_not(monkeypatch):
    monkeypatch.setattr(ss, "explorer_apis", lambda adapter: [("X", "https://x", {})])
    calls = []

    async def fetch(adapter, topic0, address=None, window=None):
        calls.append(topic0)
        padded = [{**x, "topics": x["topics"] + [None], "timeStamp": "0x68e00000"} for x in FULL if x["topics"][0] == topic0]
        return padded, {"source": "X", "complete": complete, "window": "full history", "note": None}
    monkeypatch.setattr(ss, "fetch_logs", fetch)
    complete = True
    chain = Chain([])
    r = run(chain, Service(None))
    assert r["state"] == "complete" and len(calls) == 4 and chain.ranges == [] and r["source"] == "X" and len(r["changes"]) == 3
    complete = False
    assert run(Chain(FULL))["source"] == "Ethereum JSON-RPC"


def test_route_needs_sign_in_and_a_supported_network(monkeypatch):
    client, path = TestClient(app), f"/api/v1/intel/safe/ethereum/{SAFE}/signers"
    monkeypatch.setattr("app.chains.registry.get_adapter", lambda network: Chain(FULL))
    monkeypatch.setattr(safe_monitor, "_service", lambda network: Service())
    r = client.get(path)
    assert r.status_code == 200 and r.json()["state"] == "complete" and r.json()["safe"] == SAFE
    assert client.get(f"/api/v1/intel/safe/bitcoin/{SAFE}/signers").status_code == 404
    monkeypatch.setattr("app.chains.registry.get_adapter", lambda network: Chain([], code="0x"))
    assert client.get(path).status_code == 404
    app.dependency_overrides.pop(get_current_user)  # the shared fixture clears the rest afterwards
    assert client.get(path).status_code == 401
