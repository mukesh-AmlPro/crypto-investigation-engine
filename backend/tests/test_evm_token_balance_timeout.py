import asyncio

from app.chains import evm
from app.chains.base import SourceUnavailable
from app.chains.registry import get_adapter


def test_native_balance_survives_a_slow_token_list(monkeypatch):
    adapter = get_adapter("ethereum")
    calls = {}

    async def rpc(method, params, cache=True):
        return hex(2 * 10 ** 18)

    async def request(method, url, **kw):
        calls.update(kw)
        raise SourceUnavailable("Blockscout timed out")

    monkeypatch.setattr(adapter, "rpc", rpc)
    monkeypatch.setattr(adapter, "request", request)
    monkeypatch.setattr(adapter, "history_candidates", lambda: [("blockscout", "https://eth.blockscout.test/api/v2")])
    out = asyncio.run(adapter.balance("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"))
    assert out["balance"] == "2" and out["tokens"] == []
    assert "could not be retrieved in time" in out["token_balances_note"]
    assert calls["attempts"] == 1 and calls["timeout"] == evm.TOKEN_BALANCE_TIMEOUT


def test_a_busy_wallet_still_shows_its_first_tokens_and_stablecoins_from_the_node(monkeypatch):
    import asyncio
    from app.chains.base import SourceUnavailable
    usdt, usdc = "0xdac17f958d2ee523a2206206994597c13d831ec7", "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
    asked = []

    def item(symbol, contract, value):
        return {"token": {"type": "ERC-20", "symbol": symbol, "address_hash": contract, "decimals": "6"}, "value": value}

    async def request(self, method, url, params=None, **kw):
        if url.endswith("/token-balances"):
            raise SourceUnavailable("TEST FIXTURE too slow")
        asked.append(params)
        return {"items": [item("AAA", "0x" + "1" * 40, "5000000")], "next_page_params": {"id": 1}} if "id" not in params else \
            {"items": [item("USDC", usdc, "7000000")], "next_page_params": {"id": 2}}

    async def rpc(self, method, params, cache=True):
        if method == "eth_getBalance":
            return "0x0"
        return {usdt: hex(3000000), usdc: hex(7000000)}[params[0]["to"].lower()]

    async def meta(self, contract):
        return "X", 6
    monkeypatch.setattr(evm.EVMChain, "request", request)
    monkeypatch.setattr(evm.EVMChain, "rpc", rpc)
    monkeypatch.setattr(evm.EVMChain, "_token_meta", meta)
    out = asyncio.run(evm.EVMChain("ethereum").balance("0x" + "a" * 40))
    assert [(t["asset"], t["balance"]) for t in out["tokens"]] == [("AAA", "5"), ("USDC", "7"), ("USDT", "3")]
    assert len(asked) == 2 and "there may be more" in out["token_balances_note"] and "read from the node" in out["token_balances_note"]
