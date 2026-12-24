"""S4.10.01: replacement and cancellation checks (TEST DATA fixtures in node, Blockscout and Esplora shapes)."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains import base
from app.intel.tx_replacement import ELSEWHERE
from app.main import app

ADMIN = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
SENDER, PAYEE, THIEF = "0x" + "11" * 20, "0x" + "22" * 20, "0x" + "33" * 20
OLD, NEW = "0x" + "aa" * 32, "0x" + "bb" * 32


def node_tx(h=OLD, to=PAYEE, value=10**18, data="0x", price=10, nonce=5, frm=SENDER, block=None):
    return {"hash": h, "from": frm, "to": to, "value": hex(value), "input": data, "gasPrice": hex(price), "gas": hex(21000),
            "nonce": hex(nonce), "blockNumber": block}


@pytest.fixture()
def world(monkeypatch):
    """world.nodes: hash -> tx; world.explorer: list of mined rows; world.count; world.down: set of parts that fail."""
    class World:
        nodes, explorer, count, down, esplora = {}, [], 6, set(), {}
    state = World()
    state.nodes, state.explorer, state.down, state.esplora = {}, [], set(), {}

    def handler(request: httpx.Request):
        if request.method == "POST":
            body = json.loads(request.content)
            if "node" in state.down:
                return httpx.Response(503, json={})
            result = {"eth_getTransactionByHash": lambda: state.nodes.get(body["params"][0]),
                      "eth_getTransactionCount": lambda: hex(state.count),
                      "eth_getTransactionReceipt": lambda: None}.get(body["method"], lambda: None)()
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})
        path = request.url.path
        for suffix in sorted(state.esplora, key=len, reverse=True):
            if path.endswith(suffix):
                return httpx.Response(200, json=state.esplora[suffix])
        if "/addresses/" in path or "module=account" in str(request.url):
            if "explorer" in state.down:
                return httpx.Response(503, json={})
            return httpx.Response(200, json={"items": state.explorer, "next_page_params": None, "status": "1",
                                             "result": state.explorer})
        return httpx.Response(404, json={})

    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(handler))
    monkeypatch.setattr(base, "RETRY_DELAY_SCALE", 0)
    monkeypatch.setattr(base, "_BREAKER", {})
    base.CACHE.items.clear()
    app.dependency_overrides[get_current_user] = lambda: dict(ADMIN)
    with TestClient(app) as client:
        state.client = client
        yield state
    app.dependency_overrides.clear()
    base.CACHE.items.clear()


def mined(world, **kw):
    base.CACHE.items.clear()
    tx = node_tx(NEW, block="0x10", **kw)
    world.nodes[NEW] = tx
    world.explorer = [{"hash": NEW, "from": {"hash": tx["from"]}, "to": {"hash": tx["to"]}, "nonce": int(tx["nonce"], 16),
                       "value": str(int(tx["value"], 16)), "raw_input": tx["input"]}]


def check(world, network="ethereum", tx=OLD, **params):
    r = world.client.get(f"/api/v1/intel/tx-replacement/{network}/{tx}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def seen_pending(world, **kw):
    """The investigator looked the transaction up while it was pending; later the nodes forget it."""
    world.nodes[OLD] = node_tx(**kw)
    assert world.client.get(f"/api/v1/intel/tx/ethereum/{OLD}").status_code == 200
    del world.nodes[OLD]
    base.CACHE.items.clear()


@pytest.mark.parametrize("change,outcome", [
    ({"price": 30}, "SPEED_UP"),
    ({"to": SENDER, "value": 0, "price": 30}, "CANCELLED"),
    ({"to": THIEF, "price": 30}, "DIFFERENT"),
    ({"data": "0x12345678", "price": 30}, "DIFFERENT"),
])
def test_recorded_original_classifies_the_mined_transaction(world, change, outcome):
    seen_pending(world)
    mined(world, **change)
    out = check(world)
    assert out["outcome"] == outcome and out["mined"]["tx_hash"] == NEW
    assert out["sender"] == SENDER and out["nonce"] == 5 and out["differences"]
    assert any(h["what"] == "Seen unconfirmed" for h in out["history"])
    assert (ELSEWHERE in out["warnings"]) is (outcome == "CANCELLED" or change.get("to") == THIEF)


def test_given_sender_and_nonce_without_the_original_claims_no_kind(world):
    mined(world, to=THIEF)
    out = check(world, sender=SENDER, nonce=5, expect_to=PAYEE)
    assert out["outcome"] == "NONCE_TAKEN" and "you gave" in out["basis"] and out["warnings"] == [ELSEWHERE]
    assert out["history_note"].startswith("AMLPro has no earlier record")
    mined(world, to=SENDER, value=0)
    assert check(world, sender=SENDER, nonce=5)["outcome"] == "CANCELLED"


def test_other_nonce_or_sender_is_never_called_a_replacement(world):
    mined(world, nonce=4)
    assert check(world, sender=SENDER, nonce=5)["outcome"] == "NONCE_USED"
    mined(world, frm=THIEF)
    assert check(world, sender=SENDER, nonce=5)["outcome"] == "NONCE_USED"
    world.count = 5
    out = check(world, sender=SENDER, nonce=5)
    assert out["outcome"] == "NOT_MINED" and "mined" not in out


def test_not_found_at_all_asks_for_sender_and_nonce(world):
    assert world.client.get(f"/api/v1/intel/tx/ethereum/{OLD}").status_code == 404
    out = check(world)
    assert out["outcome"] == "NEEDS_DETAILS" and "not proof" in out["notes"][-1]


def test_the_hash_itself_is_mined(world):
    world.nodes[OLD] = node_tx(block="0x10")
    assert check(world)["outcome"] == "MINED"


def test_provider_failure_claims_nothing(world):
    world.down = {"explorer"}
    assert check(world, sender=SENDER, nonce=5)["outcome"] == "UNAVAILABLE"
    world.down = {"node", "explorer"}
    base._BREAKER.clear()
    out = check(world, sender=SENDER, nonce=5)
    assert out["outcome"] == "UNAVAILABLE" and "mined" not in out


def test_bad_input_unsupported_network_and_sign_in(world):
    get = world.client.get
    assert get(f"/api/v1/intel/tx-replacement/ethereum/{OLD}", params={"sender": "<script>", "nonce": 1}).status_code == 422
    assert get(f"/api/v1/intel/tx-replacement/ethereum/{OLD}", params={"nonce": -1}).status_code == 422
    assert get("/api/v1/intel/tx-replacement/tron/" + "ab" * 32).status_code == 501
    app.dependency_overrides.clear()
    assert get(f"/api/v1/intel/tx-replacement/ethereum/{OLD}").status_code == 401


TX, PREV, OTHER = "ab" * 32, "cd" * 32, "ef" * 32
ME, PAYER, ELSE = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", "1PayerXX", "1ElsewhereXX"


def btc(txid, outputs, confirmed=False):
    return {"txid": txid, "fee": 700, "status": {"confirmed": confirmed},
            "vin": [{"txid": PREV, "vout": 1, "is_coinbase": False,
                     "prevout": {"scriptpubkey_address": PAYER, "value": 50_000}}],
            "vout": [{"scriptpubkey_address": a, "value": v} for a, v in outputs]}


@pytest.mark.parametrize("outputs,outcome,warned", [
    ([(ELSE, 40_000), (PAYER, 8_000)], "DIFFERENT", True),
    ([(PAYER, 48_000)], "CANCELLED", True),
    ([(ME, 40_000), (PAYER, 8_000)], "SPEED_UP", False),
])
def test_bitcoin_replacement_compares_the_recorded_outputs(world, outputs, outcome, warned):
    world.esplora = {f"/tx/{TX}/status": {"confirmed": False}, f"/tx/{TX}": btc(TX, [(ME, 40_000), (PAYER, 9_300)])}
    assert world.client.get(f"/api/v1/intel/tx/bitcoin/{TX}").status_code == 200
    base.CACHE.items.clear()
    world.esplora = {f"/tx/{PREV}/outspend/1": {"spent": True, "txid": OTHER, "status": {"confirmed": True, "block_height": 9}},
                     f"/tx/{OTHER}": btc(OTHER, outputs, confirmed=True)}
    out = check(world, "bitcoin", TX, expect_to=ME)
    assert out["phase"] == "REPLACED" and out["replacement"]["txid"] == OTHER
    assert out["comparison"]["outcome"] == outcome and (ELSEWHERE in out["comparison"]["warnings"]) is warned
    same = world.client.get(f"/api/v1/intel/tx-lifecycle/bitcoin/{TX}", params={"expect_to": ME}).json()
    assert same["comparison"]["outcome"] == outcome


def test_bitcoin_without_an_observation_stays_unknown(world):
    out = check(world, "bitcoin", TX)
    assert out["phase"] == "NOT_FOUND" and "comparison" not in out
    world.esplora = {f"/tx/{PREV}/outspend/1": {"spent": True, "txid": OTHER, "status": {}},
                     f"/tx/{OTHER}": btc(OTHER, [("<img src=x>", 1)])}
    out = check(world, "bitcoin", TX, inputs=f"{PREV}:1")
    assert out["comparison"]["outcome"] == "REPLACED" and out["comparison"]["warnings"] == []
    assert any("you gave" in n for n in out["comparison"]["notes"])


def test_bitcoin_status_answers_unconfirmed_for_unknown_ids(world):
    """Seen live on Blockstream and litecoinspace: /status is 200 for a transaction the provider does not hold."""
    world.esplora = {f"/tx/{TX}/status": {"confirmed": False},
                     f"/tx/{PREV}/outspend/1": {"spent": True, "txid": OTHER, "status": {}},
                     f"/tx/{OTHER}": btc(OTHER, [(ELSE, 1)])}
    assert check(world, "bitcoin", TX)["phase"] == "NOT_FOUND"
    assert check(world, "bitcoin", TX, inputs=f"{PREV}:1")["phase"] == "REPLACED"
