import asyncio
import importlib.util
from pathlib import Path

from app.chains.base import SourceUnavailable

spec = importlib.util.spec_from_file_location("tier1", Path(__file__).resolve().parents[1] / "scripts" / "tier1_live_check.py")
tier1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tier1)


class Good:
    async def balance(self, a):
        return {"balance": "1"}

    async def history(self, a, limit=50, cursor=None):
        return {"items": [{"tx_hash": "pending"}, {"tx_hash": "h1", "block": 5}]}

    async def transaction(self, h):
        return {"tx_hash": h}


class Picky(Good):
    async def transaction(self, h):
        assert h == "h1", "should look up the confirmed transfer"
        return {"tx_hash": h}


def test_prefers_a_confirmed_transaction(monkeypatch):
    assert run(Picky(), monkeypatch) == 0


class Broken(Good):
    async def transaction(self, h):
        raise SourceUnavailable("node down")


async def fake_trace(network, address, **kw):
    return {"nodes": [{"address": address}]}


def run(adapter, monkeypatch):
    monkeypatch.setattr(tier1, "get_adapter", lambda n: adapter)
    monkeypatch.setattr("app.intel.trace.trace", fake_trace)
    monkeypatch.setattr(tier1, "SAMPLES", {"bitcoin": "x"})
    return asyncio.run(tier1.main())


def test_all_steps_ok_exits_zero(monkeypatch, capsys):
    assert run(Good(), monkeypatch) == 0
    out = capsys.readouterr().out
    assert "| bitcoin | transaction | ok |" in out and "trace (1 hop)" in out


def test_a_failed_step_fails_the_check(monkeypatch, capsys):
    assert run(Broken(), monkeypatch) == 1
    assert "FAILED: SourceUnavailable: node down" in capsys.readouterr().out


def test_ethereum_history_reserves_fallback_time_and_checks_a_real_transfer(monkeypatch):
    budgets = []
    original = asyncio.wait_for

    async def timed(coro, timeout):
        budgets.append(timeout)
        return await original(coro, timeout)

    class Empty(Good):
        async def history(self, a, limit=50, cursor=None):
            assert limit == 1
            return {"items": []}

    monkeypatch.setattr(tier1, "get_adapter", lambda n: Empty())
    monkeypatch.setattr("app.intel.trace.trace", fake_trace)
    monkeypatch.setattr(asyncio, "wait_for", timed)
    results = []
    asyncio.run(tier1.check("ethereum", "x", results))
    assert budgets == [60, 150, 60]
    assert results[1]["ok"] is False and results[2]["ok"] is False
