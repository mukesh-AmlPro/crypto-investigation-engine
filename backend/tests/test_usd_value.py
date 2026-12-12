"""USD value at transaction time (DefiLlama). TEST FIXTURE data; the network is never contacted."""
import pytest
from fastapi.testclient import TestClient

from app.chains.base import ChainError
from app.intel import usd_value
from app.main import app

TX = {"tx_hash": "0xabc", "timestamp": "2023-03-13T08:50:59+00:00", "transfers": [
    {"from_address": "0x1", "to_address": "0x2", "asset": "ETH", "amount": "2", "contract": None, "kind": None},
    {"from_address": "0x2", "to_address": "0x3", "asset": "DAI", "amount": "8877507.35", "contract": "0x6b17", "kind": "token"},
    {"from_address": "0x3", "to_address": "0x4", "asset": "WEIRD", "amount": "5", "contract": "0xdead", "kind": "token"},
    {"from_address": "0x3", "to_address": "0x4", "asset": "NFT", "amount": "1", "contract": "0xnft", "kind": "nft"},
]}


class Fake:
    symbol = "ETH"

    async def transaction(self, h):
        return TX


def test_keys_values_and_unpriced_assets():
    assert usd_value.coin_key("ethereum", TX["transfers"][0], "ETH") == "coingecko:ethereum"
    assert usd_value.coin_key("ethereum", TX["transfers"][1], "ETH") == "ethereum:0x6b17"
    assert usd_value.coin_key("ethereum", TX["transfers"][3], "ETH") is None  # NFTs are never priced
    prices = {"coingecko:ethereum": {"price": 1600.5, "timestamp": 1678697400, "confidence": 0.99},
              "ethereum:0x6b17": {"price": 1.0, "timestamp": 1678697400, "confidence": 0.99}}
    out = usd_value.apply_prices("ethereum", TX, prices, "ETH")
    assert [r["usd_value"] for r in out["rows"]] == ["3201.00", "8877507.35", None, None]
    assert out["total_usd"] == "8880708.35" and out["priced"] == 2 and out["not_priced"] == ["NFT", "WEIRD"]
    assert out["total_is_partial"] is True
    assert out["rows"][0]["price_time"] == "2023-03-13T08:50:00Z" and out["rows"][0]["confidence"] == 0.99


def test_endpoint_uses_the_transaction_time(monkeypatch):
    seen = {}

    async def fake_fetch(keys, when, client=None):
        seen.update(keys=keys, when=when)
        return {"coingecko:ethereum": {"price": 1600.0, "timestamp": when}}
    monkeypatch.setattr(usd_value, "get_adapter", lambda n: Fake())
    monkeypatch.setattr(usd_value, "fetch_prices", fake_fetch)
    d = TestClient(app).get("/api/v1/intel/usd/tx/ethereum/0xabcdef12").json()
    assert seen["when"] == 1678697459 and "coingecko:ethereum" in seen["keys"]
    assert d["total_usd"] == "3200.00" and d["source"]["name"] == "DefiLlama coins API" and "Estimated" in d["note"]
    assert d["source"]["terms"] == "https://enterprise.defillama.com/terms"


def test_price_outage_is_reported_not_hidden(monkeypatch):
    async def down(keys, when, client=None):
        raise ChainError("DefiLlama prices unavailable (ConnectError)")
    monkeypatch.setattr(usd_value, "get_adapter", lambda n: Fake())
    monkeypatch.setattr(usd_value, "fetch_prices", down)
    d = TestClient(app).get("/api/v1/intel/usd/tx/ethereum/0xabcdef12").json()
    assert d["total_usd"] is None and "unavailable" in d["error"] and d["priced"] == 0


def test_prices_request_is_bounded(monkeypatch):
    import asyncio

    import httpx
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"coins": {"coingecko:bitcoin": {"price": 1}}})
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    keys = [f"ethereum:0x{i:040x}" for i in range(60)]
    asyncio.run(usd_value.fetch_prices(keys, 1700000000, client))
    assert calls[0].startswith("https://coins.llama.fi/prices/historical/1700000000/") and calls[0].count("ethereum:") == 40
    assert "searchWidth=6h" in calls[0]



def test_naive_transaction_timestamp_is_interpreted_as_utc():
    assert usd_value._unix("2023-03-13T08:50:59") == 1678697459


def test_quote_freshness_boundary_and_missing_quote_metadata():
    tx = {"timestamp": "2023-03-13T08:50:59Z", "transfers": [
        {"asset": "ETH", "amount": "1", "kind": None},
        {"asset": "DAI", "amount": "1", "contract": "0x6b17", "kind": "token"},
        {"asset": "STALE", "amount": "1", "contract": "0xbeef", "kind": "token"},
        {"asset": "NO_TIME", "amount": "1", "contract": "0xcafe", "kind": "token"},
    ]}
    when = usd_value._unix(tx["timestamp"])
    prices = {
        "coingecko:ethereum": {"price": 2, "timestamp": when + usd_value.MAX_PRICE_DELTA_SECONDS},
        "ethereum:0x6b17": {"price": 1, "timestamp": when - usd_value.MAX_PRICE_DELTA_SECONDS - 1},
        "ethereum:0xbeef": {"price": 0, "timestamp": when},
        "ethereum:0xcafe": {"price": 5},
    }
    out = usd_value.apply_prices("ethereum", tx, prices, "ETH")
    assert out["rows"][0]["usd_value"] == "2.00"
    assert out["rows"][0]["price_time_delta_seconds"] == usd_value.MAX_PRICE_DELTA_SECONDS
    assert out["rows"][1]["price_unavailable_reason"] == "price_outside_search_window"
    assert out["rows"][2]["price_unavailable_reason"] == "invalid_price_quote"
    assert out["rows"][3]["price_unavailable_reason"] == "invalid_price_quote"
    assert out["priced"] == 1 and out["total_usd"] == "2.00" and out["total_is_partial"] is True


@pytest.mark.parametrize("quote", [
    {"price": "NaN", "timestamp": 1678697459},
    {"price": "Infinity", "timestamp": 1678697459},
    {"price": -1, "timestamp": 1678697459},
    {"price": 1, "timestamp": None},
])
def test_invalid_quote_is_unpriced_without_raising(quote):
    tx = {"timestamp": "2023-03-13T08:50:59Z", "transfers": [
        {"asset": "ETH", "amount": "1", "kind": None}
    ]}
    out = usd_value.apply_prices("ethereum", tx, {"coingecko:ethereum": quote}, "ETH")
    assert out["priced"] == 0 and out["total_usd"] is None
    assert out["rows"][0]["usd_value"] is None
    assert out["rows"][0]["price_unavailable_reason"] == "invalid_price_quote"



def test_invalid_provider_confidence_is_not_exposed():
    tx = {"timestamp": "2023-03-13T08:50:59Z", "transfers": [
        {"asset": "ETH", "amount": "1", "kind": None}
    ]}
    quote = {"price": 1, "timestamp": 1678697459, "confidence": "NaN"}
    out = usd_value.apply_prices("ethereum", tx, {"coingecko:ethereum": quote}, "ETH")
    assert out["priced"] == 1
    assert out["rows"][0]["confidence"] is None
