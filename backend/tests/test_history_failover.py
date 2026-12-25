"""S2.12: a source that refuses or hangs hands over to the next one in time, and an answer from the cache says when it was really read. TEST FIXTURE data only."""
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app.chains import base, evm
from app.chains.base import RateLimited, SourceUnavailable
from app.chains.registry import DISABLED, ORDER, get_adapter

A = "0x" + "1" * 40
TRON = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
ROUTES = [("blockscout", "https://first.test/api/v2"), ("blockscout", "https://second.test/api/v2")]


def chain_with(monkeypatch, network, first, second=None):
    chain = evm.EVMChain(network)
    monkeypatch.setattr(chain, "history_candidates", lambda: ROUTES if second else ROUTES[:1])

    async def explorer(a, limit, cursor, url):
        return await (first if "first" in url else second)()

    async def nodes(a, limit, state, errors):
        return {"items": [], "from": "nodes", "errors": errors, "source_url": None}
    monkeypatch.setattr(chain, "_blockscout_history", explorer)
    monkeypatch.setattr(chain, "_rpc_history", nodes)
    return chain


async def busy():
    raise RateLimited("rate limit reached (HTTP 429)")


async def hang():
    await asyncio.sleep(3600)


async def good():
    return {"items": [], "from": "second", "next_cursor": None}


@pytest.mark.parametrize("network", ["ethereum", "polygon"])
def test_a_refusing_source_hands_over_to_the_next(monkeypatch, network):
    assert asyncio.run(chain_with(monkeypatch, network, busy, good).history(A))["from"] == "second"
    last = asyncio.run(chain_with(monkeypatch, network, busy).history(A))
    assert last["from"] == "nodes" and "429" in last["errors"][0]


@pytest.mark.parametrize("network", ["ethereum", "polygon", "arbitrum-one"])
def test_a_hanging_source_hands_over_within_the_deadline(monkeypatch, network):
    monkeypatch.setattr(base, "SOURCE_SECONDS", 0.05)

    async def go():
        return await asyncio.wait_for(chain_with(monkeypatch, network, hang, good).history(A), 2)
    assert asyncio.run(go())["from"] == "second"


@pytest.mark.parametrize("problem, error", [(busy, RateLimited), (good, None)])
def test_a_continued_page_stays_with_its_source(monkeypatch, problem, error):
    chain = chain_with(monkeypatch, "polygon", problem, good)
    cursor = evm._cursor_encode({"src": 0, "c": {}})
    if error:
        with pytest.raises(error):
            asyncio.run(chain.history(A, 50, cursor))
    else:
        assert asyncio.run(chain.history(A, 50, cursor))["items"] == []


@pytest.mark.parametrize("network, hosts", [("xrp-ledger", ["xrplcluster.com", "s2.ripple.com"]), ("bitcoin-cash", ["api.blockchair.com", "blockbook.bch.zelcore.io"]), ("aptos", ["graphql", "transactions"])])
@pytest.mark.parametrize("problem", ["hangs", "refuses"])
def test_the_other_networks_with_a_second_source_hand_over_too(monkeypatch, network, hosts, problem):
    monkeypatch.setattr(base, "SOURCE_SECONDS", 0.05)
    monkeypatch.setattr(base, "RETRY_DELAY_SCALE", 0)
    asked = []

    async def answer(request):
        asked.append(str(request.url))
        if hosts[0] not in asked[-1]:
            return httpx.Response(200, json=[] if network == "aptos" else {"result": {"status": "success", "transactions": []}, "transactions": [], "totalPages": 1})
        if problem == "hangs":
            await asyncio.sleep(3600)
        return httpx.Response(429)
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(answer))
    base.CACHE.items.clear()
    base._BREAKER.clear()
    address = {"xrp-ledger": "rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh", "bitcoin-cash": "bitcoincash:qpm2qsznhks23z7629mms6s4cwef74vcwvy22gdx6a", "aptos": "0x1"}[network]

    async def go():
        return await asyncio.wait_for(get_adapter(network).history(address), 3)
    page = asyncio.run(go())
    assert page["items"] == [] and hosts[1] in asked[-1]
    base._BREAKER.clear()


# ---------------------------------------------------------------- the age of an answer
@pytest.fixture
def tron(monkeypatch):
    calls = []

    def answer(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"data": [] if "/transactions" in calls[-1] else [{"balance": 2500000}], "meta": {}})
    monkeypatch.setattr(base, "TRANSPORT", httpx.MockTransport(answer))
    base.CACHE.items.clear()
    yield calls
    base.CACHE.items.clear()


def age(monkeypatch, seconds):
    """Everything in the cache was read this long ago."""
    then = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="seconds")
    for key, entry in list(base.CACHE.items.items()):
        base.CACHE.items[key] = (*entry[:2], then)
    return datetime.fromisoformat(then)


@pytest.mark.parametrize("read", ["balance", "history"])
def test_an_answer_from_the_cache_shows_when_it_was_read(monkeypatch, tron, read):
    fresh = asyncio.run(getattr(get_adapter("tron"), read)(TRON))
    assert "from_cache" not in fresh
    asked, then = len(tron), age(monkeypatch, 40)
    again = asyncio.run(getattr(get_adapter("tron"), read)(TRON))
    assert len(tron) == asked, "the second answer came from the cache"
    assert datetime.fromisoformat(again["retrieved_at"].replace("Z", "+00:00")) == then
    assert 39 <= again["from_cache"]["oldest_seconds"] <= 45


def test_one_old_part_makes_the_answer_as_old_as_that_part(monkeypatch, tron):
    chain = get_adapter("tron")
    asyncio.run(chain.history(TRON))
    then = age(monkeypatch, 30)
    first = next(iter(base.CACHE.items))
    del base.CACHE.items[first]  # one of the two lists is read again
    again = asyncio.run(chain.history(TRON))
    assert len(tron) == 3 and datetime.fromisoformat(again["retrieved_at"].replace("Z", "+00:00")) == then


def test_answers_that_run_together_do_not_share_their_age(monkeypatch, tron):
    asyncio.run(get_adapter("tron").balance(TRON))
    age(monkeypatch, 40)

    async def both():
        return await asyncio.gather(get_adapter("tron").balance(TRON), get_adapter("tron").history(TRON))
    old, new = asyncio.run(both())
    assert "from_cache" in old and "from_cache" not in new


def test_an_expired_answer_is_read_again(monkeypatch, tron):
    monkeypatch.setattr(base.CACHE, "ttl", 0.0)
    asyncio.run(get_adapter("tron").balance(TRON))
    again = asyncio.run(get_adapter("tron").balance(TRON))
    assert len(tron) == 2 and "from_cache" not in again


def test_the_written_map_of_history_sources_fits_the_code(monkeypatch):
    for key in ("AMLPRO_BLOCKSCOUT_API_KEY", "AMLPRO_ETHERSCAN_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    text = (Path(__file__).parents[2] / "docs/NETWORK_SOURCE_HEALTH.md").read_text(encoding="utf-8")
    rows = {cells[1]: cells for line in text.splitlines() if line.startswith("| ") and len(cells := [c.strip() for c in line.split("|")]) == 6}
    networks = [n for n in ORDER if n not in DISABLED]
    assert set(networks) == set(rows) - {"Network"}
    for network in networks:
        chain = get_adapter(network)
        if chain.family == "EVM":
            first = [url.split("/")[2] for _, url in chain.history_candidates()] or ["none without a key"]
            assert rows[network][2] == first[0] and rows[network][3].startswith(f"{len(chain.rpc_endpoints)} public node")
