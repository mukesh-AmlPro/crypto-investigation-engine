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


@pytest.mark.parametrize(("delta", "conf", "level", "reasons"), [
    (0, "0.99", "high", []),
    (3600, "0.9", "high", []),
    (-3601, "0.95", "medium", ["quote_more_than_1h_from_transaction"]),
    (10800, "0.95", "medium", ["quote_more_than_1h_from_transaction"]),
    (10801, "0.95", "low", ["quote_more_than_3h_from_transaction"]),
    (60, "0.89", "medium", ["source_confidence_below_0.9"]),
    (60, "0.69", "low", ["source_confidence_below_0.7"]),
    (60, None, "medium", ["source_confidence_missing"]),
    (7200, None, "medium", ["quote_more_than_1h_from_transaction", "source_confidence_missing"]),
])
def test_price_confidence_rule(delta, conf, level, reasons):
    from decimal import Decimal
    out = usd_value.price_confidence(delta, Decimal(conf) if conf is not None else None)
    assert out == {"level": level, "reasons": reasons}


def test_rows_and_summary_carry_price_confidence():
    when = usd_value._unix(TX["timestamp"])
    prices = {"coingecko:ethereum": {"price": 1600, "timestamp": when + 60, "confidence": 0.99},
              "ethereum:0x6b17": {"price": 1, "timestamp": when - 5 * 3600, "confidence": 0.99},
              "ethereum:0xdead": {"price": 2, "timestamp": when, "confidence": 0.5}}
    out = usd_value.apply_prices("ethereum", TX, prices, "ETH")
    levels = [(r.get("price_confidence") or {}).get("level") for r in out["rows"]]
    assert levels == ["high", "low", "low", None]  # the NFT row is unpriced and is not rated
    assert out["rows"][3]["usd_value"] is None and "price_confidence" not in out["rows"][3]
    summary = out["price_confidence"]
    assert (summary["high"], summary["medium"], summary["low"], summary["lowest"]) == (1, 0, 2, "low")
    assert "not the parties" in summary["method"]


def test_summary_without_priced_rows_has_no_lowest_level():
    out = usd_value.apply_prices("ethereum", TX, {}, "ETH")
    assert out["priced"] == 0 and out["price_confidence"]["lowest"] is None
    assert all("price_confidence" not in r for r in out["rows"])


NOW_TX = {"timestamp": "2023-03-13T08:50:59Z", "transfers": [
    {"asset": "ETH", "amount": "2", "kind": None},
    {"asset": "OLD", "amount": "1", "contract": "0x01", "kind": "token"},
    {"asset": "TOO_OLD", "amount": "1", "contract": "0x02", "kind": "token"},
    {"asset": "FUTURE", "amount": "1", "contract": "0x03", "kind": "token"},
    {"asset": "<img src=x>", "amount": "1", "contract": "0x04", "kind": "token"},
]}


def test_current_valuation_age_stale_and_missing_prices():
    now = 1_800_000_000
    prices = {"coingecko:ethereum": {"price": "0.1", "timestamp": now - usd_value.STALE_AFTER_SECONDS},
              "ethereum:0x01": {"price": 3, "timestamp": now - usd_value.STALE_AFTER_SECONDS - 1},
              "ethereum:0x02": {"price": 3, "timestamp": now - usd_value.MAX_PRICE_DELTA_SECONDS - 1},
              "ethereum:0x03": {"price": 3, "timestamp": now + usd_value.MAX_FUTURE_SKEW_SECONDS + 1}}
    out = usd_value.apply_prices("ethereum", NOW_TX, prices, "ETH", now=now)
    rows = out["rows"]
    assert [r["usd_value"] for r in rows] == ["0.20", "3.00", None, None, None]
    assert [r.get("price_stale") for r in rows[:2]] == [False, True] and rows[1]["price_age_seconds"] == 3601
    assert [r.get("price_unavailable_reason") for r in rows[2:]] == ["price_too_old", "invalid_price_quote", "price_unavailable"]
    assert out["total_usd"] == "3.20" and out["total_is_partial"] is True
    assert all("price_confidence" not in r and "price_time_delta_seconds" not in r for r in rows)


def test_endpoint_keeps_then_and_now_apart(monkeypatch):
    asked = []

    async def fake_fetch(keys, when, client=None):
        asked.append(when)
        stamp = when if when is not None else usd_value._unix(usd_value.now_iso())
        return {"coingecko:ethereum": {"price": 1600 if when is not None else 3000, "timestamp": stamp}}
    monkeypatch.setattr(usd_value, "get_adapter", lambda n: Fake())
    monkeypatch.setattr(usd_value, "fetch_prices", fake_fetch)
    client = TestClient(app)
    then = client.get("/api/v1/intel/usd/tx/ethereum/0xabcdef12").json()
    now = client.get("/api/v1/intel/usd/tx/ethereum/0xabcdef12?at=now").json()
    assert asked == [1678697459, None]
    assert (then["valuation"], then["total_usd"]) == ("then", "3200.00")
    assert (now["valuation"], now["total_usd"]) == ("now", "6000.00")
    assert "price_confidence" in then and "price_confidence" not in now
    for body in (then, now):
        assert "not the amount anybody paid or received" in body["note"] and body["source"]["name"]
    assert client.get("/api/v1/intel/usd/tx/ethereum/0xabcdef12?at=both").status_code == 422
    assert len(asked) == 2


def test_current_value_works_without_a_transaction_time_and_reports_failure(monkeypatch):
    class Undated(Fake):
        async def transaction(self, h):
            return {**TX, "timestamp": None}

    async def down(keys, when, client=None):
        raise ChainError("DefiLlama prices answered HTTP 429")
    monkeypatch.setattr(usd_value, "get_adapter", lambda n: Undated())
    monkeypatch.setattr(usd_value, "fetch_prices", down)
    client = TestClient(app)
    assert client.get("/api/v1/intel/usd/tx/ethereum/0xabcdef12").status_code == 409
    d = client.get("/api/v1/intel/usd/tx/ethereum/0xabcdef12?at=now").json()
    assert d["total_usd"] is None and d["priced"] == 0 and "429" in d["error"]
    assert all(r["usd_value"] is None for r in d["rows"])


@pytest.mark.parametrize("body", [[1], {"coins": "<script>"}, "text"])
def test_current_prices_use_the_same_host_and_reject_bad_answers(body):
    import asyncio

    import httpx
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json=body)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with pytest.raises(ChainError):
        asyncio.run(usd_value.fetch_prices(["coingecko:bitcoin"], None, client))
    assert calls[0].startswith("https://coins.llama.fi/prices/current/coingecko:bitcoin?")


def test_the_source_names_defillamas_site_for_the_credit_on_every_price():
    from app.intel import usd_value
    assert usd_value.SOURCE["name"] == "DefiLlama coins API" and usd_value.SOURCE["website"] == "https://defillama.com"
    assert usd_value.SOURCE["url"] == "https://coins.llama.fi"
