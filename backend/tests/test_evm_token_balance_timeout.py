import asyncio

from app.chains import evm
from app.chains.base import SourceUnavailable
from app.chains.registry import get_adapter


def test_native_balance_survives_a_slow_token_list(monkeypatch):
    adapter = get_adapter("ethereum")
    calls = []

    async def rpc(method, params, cache=True):
        return hex(2 * 10 ** 18)

    async def request(method, url, **kw):
        calls.append(kw)
        raise SourceUnavailable("Blockscout timed out")

    monkeypatch.setattr(adapter, "rpc", rpc)
    monkeypatch.setattr(adapter, "request", request)
    monkeypatch.setattr(adapter, "history_candidates", lambda: [("blockscout", "https://eth.blockscout.test/api/v2")])
    out = asyncio.run(adapter.balance("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"))
    assert out["balance"] == "2" and out["tokens"] == []
    assert "could not be retrieved in time" in out["token_balances_note"]
    assert {c["attempts"] for c in calls} == {1} and [c["timeout"] for c in calls] == [evm.TOKEN_BALANCE_TIMEOUT, evm.TOKEN_PAGES_SECONDS]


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
        if method in ("eth_getBalance", "eth_blockNumber"):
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


def _node(monkeypatch, request, raw):
    async def rpc(self, method, params, cache=True):
        if method in ("eth_getBalance", "eth_blockNumber"):
            return "0x0"
        value = raw.get(params[0]["to"].lower(), "0x0")
        if value is None:
            raise SourceUnavailable("TEST FIXTURE no answer")
        return value

    async def meta(self, contract):
        return "X", None if contract == "0x" + "4" * 40 else 6
    monkeypatch.setattr(evm.EVMChain, "request", request)
    monkeypatch.setattr(evm.EVMChain, "rpc", rpc)
    monkeypatch.setattr(evm.EVMChain, "_token_meta", meta)


def test_the_paged_list_starts_before_the_full_one_gives_up_and_a_slow_second_page_keeps_the_first(monkeypatch):
    order = []

    async def request(self, method, url, params=None, **kw):
        if url.endswith("/token-balances"):
            try:
                await asyncio.sleep(0.2)
            finally:
                order.append("full ended")
            raise SourceUnavailable("TEST FIXTURE too slow")
        order.append("page")
        if "id" in params:
            await asyncio.sleep(9)
        return {"items": [{"token": {"type": "ERC-20", "symbol": "AAA", "address_hash": "0x" + "1" * 40, "decimals": "6"}, "value": "5000000"}],
                "next_page_params": {"id": 1}}
    _node(monkeypatch, request, {})
    monkeypatch.setattr(evm, "TOKEN_HEAD_START", 0.02)
    monkeypatch.setattr(evm, "TOKEN_PAGES_SECONDS", 0.4)
    out = asyncio.run(evm.EVMChain("ethereum").balance("0x" + "a" * 40))
    assert order[0] == "page" and "full ended" in order
    assert [t["asset"] for t in out["tokens"]] == ["AAA"] and "there may be more" in out["token_balances_note"]


def test_a_full_list_that_arrives_late_wins(monkeypatch):
    async def request(self, method, url, params=None, **kw):
        await asyncio.sleep(0.05 if url.endswith("/token-balances") else 9)
        return [{"token": {"type": "ERC-20", "symbol": "FULL", "address_hash": "0x" + "1" * 40, "decimals": "6"}, "value": "5000000"}]
    _node(monkeypatch, request, {})
    monkeypatch.setattr(evm, "TOKEN_HEAD_START", 0.01)
    out = asyncio.run(evm.EVMChain("ethereum").balance("0x" + "a" * 40))
    assert [t["asset"] for t in out["tokens"]] == ["FULL"] and "token_balances_note" not in out


def test_tokens_seen_in_the_history_are_read_from_the_node(monkeypatch):
    c = ["0x" + str(i) * 40 for i in range(7)]
    _node(monkeypatch, None, {c[1]: hex(2000000), c[3]: None, c[4]: hex(5)})
    note = {"token_balances_note": "Not complete.", "tokens": [{"asset": "OLD", "contract": c[5], "balance": "1"}]}
    seen = [(c[1], "ONE"), (c[2], "EMPTY"), (c[3], "SILENT"), (c[4], "NODECIMALS"), (c[5], "OLD"), (c[1], "ONE")]
    out = asyncio.run(evm.EVMChain("ethereum").add_tokens_seen("0x" + "a" * 40, note, seen))
    assert [(t["asset"], t["balance"]) for t in out["tokens"]] == [("OLD", "1"), ("ONE", "2")]
    assert out["token_balances_note"].startswith("Not complete. 2 more token(s)")  # one held, one empty; no answer is not counted
    assert asyncio.run(evm.EVMChain("ethereum").add_tokens_seen("0x" + "a" * 40, note, [(c[3], "SILENT")])) == note


def test_balance_and_history_are_read_together_and_spam_is_not_looked_up(monkeypatch):
    from app.intel import profile
    running, together, asked = set(), [], []

    class Adapter:
        async def balance(self, address):
            running.add("balance")
            await asyncio.sleep(0.02)
            together.append(set(running))
            return {"tokens": [], "token_balances_note": "Not complete."}

        async def add_tokens_seen(self, address, balance, seen):
            asked.extend(seen)
            return balance

    async def history(adapter, address, pages):
        running.add("history")
        await asyncio.sleep(0.02)
        item = {"direction": "in", "amount": "1", "asset": "ONE", "contract": "0xAB"}
        return [item, {**item, "contract": "0xcd", "amount": "0"}, {**item, "contract": None}, {**item, "contract": "0xef", "direction": "failed"}], {}
    monkeypatch.setattr(profile, "collect_history", history)
    monkeypatch.setattr(profile, "is_noise", lambda t: t["amount"] == "0")
    result, items, _ = asyncio.run(profile.balance_and_history(Adapter(), "0xaa", 2))
    assert together == [{"balance", "history"}] and len(items) == 4 and asked == [("0xab", "ONE")]
    slow = asyncio.run(profile.balance_and_history(Adapter(), "0xaa", 2, 0.001))[0]
    assert slow == {"error": "The balance source took too long."}
