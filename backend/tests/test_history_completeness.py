"""S2.16.02 historical data completeness calculator. TEST FIXTURE adapters; no provider is called."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from app.chains.base import SourceUnavailable
from app.intel import history_completeness as c
from app.main import app


class Stub:
    def __init__(self, pages, total=None, balance_error=None, fail_on=None):
        self.pages, self.total, self.balance_error, self.fail_on = pages, total, balance_error, fail_on

    def validate(self, a):
        return a

    async def balance(self, a):
        if self.balance_error:
            raise self.balance_error
        return {"balance": "0", **({"transaction_count": self.total} if self.total is not None else {})}

    async def history(self, a, limit=50, cursor=None):
        i = int(cursor or 0)
        if self.fail_on == i:
            raise SourceUnavailable("provider down")
        items = [{"tx_hash": h, "timestamp": f"2026-01-{i + 1:02d}T00:00:00Z"} for h in self.pages[i]]
        return {"items": items, "next_cursor": str(i + 1) if i + 1 < len(self.pages) else None}



@pytest.mark.parametrize("stub,status,percent", [
    (Stub([["a", "b"], ["c"]], total=3), "COMPLETE", 100.0),
    (Stub([["a", "b"], ["c"], ["d"]], total=10), "PARTIAL", 30.0),
    (Stub([["a"], ["b"]], total=None), "COMPLETE", None),
    (Stub([["a"], ["b"], ["c"]], total=None), "UNVERIFIED", None),
    (Stub([["a", "b", "c"]], total=2), "INCONSISTENT", 100.0),
])
def test_status_and_percentage(monkeypatch, stub, status, percent):
    monkeypatch.setattr(c, "get_adapter", lambda n: stub)
    r = asyncio.run(c.calculate("bitcoin", "tb1-x", pages=2 if status in ("PARTIAL", "UNVERIFIED") else 5))
    assert (r["status"], r["percent_read"]) == (status, percent)


def test_reported_total_failure_and_history_error_are_stated(monkeypatch):
    stub = Stub([["a"], ["b"]], balance_error=SourceUnavailable("balance down"), fail_on=1)
    monkeypatch.setattr(c, "get_adapter", lambda n: stub)
    r = asyncio.run(c.calculate("bitcoin", "tb1-x"))
    assert r["provider_reported_transactions"] is None and "balance down" in r["provider_total_note"]
    assert r["history_error"] == "provider down" and r["status"] == "UNVERIFIED" and r["transactions_read"] == 1
    assert r["earliest_transfer_seen"] == "2026-01-01T00:00:00Z"


def test_route_meters_and_validates(monkeypatch):
    calls = []
    monkeypatch.setattr(c, "reserve_search", lambda user, metric: "res")
    monkeypatch.setattr(c, "finish_search", lambda res, ok: calls.append(ok))
    monkeypatch.setattr(c, "get_adapter", lambda n: Stub([["a"]], total=1))
    r = TestClient(app).get("/api/v1/intel/completeness/bitcoin/tb1-x")
    assert r.status_code == 200 and r.json()["status"] == "COMPLETE" and calls == [True]
    assert TestClient(app).get("/api/v1/intel/completeness/nope/tb1-x").status_code == 404
