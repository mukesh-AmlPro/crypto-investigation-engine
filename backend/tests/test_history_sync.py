"""S2.12.01 incremental transaction synchronisation. TEST FIXTURE adapters; no provider is called."""
import asyncio
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.intel import history_sync as hs
from app.main import app


class Chain:
    """Newest first, `size` transfers per page; `rows` can grow between syncs."""
    def __init__(self, rows, size=2):
        self.rows, self.size, self.calls = rows, size, 0

    def validate(self, a):
        return a

    async def history(self, a, limit=50, cursor=None):
        self.calls += 1
        i = int(cursor or 0)
        chunk = self.rows[i:i + self.size]
        items = [{"tx_hash": h, "kind": "native", "direction": "in", "amount": "1", "timestamp": "2026-01-01T00:00:00+00:00"} for h in chunk]
        nxt = str(i + self.size) if i + self.size < len(self.rows) else None
        return {"items": items, "next_cursor": nxt}


def test_first_sync_reads_one_page_then_only_new_transfers_are_fetched(monkeypatch):
    chain = Chain(["c", "b", "a"], size=3)
    monkeypatch.setattr(hs, "get_adapter", lambda n: chain)
    first = asyncio.run(hs.sync("bitcoin", "tb1-x"))
    assert (first["mode"], first["new_transfers"], first["history_complete"]) == ("full", 3, True)
    chain.rows = ["e", "d", "c", "b", "a"]
    chain.size = 2
    chain.calls = 0
    second = asyncio.run(hs.sync("bitcoin", "tb1-x"))
    assert second["mode"] == "incremental" and second["new_transfers"] == 2 and second["pages_fetched"] == 2
    assert [t["tx_hash"] for t in second["items"]] == ["e", "d", "c", "b", "a"] and second["reused_transfers"] == 3
    third = asyncio.run(hs.sync("bitcoin", "tb1-x"))
    assert third["new_transfers"] == 0 and third["pages_fetched"] == 1 and third["stored_transfers"] == 5


def test_a_gap_replaces_the_copy_instead_of_joining_it(monkeypatch):
    chain = Chain(["b", "a"], size=2)
    monkeypatch.setattr(hs, "get_adapter", lambda n: chain)
    asyncio.run(hs.sync("bitcoin", "tb1-gap"))
    chain.rows = [f"n{i}" for i in range(20)] + ["b", "a"]      # more new transfers than five pages hold
    r = asyncio.run(hs.sync("bitcoin", "tb1-gap"))
    assert r["mode"] == "replaced_after_gap" and r["history_complete"] is False
    assert "a" not in [t["tx_hash"] for t in r["items"]] and r["pages_fetched"] == hs.MAX_NEW_PAGES


def test_an_expired_copy_is_refreshed_in_full(monkeypatch):
    chain = Chain(["b", "a"], size=2)
    monkeypatch.setattr(hs, "get_adapter", lambda n: chain)
    asyncio.run(hs.sync("bitcoin", "tb1-old"))
    later = datetime.now(timezone.utc) + timedelta(days=hs.retention_days() + 1)
    assert asyncio.run(hs.sync("bitcoin", "tb1-old", now=later))["mode"] == "full"


def test_route_omits_items_by_default_and_meters(monkeypatch):
    calls = []
    monkeypatch.setattr(hs, "reserve_search", lambda user, metric: "r")
    monkeypatch.setattr(hs, "finish_search", lambda r, ok: calls.append(ok))
    monkeypatch.setattr(hs, "get_adapter", lambda n: Chain(["a"]))
    body = TestClient(app).get("/api/v1/intel/history-sync/bitcoin/tb1-route").json()
    assert "items" not in body and body["stored_transfers"] == 1 and calls == [True]
    assert "items" in TestClient(app).get("/api/v1/intel/history-sync/bitcoin/tb1-route?include_items=true").json()
