"""S6.19.02 missed-transfer reconciliation. All chain data is TEST FIXTURE data."""
from fastapi.testclient import TestClient

from app.chains.base import ChainAdapter, now_iso, transfer
from app.intel import monitoring
from test_monitoring import INV, INV2, W, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from app.main import app


class PagedChain(ChainAdapter):
    """Newest first, one transfer per page, so a small catch-up budget leaves a gap."""
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "test data"}]
    rows: list = []

    def validate(self, a):
        return a

    async def history(self, address, limit=50, cursor=None):
        i = int(cursor or 0)
        h, f, t, a = PagedChain.rows[i]
        item = transfer("bitcoin", h, from_address=f, to_address=t, amount=a, asset="BTC", kind="native",
                        timestamp=now_iso(), source="TEST FIXTURE", address=address)
        nxt = str(i + 1) if i + 1 < len(PagedChain.rows) else None
        return self.history_result(address, [item], next_cursor=nxt, complete=nxt is None)


def _gap(monkeypatch):
    monkeypatch.setattr(monitoring, "get_adapter", lambda n: PagedChain())
    as_user(INV)
    client = TestClient(app)
    wid = watch(client)
    client.put(f"/api/v1/monitoring/rules/{wid}", json={"alert_activity": True})
    PagedChain.rows = [("base", "tb1-old-peer", W, "1")]
    client.post("/api/v1/monitoring/run")                       # baseline
    PagedChain.rows = [(f"new{i}", f"tb1-peer-{i}", W, "1") for i in range(4)] + [("base", "tb1-old-peer", W, "1")]
    monkeypatch.setenv("AMLPRO_MONITOR_CATCHUP_PAGES", "1")
    client.post("/api/v1/monitoring/run")                       # only one page read: gap
    gaps = [a for a in alerts(client) if a["alert_type"] == "coverage_gap"]
    assert len(gaps) == 1 and gaps[0]["status"] == "open"
    return client, wid


def test_reconcile_reads_the_missed_window_and_resolves_the_gap(monkeypatch):
    client, wid = _gap(monkeypatch)
    r = client.post(f"/api/v1/monitoring/watches/{wid}/reconcile")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["window_closed"] is True and body["coverage_gaps_resolved"] == 1 and body["pages_read"] == 5
    every = alerts(client)
    assert [a["status"] for a in every if a["alert_type"] == "coverage_gap"] == ["resolved"]
    # Missed transfers went through the normal rules (new counterparties).
    # The gap run saw only new0; reconciliation found new1..new3 and they went through the normal rules.
    assert {a["tx_hash"] for a in every if a["alert_type"] == "activity"} == {"new0", "new1", "new2", "new3"}
    assert {a["tx_hash"] for a in every if a["alert_type"] == "new_counterparty"} == {"new0", "new1", "new2", "new3"}


def test_reconcile_keeps_the_gap_open_when_the_window_still_cannot_be_read(monkeypatch):
    client, wid = _gap(monkeypatch)
    monkeypatch.setattr(monitoring, "RECONCILE_PAGES", 2)
    body = client.post(f"/api/v1/monitoring/watches/{wid}/reconcile").json()
    assert body["window_closed"] is False and body["coverage_gaps_resolved"] == 0 and body["note"]
    assert [a["status"] for a in alerts(client) if a["alert_type"] == "coverage_gap"] == ["open"]


def test_only_the_owner_can_reconcile(monkeypatch):
    client, wid = _gap(monkeypatch)
    as_user(INV2)
    assert TestClient(app).post(f"/api/v1/monitoring/watches/{wid}/reconcile").status_code == 404
