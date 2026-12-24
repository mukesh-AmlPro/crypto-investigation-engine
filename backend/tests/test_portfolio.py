"""S4.14.01: one address on every EVM network. TEST FIXTURE answers."""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.chains.base import SourceUnavailable
from app.chains.registry import get_adapter
from app.intel import portfolio
from app.main import app

A = "0x" + "a" * 40
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"


def fake(network, family="EVM", **answers):
    async def rpc(method, params, cache=True):
        value = answers.get(method if method != "eth_call" else params[0]["to"].lower(), "0x0")
        if value is None:
            raise SourceUnavailable("TEST FIXTURE down")
        return value
    real = get_adapter("ethereum")
    return SimpleNamespace(id=network, name=network.title(), symbol="ETH", family=family, rpc=rpc, validate=real.validate)


@pytest.fixture
def chain(monkeypatch):
    nets = {}
    monkeypatch.setattr(portfolio, "ORDER", nets)
    monkeypatch.setattr(portfolio, "get_adapter", lambda n: nets[n])

    async def prices(keys, when):
        return {"coingecko:ethereum": {"price": 2000}, f"ethereum:{USDC}": {"price": 1}}
    monkeypatch.setattr(portfolio.usd_value, "fetch_prices", prices)
    return nets


def test_used_empty_and_unknown_are_kept_apart(chain):
    chain["ethereum"] = fake("ethereum", eth_getBalance=hex(10 ** 18), eth_getTransactionCount="0x5", **{USDC: hex(3_000_000)})
    chain["optimism"] = fake("optimism")
    chain["arbitrum-one"] = fake("arbitrum-one", eth_getBalance=None)
    chain["scroll"] = fake("scroll", eth_getBalance=None, eth_getTransactionCount="0x2")
    chain["bitcoin"] = fake("bitcoin", family="UTXO")
    r = asyncio.run(portfolio.build("0x" + "A" * 40))
    rows = {n["network"]: n for n in r["networks"]}
    assert r["networks_checked"] == 4 and r["counts"] == {"used": 2, "empty": 1, "unknown": 1}
    assert [r["networks"][0]["network"], r["networks"][-1]["network"]] == ["ethereum", "optimism"]
    assert rows["ethereum"]["usd_value"] == "2003.00" == r["total_usd"] and r["total_is_partial"]
    assert rows["arbitrum-one"]["state"] == "unknown" and rows["arbitrum-one"]["missing"] == ["ETH balance"]
    assert rows["scroll"]["state"] == "used" and rows["scroll"]["usd_value"] is None


def test_contracts_and_delegated_wallets_count_as_used(chain):
    chain["ethereum"] = fake("ethereum", eth_getCode="0x6001")
    chain["optimism"] = fake("optimism", eth_getCode="0xef0100" + "1" * 40)
    r = asyncio.run(portfolio.build(A))
    assert {n["kind"] for n in r["networks"]} == {"contract", "delegated wallet"} and r["counts"]["used"] == 2 and r["total_usd"] is None


def test_prices_that_do_not_come_leave_a_partial_value(chain, monkeypatch):
    async def down(keys, when):
        raise SourceUnavailable("TEST FIXTURE prices down")
    monkeypatch.setattr(portfolio.usd_value, "fetch_prices", down)
    chain["ethereum"] = fake("ethereum", eth_getBalance="0x1")
    r = asyncio.run(portfolio.build(A))
    assert r["total_usd"] is None and r["total_is_partial"] and r["unpriced"] == 1 and "down" in r["prices"]["error"]


def test_the_search_is_returned_when_nothing_answered(chain, monkeypatch):
    kept = []
    monkeypatch.setattr(portfolio, "reserve_search", lambda user, kind: kind)
    monkeypatch.setattr(portfolio, "finish_search", lambda reservation, ok: kept.append(ok))
    client = TestClient(app)  # conftest signs the request in
    dead = {"eth_getBalance": None, "eth_getTransactionCount": None, "eth_getCode": None}
    chain["scroll"] = fake("scroll", **dead)
    assert client.get(f"/api/v1/intel/portfolio/{A}").json()["counts"]["unknown"] == 1
    chain["scroll"] = fake("scroll")
    assert client.get(f"/api/v1/intel/portfolio/{A}").status_code == 200
    assert client.get("/api/v1/intel/portfolio/" + "z" * 42).status_code == 422
    assert kept == [False, True, False]


def test_registry_decimals_cover_every_token_read():
    from app.intel.asset_registry import issuer_asset_records
    assert {r["symbol"] for r in issuer_asset_records()} == set(portfolio.DECIMALS)
