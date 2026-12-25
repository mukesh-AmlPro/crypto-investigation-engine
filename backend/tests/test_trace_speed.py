"""A slow wallet or a slow list must not cost the rest of a trace. Invented data only."""
import asyncio
import time

import httpx
import pytest

from app.chains import base
from app.chains.base import transfer
from app.chains.evm import EVMChain
from app.chains import evm
from app.intel import trace as trace_module

A = ["0x" + c * 40 for c in "123456789"]
SEED = "0x" + "a" * 40


def row(a, b, n):
    return transfer("ethereum", "0x" + str(n) * 64, from_address=a, to_address=b, amount="1", asset="ETH", block=1,
                    timestamp="2030-01-01T00:00:00+00:00", source="TEST FIXTURE", address=a)


def chain(monkeypatch, delays):
    running, peak, order = [0], [0], []

    async def history(self, address, limit=50, cursor=None):
        order.append(address)
        running[0] += 1
        peak[0] = max(peak[0], running[0])
        try:
            await asyncio.sleep(delays.get(address, 0.01))
        finally:
            running[0] -= 1
        rows = [row(SEED, a, i + 1) for i, a in enumerate(A[:5])] if address == SEED else [row(address, A[8], 9)] if address in A[:5] else []
        return self.history_result(address, rows, complete=True, url="https://test.invalid")
    monkeypatch.setattr(EVMChain, "history", history)
    return peak, order


def run(**kw):
    return asyncio.run(trace_module.trace("ethereum", SEED, max_hops=2, **kw))


def test_wallets_are_read_together_and_the_result_does_not_depend_on_who_answers_first(monkeypatch):
    peak, _ = chain(monkeypatch, {A[0]: 0.2})
    slow_first = run()
    assert peak[0] == trace_module.PARALLEL_HISTORIES
    chain(monkeypatch, {A[1]: 0.1, A[2]: 0.05})
    other = run()
    key = lambda t: ([n["address"] for n in t["nodes"]], [(e["from"], e["to"], e["tx_hash"]) for e in t["edges"]])  # noqa: E731
    assert key(slow_first) == key(other) and len(other["edges"]) == 10


def test_a_wallet_that_never_answers_costs_only_its_own_time(monkeypatch):
    chain(monkeypatch, {A[0]: 30})
    monkeypatch.setattr(trace_module, "ADDRESS_TIME_BUDGET_SECONDS", 0.3)
    started = time.monotonic()
    t = run()
    assert time.monotonic() - started < 3
    states = {n["address"]: n.get("history_coverage") for n in t["nodes"]}
    assert states[A[0]] == "ERROR" and all(states[a] == "COMPLETE" for a in A[1:5])
    stuck = next(p for p in t["data_coverage"]["per_address"] if p["address"] == A[0])
    assert stuck["truncation_reasons"] == ["address_time_budget_exhausted"] and t["data_coverage"]["status"] == "PARTIAL"


def test_the_address_limit_is_not_exceeded_by_reading_ahead(monkeypatch):
    _, order = chain(monkeypatch, {})
    t = run(max_addresses=3)
    assert order == [SEED, A[0], A[1]] and t["summary"]["truncated"] is True


@pytest.mark.parametrize("path", ["blockscout", "etherscan"])
def test_a_slow_internal_list_is_reported_missing_instead_of_blocking_the_page(monkeypatch, path):
    async def reply(request):
        text = str(request.url)
        if "internal" in text:
            await asyncio.sleep(5)
        return httpx.Response(200, json={"items": [], "next_page_params": None, "status": "1", "message": "OK", "result": []})
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(reply))
    assert evm.INTERNAL_SECONDS + evm.SECOND_INTERNAL_SECONDS < evm.HISTORY_SECONDS  # both explorers silent: the page is still shown
    monkeypatch.setattr(evm, "INTERNAL_SECONDS", 0.2)
    monkeypatch.setattr(evm, "SECOND_INTERNAL_SECONDS", 0.2)
    adapter = EVMChain("ethereum")
    adapter.etherscan_key = "TEST"
    started = time.monotonic()
    call = adapter._blockscout_history(SEED, 50, None, "https://b.test/api/v2") if path == "blockscout" else adapter._etherscan_history(SEED, 50, None, "https://e.test/api")
    page = asyncio.run(call)
    assert time.monotonic() - started < 2
    assert page["complete_history"] is False and page["history_coverage"] == "bounded" and page["coverage_note"] == evm.INTERNAL_MISSING
