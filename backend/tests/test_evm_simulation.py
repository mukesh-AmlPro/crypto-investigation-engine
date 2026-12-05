import pytest
from unittest.mock import AsyncMock, patch

from app.chains.base import NotFound, SourceUnavailable
from app.chains.evm import EVMChain

TX_HASH = "0x" + "ab" * 32
SENDER = "0x" + "11" * 20
RECIPIENT = "0x" + "22" * 20


@pytest.mark.asyncio
async def test_read_only_simulation_success_uses_latest_block_and_hides_calldata():
    adapter = EVMChain("ethereum")
    tx = {
        "from": SENDER, "to": RECIPIENT, "value": "0xde0b6b3a7640000",
        "input": "0x12345678aabb", "gas": "0x100000", "blockNumber": "0x80",
    }
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [tx, "0x100", "0xdeadbeef", "0x5208", {
            "type": "CALL", "from": SENDER, "to": RECIPIENT, "value": "0x0",
            "gas": "0x100000", "gasUsed": "0x5208", "input": "0x12345678", "calls": [],
        }]
        result = await adapter.simulate_transaction(TX_HASH)

    assert result["status"] == "success"
    assert result["simulation_block"] == 256
    assert result["original_transaction_block"] == 128
    assert result["value_native"] == "1"
    assert result["input_bytes"] == 6
    assert result["call_output_bytes"] == 4
    assert result["gas_estimate"] == 21000
    assert result["call_trace_status"] == "available"
    assert result["call_trace"]["call_count"] == 1
    assert "input" not in result["call_trace"]["calls"][0]
    assert "output" not in result["call_trace"]["calls"][0]
    assert "input" not in result and "output" not in result
    assert [call.args[0] for call in rpc.await_args_list] == [
        "eth_getTransactionByHash", "eth_blockNumber", "eth_call", "eth_estimateGas", "debug_traceCall"
    ]
    assert rpc.await_args_list[2].args[1][1] == "0x100"
    assert rpc.await_args_list[2].args[1][0]["gas"] == "0x100000"
    assert rpc.await_args_list[3].args[1][1] == "0x100"
    assert "gas" not in rpc.await_args_list[3].args[1][0]


@pytest.mark.asyncio
async def test_read_only_simulation_reports_revert_without_returning_raw_error():
    adapter = EVMChain("ethereum")
    tx = {"from": SENDER, "to": RECIPIENT, "value": "0x0", "input": "0x", "blockNumber": "0x80"}
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [tx, "0x100", SourceUnavailable("execution reverted: sensitive revert payload"),
                           SourceUnavailable("method not found")]
        result = await adapter.simulate_transaction(TX_HASH)

    assert result["status"] == "reverted"
    assert result["call_trace_status"] == "unsupported"
    assert result["gas_estimate"] is None
    assert "sensitive revert payload" not in str(result)


@pytest.mark.asyncio
async def test_read_only_simulation_keeps_call_success_when_gas_estimation_unsupported():
    adapter = EVMChain("ethereum")
    tx = {"from": SENDER, "to": RECIPIENT, "value": "0x0", "input": "0x"}
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [tx, "0x100", "0x", SourceUnavailable("method not supported"),
                           SourceUnavailable("method not found")]
        result = await adapter.simulate_transaction(TX_HASH)

    assert result["status"] == "success"
    assert result["call_trace_status"] == "unsupported"
    assert result["gas_estimate_status"] == "unavailable"
    assert result["call_output_bytes"] == 0


@pytest.mark.asyncio
async def test_contract_creation_simulation_is_explicitly_unsupported():
    adapter = EVMChain("ethereum")
    tx = {"from": SENDER, "to": None, "input": "0x6000"}
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.return_value = tx
        result = await adapter.simulate_transaction(TX_HASH)

    assert result["status"] == "unsupported"
    assert "Contract-creation" in result["reason"]
    rpc.assert_awaited_once()


@pytest.mark.asyncio
async def test_simulation_rejects_invalid_hash_input_and_large_calldata():
    adapter = EVMChain("ethereum")
    with pytest.raises(ValueError):
        await adapter.simulate_transaction("not-a-hash")

    tx = {"from": SENDER, "to": RECIPIENT, "value": "0x0", "input": "0x" + "aa" * 131073}
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.return_value = tx
        with pytest.raises(ValueError, match="128 KiB"):
            await adapter.simulate_transaction(TX_HASH)


@pytest.mark.asyncio
async def test_simulation_returns_not_found_for_unknown_transaction():
    adapter = EVMChain("ethereum")
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.return_value = None
        with pytest.raises(NotFound):
            await adapter.simulate_transaction(TX_HASH)



def test_simulation_api_requires_authentication():
    from fastapi.testclient import TestClient
    from app.main import app

    response = TestClient(app).post(f"/api/v1/intel/tx/ethereum/{TX_HASH}/simulate")
    assert response.status_code in (401, 404)


def test_simulation_api_is_authenticated_and_audited(monkeypatch):
    from unittest.mock import Mock
    from fastapi.testclient import TestClient
    from app.auth import get_current_user
    from app.chains.evm import EVMChain
    from app.intel import routes
    from app.main import app

    result = {
        "network": "ethereum", "tx_hash": TX_HASH, "status": "success",
        "simulation_block": 123, "gas_estimate": 21000, "gas_estimate_status": "available",
        "limitations": ["read-only"],
    }
    adapter = EVMChain("ethereum")
    audit = Mock()
    monkeypatch.setattr(routes, "get_adapter", lambda network: adapter)
    monkeypatch.setattr(routes.audit, "record_standalone", audit)
    monkeypatch.setattr(adapter, "simulate_transaction", AsyncMock(return_value=result))
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "analyst-1", "email": "analyst@example.test", "role": "investigator",
        "tenant_id": "default", "is_active": True,
    }
    try:
        response = TestClient(app).post(f"/api/v1/intel/tx/ethereum/{TX_HASH}/simulate")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    adapter.simulate_transaction.assert_awaited_once_with(TX_HASH)
    assert audit.call_count == 2  # global API-access audit plus simulation audit
    assert audit.call_args_list[1].args[0] == "transaction.read_only_simulation"



@pytest.mark.asyncio
async def test_simulation_rejects_missing_latest_block_reference():
    adapter = EVMChain("ethereum")
    tx = {"from": SENDER, "to": RECIPIENT, "value": "0x0", "input": "0x"}
    with patch.object(adapter, "rpc", new_callable=AsyncMock) as rpc:
        rpc.side_effect = [tx, None]
        with pytest.raises(SourceUnavailable, match="latest block reference"):
            await adapter.simulate_transaction(TX_HASH)



def test_simulation_endpoint_is_registered():
    from app.main import app

    paths = app.openapi()["paths"]
    matches = [path for path, methods in paths.items()
               if path.endswith("/tx/{network}/{tx_hash}/simulate") and "post" in methods]
    assert matches, [path for path in paths if "/tx/" in path]
