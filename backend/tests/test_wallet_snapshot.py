"""Balance and volume card: value now per asset, volume over the history read, and snapshot comparison (S2.15.04).
All provider answers are synthetic fixtures."""
import asyncio
import time
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.base import SourceUnavailable
from app.chains.evm import EVMChain
from app.chains.registry import get_adapter
from app.intel import usd_value, wallet_snapshot
from app.main import app

A = "0x" + "ab" * 20
OTHER = "0x" + "cd" * 20
TOKEN = "0x" + "11" * 20
FAKE = "0x" + "22" * 20
UNKNOWN = "0x" + "33" * 20


def run(coro):
    return asyncio.run(coro)


def quote(price, age=0, confidence=0.99):
    return {"price": price, "timestamp": int(time.time()) - age, "confidence": confidence}


@pytest.fixture
def chain(monkeypatch):
    """Ethereum with a fake balance, history and price source."""
    state = {"balance": {"balance": "2", "tokens": [], "source": "fixture", "retrieved_at": "2026-12-24T10:00:00Z"},
             "history": {"items": [], "complete_history": True, "next_cursor": None, "source": "fixture"},
             "prices": {"coingecko:ethereum": quote(1000)}, "asked": []}

    async def balance(self, address):
        if isinstance(state["balance"], Exception):
            raise state["balance"]
        return dict(state["balance"])

    async def history(self, address, limit=50, cursor=None):
        if isinstance(state["history"], Exception):
            raise state["history"]
        return dict(state["history"])

    async def prices(keys, when, client=None):
        assert when is None
        state["asked"].append(keys)
        if isinstance(state["prices"], Exception):
            raise state["prices"]
        return {k: state["prices"][k] for k in keys if k in state["prices"]}

    monkeypatch.setattr(EVMChain, "balance", balance)
    monkeypatch.setattr(EVMChain, "history", history)
    monkeypatch.setattr(usd_value, "fetch_prices", prices)
    return state


def build():
    return run(wallet_snapshot.build(get_adapter("ethereum"), A))


def token(asset, contract, balance, **extra):
    return {"asset": asset, "contract": contract, "balance": balance, **extra}


def test_normal_total_and_volume(chain):
    chain["balance"]["tokens"] = [token("ABC", TOKEN, "10.5")]
    chain["prices"][f"ethereum:{TOKEN}"] = quote("2.5")
    chain["history"]["items"] = [
        {"tx_hash": "0x1", "direction": "in", "asset": "ETH", "amount": "3", "from_address": OTHER, "to_address": A,
         "timestamp": "2026-01-01T00:00:00Z"},
        {"tx_hash": "0x2", "direction": "out", "asset": "ETH", "amount": "1.25", "from_address": A, "to_address": OTHER,
         "timestamp": "2026-02-01T00:00:00Z"}]
    out = build()
    assert out["total_usd"] == "2026.25" and not out["total_is_partial"] and out["missing"] == []
    assert out["prices"]["source"]["name"] == "DefiLlama coins API" and out["prices"]["retrieved_at"]
    v = out["volume"]
    assert v["rows"] == [{"asset": "ETH", "contract": None, "incoming": "3", "outgoing": "1.25", "in_count": 1, "out_count": 1}]
    assert (v["first_seen"], v["last_seen"], v["complete_history"]) == ("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z", True)
    assert not any("usd" in k for k in v["rows"][0])


def test_spam_and_fake_tokens_are_listed_apart_and_never_priced(chain):
    chain["balance"]["tokens"] = [token("USDТ", FAKE, "5000"), token("Visit reward.com", UNKNOWN, "1"),
                                  token("ETH", TOKEN, "9")]
    chain["prices"].update({f"ethereum:{c}": quote(1) for c in (FAKE, UNKNOWN, TOKEN)})
    chain["history"]["items"] = [{"tx_hash": "0x1", "direction": "in", "asset": "USDТ", "contract": FAKE, "kind": "token",
                                  "amount": "5000", "from_address": OTHER, "to_address": A}]
    out = build()
    assert len(out["spam"]) == 3 and all("usd_value" not in r for r in out["spam"])
    assert out["total_usd"] == "2000.00" and not out["total_is_partial"]
    assert chain["asked"] == [["coingecko:ethereum"]]
    assert out["volume"]["rows"] == [] and out["volume"]["spam_rows"][0]["contract"] == FAKE


