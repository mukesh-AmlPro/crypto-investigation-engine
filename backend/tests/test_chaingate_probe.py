"""S2.16. Exercise the existing ChainGate-only probe without any network access."""
import asyncio
import time

import httpx
import pytest

from app.chains import base
from app.chains.base import RateLimited, SourceUnavailable
from app.chains.evm import EVMChain
from scripts import chaingate_probe as probe

TX = "0x" + "11" * 32
BLOCK = "0x" + "22" * 32
SENDER = "0x" + "ab" * 20
RECEIPT = {"transactionHash": TX, "blockNumber": "0x50", "blockHash": BLOCK, "status": "0x1"}
OTHER = "0x" + "33" * 32


def run(monkeypatch, *, block=None, receipt=RECEIPT, balance="0x0", chain_id="0xa4b1", old=None, key=""):
    calls = []
    head = {"number": "0x50", "hash": BLOCK, "timestamp": hex(int(time.time()) - 1),
            "transactions": [{"hash": TX, "from": SENDER}], **(block or {})}
    node = EVMChain("arbitrum-one")

    async def rpc(method, args, cache=True):
        assert not cache and len(node.rpc_endpoints) == 1
        if not key:
            assert node.min_interval == node.min_interval_with_key == probe.KEYLESS_CALL_INTERVAL
        assert node.rpc_endpoints[0]["kind"] == "chaingate"
        calls.append(method)
        if method == "eth_chainId":
            return chain_id
        if method == "eth_getBlockByNumber":
            return head if args[0] == "latest" else old
        if method == "eth_getBalance":
            return balance
        if method == "eth_getTransactionReceipt":
            if isinstance(receipt, Exception):
                raise receipt
            return receipt
        if method == "eth_getLogs":
            return []
        raise AssertionError(method)

    monkeypatch.setattr(node, "rpc", rpc)
    monkeypatch.setattr(probe, "EVMChain", lambda _: node)
    return asyncio.run(probe.probe("arbitrum-one", key)), calls


@pytest.mark.parametrize("status", ["0x1", "0x0"])
def test_both_mined_statuses_prove_receipt_availability(monkeypatch, status):
    result, calls = run(monkeypatch, receipt={**RECEIPT, "status": status})
    assert result["rpc_status"] == "LIVE" and result["checks"]["receipt"]["detail"] == status
    assert len(calls) == 5


@pytest.mark.parametrize("receipt", [
    None, [], {}, "0x1", {**RECEIPT, "status": None}, {**RECEIPT, "status": "0x2"},
    {**RECEIPT, "blockNumber": "0x51"}, {**RECEIPT, "blockHash": OTHER},
    {**RECEIPT, "transactionHash": OTHER},
])
def test_an_unrelated_or_incomplete_receipt_never_counts_as_live(monkeypatch, receipt):
    result, _ = run(monkeypatch, receipt=receipt)
    assert result["rpc_status"] == "FAILED" and not result["checks"]["receipt"]["ok"]


@pytest.mark.parametrize("bad", [
    {"timestamp": hex(int(time.time()) + 3600)}, {"hash": None}, {"transactions": "wrong"},
    {"transactions": [{"from": "invalid", "hash": TX}]}, {"transactions": [{"from": SENDER}]},
])
def test_malformed_or_future_blocks_fail_without_interrupting_other_networks(monkeypatch, bad):
    result, _ = run(monkeypatch, block=bad)
    assert result["rpc_status"] == "FAILED"


@pytest.mark.parametrize("balance", [False, {}, "not hex", "-1", "0x"])
def test_balance_must_be_a_quantity(monkeypatch, balance):
    result, _ = run(monkeypatch, balance=balance)
    assert result["rpc_status"] == "FAILED" and not result["checks"]["balance"]["ok"]


def test_rate_limit_remains_visible_and_prevents_more_attempts_on_that_host(monkeypatch):
    txs = [{"from": SENDER, "hash": h} for h in (TX, OTHER)]
    result, calls = run(monkeypatch, block={"transactions": txs}, receipt=RateLimited("retry later"))
    assert result["rpc_status"] == "RATE_LIMITED"
    assert calls.count("eth_getTransactionReceipt") == 1 and "eth_getLogs" not in calls


def test_a_quiet_head_can_sample_a_recent_block_but_must_verify_the_sampled_height(monkeypatch):
    earlier = {"hash": OTHER, "number": "0x4f", "timestamp": hex(int(time.time()) - 3),
               "transactions": [{"hash": TX, "from": SENDER}]}
    receipt = {**RECEIPT, "blockNumber": "0x4f", "blockHash": OTHER}
    result, _ = run(monkeypatch, block={"transactions": []}, old=earlier, receipt=receipt)
    assert result["rpc_status"] == "LIVE"
    assert result["checks"]["receipt"]["attempts"][0]["block_number"] == 79
    stale, _ = run(monkeypatch, block={"transactions": []}, old=earlier)
    assert stale["rpc_status"] == "FAILED"


def test_retries_retain_the_final_server_status_but_never_the_response_or_key(monkeypatch):
    called = []

    def handler(request):
        called.append(1)
        return httpx.Response(503 if len(called) < 3 else 502, text="private diagnostic")

    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
    monkeypatch.setattr(base, "RETRY_DELAY_SCALE", 0)
    with pytest.raises(SourceUnavailable) as failure:
        asyncio.run(EVMChain("arbitrum-one").request(
            "POST", "https://example.test/synthetic", params={"api_key": "TEST_FIXTURE"}, cache=False, source="RPC"))
    assert len(called) == 3 and str(failure.value) == "RPC returned HTTP 502"


def test_provider_echo_cannot_put_a_key_in_attempts_or_status(monkeypatch):
    key = "TEST_FIXTURE_ONLY"
    result, _ = run(monkeypatch, receipt=SourceUnavailable(f"rejected {key}"), key=key)
    assert key not in str(result) and result["rpc_status"] == "FAILED"


def test_wrong_chain_and_bad_parent_cannot_be_sampled(monkeypatch):
    mismatch, calls = run(monkeypatch, chain_id="0x1")
    assert mismatch["rpc_status"] == "FAILED" and "eth_getTransactionReceipt" not in calls
    earlier = {"hash": OTHER, "number": "0x4f", "timestamp": hex(int(time.time()) - 3),
               "transactions": [{"hash": TX, "from": SENDER}]}
    reorg, calls = run(monkeypatch, block={"transactions": [], "parentHash": TX}, old=earlier)
    assert reorg["rpc_status"] == "FAILED" and "eth_getTransactionReceipt" not in calls
