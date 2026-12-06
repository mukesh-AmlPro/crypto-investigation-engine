from unittest.mock import AsyncMock, patch

import pytest

from app.chains.base import SourceUnavailable
from app.chains.evm import EVMChain


@pytest.mark.asyncio
async def test_bsc_eth_getlogs_disabled_error_tries_free_fallbacks():
    adapter = EVMChain("bnb-smart-chain")
    request_error = {"error": {"message": "eth_getLogs is disabled on this endpoint"}}
    with patch.object(adapter, "request", new_callable=AsyncMock) as request:
        request.side_effect = [request_error, request_error, request_error, {"result": []}]
        result = await adapter.rpc("eth_getLogs", [{"fromBlock": "0x1", "toBlock": "0x2"}], cache=False)

    assert result == []
    assert request.await_count == 4
    assert "bnb-mainnet.g.alchemy.com" in adapter.served_rpc
    assert len(adapter.rpc_fallbacks) == 3
    assert all(item["method"] == "eth_getLogs" for item in adapter.rpc_fallbacks)


@pytest.mark.asyncio
async def test_other_json_rpc_errors_do_not_fail_over_to_another_provider():
    adapter = EVMChain("bnb-smart-chain")
    with patch.object(adapter, "request", new_callable=AsyncMock) as request:
        request.return_value = {"error": {"message": "eth_call execution reverted"}}
        with pytest.raises(SourceUnavailable, match="execution reverted"):
            await adapter.rpc("eth_call", [{"to": "0x" + "1" * 40}, "latest"], cache=False)

    request.assert_awaited_once()