@pytest.mark.parametrize("answer,reason", [(None, "price unavailable"), (dict(price=1, age=7 * 3600), "price too old"),
                                           (dict(price=1, confidence=0.2), "price source reports low confidence"),
                                           (dict(price=-1), "invalid price quote")])
def test_missing_or_unusable_price_is_not_zero(chain, answer, reason):
    chain["balance"]["tokens"] = [token("ABC", TOKEN, "10")]
    if answer:
        chain["prices"][f"ethereum:{TOKEN}"] = quote(**answer)
    out = build()
    row = out["assets"][1]
    assert row["usd_value"] is None and row["not_priced_reason"] == reason
    assert out["total_usd"] == "2000.00" and out["total_is_partial"] and "1 asset(s) not priced" in out["missing"]


def test_stale_price_is_marked(chain):
    chain["prices"]["coingecko:ethereum"] = quote(1000, age=2 * 3600)
    assert build()["assets"][0]["price_stale"] is True


def test_unknown_decimals_and_hostile_contract_are_never_priced(chain):
    chain["balance"]["tokens"] = [token("RAW", TOKEN, "1000000", decimals_known=False), token("BAD", "../../x?y=1", "1"),
                                  token("<img src=x onerror=1>" * 20, UNKNOWN, "NaN")]
    out = build()
    reasons = {r["asset"][:4]: r["not_priced_reason"] for r in out["assets"] if r["contract"]}
    assert reasons == {"RAW": "decimals unknown, amount is in base units", "BAD": "no price source for this asset",
                       "<img": "amount unknown"}
    assert max(len(r["asset"]) for r in out["assets"]) == 80
    assert chain["asked"] == [["coingecko:ethereum"]]


def test_partial_history_and_token_note(chain):
    chain["history"].update(complete_history=False, next_cursor=None)
    chain["balance"]["token_balances_note"] = "Token balances could not be retrieved."
    out = build()
    assert out["volume"]["complete_history"] is False
    assert out["total_is_partial"] and not out["tokens_complete"]


def test_provider_failures(chain):
    chain["balance"] = SourceUnavailable("node down")
    chain["history"] = SourceUnavailable("explorer down")
    out = build()
    assert out["assets"] == [] and out["total_usd"] is None and out["total_is_partial"]
    assert out["balance"]["error"] == "node down"
    assert out["volume"]["available"] is False and out["volume"]["error"] == "explorer down"


def test_price_source_failure(chain):
    chain["prices"] = SourceUnavailable("prices down")
    out = build()
    assert out["total_usd"] is None and out["assets"][0]["not_priced_reason"] == "price lookup failed"
    assert out["prices"]["error"] == "prices down" and out["assets"][0]["amount"] == "2"


def test_huge_numbers_keep_every_digit(chain):
    big = "123456789012345678901234567890123456789.000000000000000001"
    chain["balance"]["balance"] = big
    chain["history"]["items"] = [{"tx_hash": f"0x{n}", "direction": "in", "asset": "ETH", "amount": big,
                                  "from_address": OTHER, "to_address": A} for n in range(2)]
    out = build()
    assert out["assets"][0]["amount"] == big
    assert Decimal(out["volume"]["rows"][0]["incoming"]) == Decimal("246913578024691357802469135780246913578.000000000000000002")


def test_price_lookups_are_bounded(chain):
    chain["balance"]["tokens"] = [token("T", "0x" + f"{n:040x}", "1") for n in range(1, 260)]
    out = build()
    assert len(chain["asked"]) == wallet_snapshot.MAX_PRICE_BATCHES
    assert len(out["assets"]) == wallet_snapshot.MAX_ROWS and out["assets_omitted"] == 60
    assert not out["tokens_complete"] and out["total_is_partial"]
    assert out["missing"] == ["259 asset(s) not priced", "60 asset(s) not listed"]


