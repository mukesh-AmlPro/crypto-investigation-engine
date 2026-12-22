import asyncio
from unittest.mock import AsyncMock

import pytest

from app.chains.evm import EVMChain, _cursor_encode
from app.chains.base import SourceUnavailable


def test_initial_explorer_timeout_reserves_rpc_budget(monkeypatch):
    chain = EVMChain("ethereum")
    monkeypatch.setattr(chain, "history_candidates", lambda: [("blockscout", "https://example.test/api")])
    rpc = AsyncMock(return_value={"items": [], "partial": True})
    monkeypatch.setattr(chain, "_rpc_history", rpc)

    async def deadline(request, timeout):
        request.close()
        assert timeout == 18
        raise asyncio.TimeoutError

    monkeypatch.setattr(asyncio, "wait_for", deadline)
    result = asyncio.run(chain.history("0x" + "1" * 40, 10))
    assert result["partial"]
    assert "deadline exceeded" in rpc.await_args.args[-1][0]


def test_continuation_never_restarts_from_rpc(monkeypatch):
    chain = EVMChain("ethereum")
    monkeypatch.setattr(chain, "history_candidates", lambda: [("blockscout", "https://example.test/api")])
    monkeypatch.setattr(chain, "_blockscout_history", AsyncMock(side_effect=SourceUnavailable("down")))
    rpc = AsyncMock()
    monkeypatch.setattr(chain, "_rpc_history", rpc)
    with pytest.raises(SourceUnavailable, match="continued"):
        asyncio.run(chain.history("0x" + "1" * 40, 10, _cursor_encode({"src": 0, "c": {}})))
    rpc.assert_not_awaited()
