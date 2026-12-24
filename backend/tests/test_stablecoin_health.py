"""Stablecoin price and supply check (S5.11.02). Invented readings only."""
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.chains.base import SourceUnavailable
from app.db import connect
from app.intel import stablecoin_health as h
from app.intel import watch_targets
from app.main import app


def reading(network="ethereum", symbol="USDT", supply="100", price="1.0", **kw):
    return {"taken_at": "2030-01-02T00:00:00+00:00", "network": network, "symbol": symbol, "supply": supply, "price": price,
            "price_time": "2030-01-02T00:00:00+00:00", "error": None, **kw}


def states(now, before=()):
    old = {(r["network"], r["symbol"]): {**r, "taken_at": "2030-01-01T00:00:00+00:00"} for r in before}
    return [(r["price_check"]["state"], r["supply_check"]["state"]) for r in h.judge(now, old)]


@pytest.mark.parametrize(("price", "state"), [("1.009", "normal"), ("0.99", "watch"), ("1.03", "watch"), ("0.95", "serious"), ("0.1", "serious"), (None, "unknown")])
def test_price_limits(price, state):
    assert states([reading(price=price)])[0][0] == state


def test_supply_needs_an_earlier_reading_and_a_jump_that_is_only_a_move_between_networks_stays_watch():
    assert states([reading()])[0][1] == "unknown"
    assert states([reading(supply=None, error="down")], [reading()])[0][1] == "unknown"
    assert states([reading(supply="104")], [reading()])[0][1] == "normal"
    assert states([reading(supply="110")], [reading()])[0][1] == "watch"
    assert states([reading(supply="70")], [reading()])[0][1] == "serious"
    moved = [reading(supply="70"), reading("tron", supply="1030")]
    result = h.judge(moved, {("ethereum", "USDT"): {**reading(), "supply": "100"}, ("tron", "USDT"): {**reading(), "supply": "1000"}})
    assert result[0]["supply_check"]["state"] == "watch" and "moved between networks" in result[0]["supply_check"]["text"]
    # When one network could not be read, the other half of a move is unknown and nothing is explained away.
    assert states([reading(supply="70"), reading("tron", supply=None)], [reading(), reading("tron", supply="1000")])[0][1] == "serious"


@pytest.fixture
def sources(monkeypatch):
    now = datetime.now(timezone.utc).timestamp()
    data = {"price": 1.0, "timestamp": now, "confidence": 0.99, "reads": 0, "fail": set(), "supply": Decimal(1000)}

    async def supply(network, contract):
        data["reads"] += 1
        if network in data["fail"]:
            raise SourceUnavailable("TEST FIXTURE down")
        return data["supply"]

    async def prices(keys, when, client=None):
        return {k: {k2: data[k2] for k2 in ("price", "timestamp", "confidence")} for k in keys}
    monkeypatch.setattr(h, "read_supply", supply)
    monkeypatch.setattr(h, "fetch_prices", prices)
    with connect() as db:
        h.ensure_schema(db)
        db.execute("DELETE FROM stablecoin_readings")
    return data


def test_page_shares_one_reading_and_keeps_failures_unknown(sources):
    sources["fail"] = {"tron"}
    client = TestClient(app)
    first = client.get("/api/v1/intel/stablecoins")
    assert first.status_code == 200, first.text
    reads = sources["reads"]
    assert reads == len(h.coins()) and client.get("/api/v1/intel/stablecoins").json()["taken_at"] == first.json()["taken_at"] and sources["reads"] == reads
    tron = next(r for r in first.json()["rows"] if r["network"] == "tron")
    assert tron["supply"] is None and tron["supply_check"]["state"] == "unknown" and tron["price_check"]["state"] == "normal"


@pytest.mark.parametrize("change", [{"timestamp": 1}, {"confidence": 0.2}, {"price": "x"}, {"price": -1}, {"timestamp": None}])
def test_a_stale_unreliable_or_broken_price_is_unknown(sources, change):
    sources.update(change)
    asyncio.run(h.take_reading())
    assert {r["price_check"]["state"] for r in h.current()["rows"]} == {"unknown"}


def test_a_watch_is_told_once_a_day_and_only_about_its_own_network(sources):
    sources["price"] = 0.9
    watch = {"network": "tron"}
    _, alerts = asyncio.run(watch_targets._anomaly(watch, {}))
    assert [a[0] for a in alerts] == ["stablecoin_anomaly_serious"] and "10.00% below 1 USD" in alerts[0][1]
    assert alerts[0][3] == asyncio.run(watch_targets._anomaly(watch, {}))[1][0][3]  # the same key: stored once
    assert asyncio.run(watch_targets._anomaly({"network": "bitcoin"}, {}))[1] == []
    assert "stablecoin_anomaly" in watch_targets.supported("tron") and "stablecoin_anomaly" not in watch_targets.supported("bitcoin")


def test_the_day_before_is_compared_and_older_or_newer_readings_are_not(sources):
    asyncio.run(h.take_reading())
    with connect() as db:
        for hours, supply in ((24, "1500"), (60, "9"), (2, "7")):
            db.execute("INSERT INTO stablecoin_readings (taken_at, network, symbol, supply) VALUES (?,?,?,?)",
                       ((datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(), "ethereum", "USDT", supply))
    row = next(r for r in h.current()["rows"] if (r["network"], r["symbol"]) == ("ethereum", "USDT"))
    assert row["supply_check"]["state"] == "serious" and row["supply_check"]["text"].startswith("-33.33%")


def test_the_monitoring_cycle_keeps_a_reading_every_six_hours_and_survives_a_failure(sources, monkeypatch):
    asyncio.run(h.baseline())
    assert sources["reads"] == 0  # switched off for tests
    monkeypatch.setenv("AMLPRO_STABLECOIN_READINGS", "on")
    asyncio.run(h.baseline())
    asyncio.run(h.baseline())
    assert sources["reads"] == len(h.coins())

    async def broken(age):
        raise RuntimeError("x")
    monkeypatch.setattr(h, "refresh", broken)
    asyncio.run(h.baseline())