USER = {}


@pytest.fixture
def client(make_user):
    USER.clear()
    USER.update(make_user("bv-user", "bv@example.test", "StrongPassword123!"))
    app.dependency_overrides[get_current_user] = lambda: USER
    yield TestClient(app)
    app.dependency_overrides.pop(get_current_user, None)


def save(client, snapshot):
    r = client.post("/api/v1/workspace/investigations", json={
        "title": "Balance snapshot", "network": snapshot["network"], "address": snapshot["address"], "snapshot": snapshot})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def consumed(client):
    from app.db import connect
    from app.entitlements import ensure_schema
    with connect() as db:
        ensure_schema(db)
        return db.execute("SELECT COUNT(*) FROM search_usage WHERE user_id=? AND status='consumed'", (USER["id"],)).fetchone()[0]


def test_route_save_and_compare_two_snapshots(chain, client):
    chain["balance"]["tokens"] = [token("GONE", TOKEN, "5")]
    before = consumed(client)
    first = client.get(f"/api/v1/intel/balance-volume/ethereum/{A}")
    assert first.status_code == 200 and consumed(client) == before + 1
    chain["balance"] = {"balance": "3.5", "tokens": [token("NEW", UNKNOWN, "7")]}
    second = client.get(f"/api/v1/intel/balance-volume/ethereum/{A}").json()
    one, two = save(client, first.json()), save(client, second)
    d = client.get(f"/api/v1/intel/balance-volume-compare?first={two}&second={one}").json()
    assert {r["asset"]: r["change"] for r in d["rows"]} == {"ETH": "+1.5", "GONE": "-5", "NEW": "+7"}
    assert d["first"]["id"] == one and consumed(client) == before + 2


def test_compare_says_unknown_and_refuses_other_records(chain, client):
    good = build()
    chain["balance"] = {"balance": "2", "tokens": [], "token_balances_note": "failed"}
    partial = build()
    partial["assets"] = good["assets"]
    good["assets"] = good["assets"] + [{"key": f"{TOKEN}|", "asset": "ABC", "contract": TOKEN, "amount": "1"}]
    rows = wallet_snapshot.compare({"id": "a", "snapshot": good, "snapshot_integrity": "intact"},
                                   {"id": "b", "snapshot": partial, "snapshot_integrity": "intact"})["rows"]
    assert rows[1]["after"] is None and rows[1]["change"] is None
    one = save(client, good)
    other = save(client, {**good, "address": OTHER})
    wrong = save(client, {"network": "ethereum", "address": A, "risk": {}})
    for second in (other, wrong):
        assert client.get(f"/api/v1/intel/balance-volume-compare?first={one}&second={second}").status_code == 422
    with pytest.raises(ValueError):
        wallet_snapshot.compare({"id": "a", "snapshot": good, "snapshot_integrity": "modified"},
                                {"id": "b", "snapshot": good, "snapshot_integrity": "intact"})
    assert client.get(f"/api/v1/intel/balance-volume-compare?first={one}&second=INV-missing").status_code == 404


def test_bad_network_releases_the_search(client):
    before = consumed(client)
    assert client.get(f"/api/v1/intel/balance-volume/nowhere/{A}").status_code == 404
    assert client.get("/api/v1/intel/balance-volume/ethereum/not-an-address").status_code == 422
    assert consumed(client) == before


def test_a_source_that_never_ends_gives_what_was_read_and_says_so(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app.intel import profile

    async def history(address, limit, cursor):
        if cursor:
            await asyncio.sleep(30)
        return {"items": [{"tx_hash": "a"}], "next_cursor": "next", "complete_history": False, "source": "TEST FIXTURE"}
    monkeypatch.setattr(profile, "HISTORY_SECONDS", 0.2)
    items, coverage = asyncio.run(profile.collect_history(SimpleNamespace(history=history, history_note=""), "x", 3))
    assert len(items) == 1 and coverage["complete_history"] is False and "took too long" in coverage["history_error"]
