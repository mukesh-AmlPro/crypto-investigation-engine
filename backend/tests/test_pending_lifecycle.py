"""Phase B A16: pending Bitcoin transaction snapshot and lifecycle phases (Esplora fixtures, TEST DATA).

Fixtures follow the response shapes documented in Blockstream's Esplora API.md: /address/:a/txs/mempool,
/tx/:txid/status, /tx/:txid, /tx/:txid/outspend/:vout and /blocks/tip/height.
"""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains import base
from app.chains.registry import get_adapter
from app.db import connect
from app.main import app

ADDR = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
TX = "ab" * 32
PREV = "cd" * 32
OTHER = "ef" * 32
PENDING_TX = {"txid": TX, "fee": 700, "status": {"confirmed": False},
              "vin": [{"txid": PREV, "vout": 1, "is_coinbase": False,
                       "prevout": {"scriptpubkey_address": "1SenderXX", "value": 50_000}}],
              "vout": [{"scriptpubkey_address": ADDR, "value": 40_000}, {"scriptpubkey_address": "1SenderXX", "value": 9_300}]}
ADMIN = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}


class Status:
    def __init__(self, code):
        self.code = code


@pytest.fixture()
def esplora(monkeypatch):
    """Route Esplora URLs (longest matching suffix wins) to fixture payloads; record calls."""
    calls = []

    def install(routes: dict):
        def handler(request: httpx.Request):
            path = request.url.path
            calls.append(path)
            for suffix in sorted(routes, key=len, reverse=True):
                if path.endswith(suffix):
                    payload = routes[suffix]
                    if isinstance(payload, Status):
                        return httpx.Response(payload.code, json={})
                    return httpx.Response(200, json=payload)
            return httpx.Response(404, json={"error": "no fixture"})
        monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
        monkeypatch.setattr(base, "RETRY_DELAY_SCALE", 0)
        monkeypatch.setattr(base, "_BREAKER", {})
        base.CACHE.items.clear()
        return calls
    yield install
    base.CACHE.items.clear()


def lifecycle(txid=TX, inputs=None):
    return asyncio.run(get_adapter("bitcoin").tx_lifecycle(txid, inputs))


def test_pending_snapshot_lists_unconfirmed_transactions_with_their_inputs(esplora):
    esplora({f"/address/{ADDR}/txs/mempool": [PENDING_TX]})
    out = asyncio.run(get_adapter("bitcoin").pending(ADDR))
    assert out["phase"] == "UNCONFIRMED" and out["transaction_count"] == 1 and out["complete"] is True
    tx = out["transactions"][0]
    assert tx["inputs"] == [f"{PREV}:1"] and tx["fee"] == "0.000007"
    assert tx["transfers"][0]["status"] == "pending" and tx["transfers"][0]["amount"] == "0.0004"
    assert any("not a real-time feed" in x for x in out["limitations"])


def test_confirmed_phase_reports_block_and_confirmations(esplora):
    esplora({f"/tx/{TX}/status": {"confirmed": True, "block_height": 870_000, "block_hash": "00" * 32},
             "/blocks/tip/height": 870_005})
    out = lifecycle()
    assert (out["phase"], out["block_height"], out["confirmations"]) == ("CONFIRMED", 870_000, 6)


def test_unconfirmed_phase_returns_inputs_to_watch(esplora):
    esplora({f"/tx/{TX}/status": {"confirmed": False}, f"/tx/{TX}": PENDING_TX})
    out = lifecycle()
    assert out["phase"] == "UNCONFIRMED" and out["inputs"] == [f"{PREV}:1"]


def test_evicted_transaction_is_replaced_when_a_watched_input_is_spent_elsewhere(esplora):
    esplora({f"/tx/{TX}/status": Status(404),
             f"/tx/{PREV}/outspend/1": {"spent": True, "txid": OTHER, "vin": 0,
                                       "status": {"confirmed": True, "block_height": 870_001}}})
    out = lifecycle(inputs=[f"{PREV}:1"])
    assert out["phase"] == "REPLACED" and out["conflicting_input"] == f"{PREV}:1"
    assert out["replacement"] == {"txid": OTHER, "confirmed": True, "block_height": 870_001}
    assert "does not say who sent the replacement" in out["note"]


def test_unknown_transaction_without_conflict_is_not_found_not_replaced(esplora):
    esplora({f"/tx/{TX}/status": Status(404), f"/tx/{PREV}/outspend/1": {"spent": False}})
    assert lifecycle(inputs=[f"{PREV}:1"])["phase"] == "NOT_FOUND"
    out = lifecycle()
    assert out["phase"] == "NOT_FOUND" and "Provide the inputs" in out["note"]


def test_input_still_spent_by_the_same_transaction_is_not_a_replacement(esplora):
    esplora({f"/tx/{TX}/status": Status(404), f"/tx/{PREV}/outspend/1": {"spent": True, "txid": TX}})
    assert lifecycle(inputs=[f"{PREV}:1"])["phase"] == "NOT_FOUND"


@pytest.mark.parametrize("code", [429, 503])
def test_provider_failure_is_unavailable_and_claims_no_phase(esplora, code):
    esplora({f"/tx/{TX}/status": Status(code)})
    out = lifecycle()
    assert out["phase"] == "UNAVAILABLE" and "no phase is claimed" in out["note"]


def test_malformed_txid_and_inputs_are_rejected(esplora):
    esplora({})
    with pytest.raises(ValueError):
        lifecycle(txid="zz" * 32)
    with pytest.raises(ValueError):
        lifecycle(inputs=["not-an-outpoint"])


@pytest.fixture()
def admin_client():
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: ADMIN
    try:
        yield TestClient(app)
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous


def usage(metric):
    with connect() as db:
        return [r[0] for r in db.execute("SELECT status FROM search_usage WHERE user_id='admin-1' AND metric=?", (metric,))]


def test_routes_meter_searches_and_release_unavailable_checks(esplora, admin_client):
    esplora({f"/address/{ADDR}/txs/mempool": [PENDING_TX], f"/tx/{TX}/status": Status(503)})
    snapshot = admin_client.get(f"/api/v1/intel/pending/bitcoin/{ADDR}")
    assert snapshot.status_code == 200 and snapshot.json()["transaction_count"] == 1
    assert usage("wallet_searches")[-1] == "consumed"
    checked = admin_client.get(f"/api/v1/intel/tx-lifecycle/bitcoin/{TX}", params={"inputs": f"{PREV}:1"})
    assert checked.status_code == 200 and checked.json()["phase"] == "UNAVAILABLE"
    assert usage("transaction_searches")[-1] == "released"


def test_routes_refuse_unsupported_networks_and_bad_input(esplora, admin_client):
    esplora({})
    unsupported = admin_client.get(f"/api/v1/intel/tx-lifecycle/ethereum/{TX}")
    assert unsupported.status_code == 501 and unsupported.json()["detail"]["code"] == "not_supported"
    assert admin_client.get(f"/api/v1/intel/tx-lifecycle/bitcoin/{TX}", params={"inputs": "bad"}).status_code == 422
    too_many = ",".join(f"{PREV}:{i}" for i in range(11))
    assert admin_client.get(f"/api/v1/intel/tx-lifecycle/bitcoin/{TX}", params={"inputs": too_many}).status_code == 422
    assert admin_client.get(f"/api/v1/intel/pending/ethereum/0x{'11' * 20}").status_code == 501
