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
