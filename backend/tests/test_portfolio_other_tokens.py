"""S4.14.01: other ERC-20 tokens per network, listed apart, never priced or added to the value. TEST FIXTURE answers."""
import asyncio

from app.chains.base import SourceUnavailable
from app.chains.evm import EVMChain
from app.intel import portfolio
from test_portfolio import USDC, A, chain, fake  # noqa: F401

SPAM = "0x" + "5" * 40


def explorer(adapter, answer):
    """Gives a TEST FIXTURE adapter a Blockscout explorer that answers with ``answer`` (or raises it)."""
    asked = []

    async def request(method, url, **kw):
        asked.append(url)
        if isinstance(answer, Exception):
            raise answer
        return answer
    adapter.history_candidates = lambda: [("blockscout", "https://explorer.test/api/v2")]
    adapter.request, adapter._token_rows, adapter.blockscout_key = request, EVMChain._token_rows, ""
    return asked


def row(symbol, contract, value, decimals="6"):
    return {"token": {"type": "ERC-20", "symbol": symbol, "address": contract, "decimals": decimals}, "value": value}


def test_other_tokens_are_listed_apart_and_never_valued(chain):  # noqa: F811
    chain["ethereum"] = fake("ethereum", eth_getBalance=hex(10 ** 18), **{USDC: hex(3_000_000)})
    asked = explorer(chain["ethereum"], [row("USDC", USDC, "3000000"), row("USDC", SPAM, "1000000000"), row("<b>X</b>", "0x" + "6" * 40, "7", None),
                                          {"token": {"type": "ERC-721", "symbol": "NFT", "address": "0x" + "7" * 40}, "value": "1"}])
    r = asyncio.run(portfolio.build(A))
    net = r["networks"][0]
    other = net["other_tokens"]
    assert other["state"] == "read" and other["count"] == 2 and asked == [f"https://explorer.test/api/v2/addresses/{A}/token-balances"]
    assert [(t["asset"], t["contract"], t["amount"]) for t in other["items"]] == [("USDC", SPAM, "1000"), ("<b>X</b>", "0x" + "6" * 40, "7")]
    assert other["items"][1]["decimals_known"] is False and "spam" in other["note"]
    assert net["usd_value"] == "2003.00" == r["total_usd"]  # the copy named USDC adds nothing
    assert r["total_is_partial"] and r["other_tokens"] == 2


def test_an_explorer_that_fails_or_is_missing_is_never_an_empty_list(chain):  # noqa: F811
    chain["ethereum"] = fake("ethereum")
    explorer(chain["ethereum"], SourceUnavailable("TEST FIXTURE down"))
    chain["optimism"] = fake("optimism")  # no explorer offered
    rows = {n["network"]: n["other_tokens"] for n in asyncio.run(portfolio.build(A))["networks"]}
    assert rows["ethereum"]["state"] == "unavailable" and rows["ethereum"]["count"] is None
    assert rows["optimism"]["state"] == "not_offered" and rows["optimism"]["count"] is None


def test_the_list_is_bounded(chain, monkeypatch):  # noqa: F811
    monkeypatch.setattr(portfolio, "MAX_OTHER", 2)
    chain["ethereum"] = fake("ethereum")
    explorer(chain["ethereum"], [row(f"T{i}", "0x" + format(i + 16, "040x"), "1") for i in range(5)])
    other = asyncio.run(portfolio.build(A))["networks"][0]["other_tokens"]
    assert other["count"] == 5 and len(other["items"]) == 2
