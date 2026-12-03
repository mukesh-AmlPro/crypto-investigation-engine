import httpx
import sqlite3
from fastapi import APIRouter, HTTPException, Query

from app.blockchain.adapters.evm import EVMNetworkAdapter, MAX_NATIVE_HISTORY_BLOCK_RANGE
from app.blockchain.evm_networks import EVM_NETWORK_CONFIGS
from app.blockchain.adapters.ethereum import EthereumRPCError
from app.blockchain.evm_indexer import EVMIndexStore, EVMIndexer


router = APIRouter(prefix="/evm", tags=["EVM Network Investigation"])


def _adapter(network_id: str) -> EVMNetworkAdapter:
    if network_id not in EVM_NETWORK_CONFIGS:
        raise HTTPException(status_code=404, detail="Unsupported EVM network")
    try:
        return EVMNetworkAdapter(network_id)
    except ValueError:
        raise HTTPException(
            status_code=503,
            detail=f"RPC configuration is unavailable for {network_id}",
        )


def _handle_provider_error(exc: Exception):
    if isinstance(exc, HTTPException):
        raise exc
    if isinstance(exc, ValueError) and "chain mismatch" in str(exc):
        raise HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, sqlite3.Error):
        raise HTTPException(status_code=503, detail="EVM index storage is unavailable")
    if isinstance(exc, (EthereumRPCError, httpx.HTTPError, ValueError)):
        raise HTTPException(status_code=502, detail="EVM RPC request failed or returned invalid data")
    raise HTTPException(status_code=502, detail="Unexpected EVM provider error")


def _index_store() -> EVMIndexStore:
    try:
        return EVMIndexStore()
    except (OSError, RuntimeError, sqlite3.Error):
        raise HTTPException(status_code=503, detail="EVM index storage is unavailable")


@router.get("/{network_id}/verify")
async def verify_evm_network(network_id: str):
    adapter = _adapter(network_id)
    try:
        return await adapter.verify_chain()
    except Exception as exc:
        _handle_provider_error(exc)


@router.get("/{network_id}/transaction/{tx_hash}")
async def get_evm_transaction(network_id: str, tx_hash: str):
    adapter = _adapter(network_id)
    try:
        return await adapter.get_transaction(tx_hash)
    except Exception as exc:
        _handle_provider_error(exc)


@router.get("/{network_id}/balance/{address}")
async def get_evm_balance(network_id: str, address: str):
    adapter = _adapter(network_id)
    try:
        return await adapter.get_balance(address)
    except Exception as exc:
        _handle_provider_error(exc)


@router.get("/{network_id}/address/{address}/token-transfers")
async def get_evm_address_token_transfers(
    network_id: str,
    address: str,
    from_block: int = Query(..., ge=0),
    to_block: int = Query(..., ge=0),
):
    adapter = _adapter(network_id)
    try:
        return await adapter.get_token_transfers(address, from_block, to_block)
    except Exception as exc:
        _handle_provider_error(exc)


@router.get("/{network_id}/address/{address}/native-transfers")
async def get_evm_address_native_transfers(
    network_id: str,
    address: str,
    from_block: int = Query(..., ge=0),
    to_block: int = Query(..., ge=0),
):
    adapter = _adapter(network_id)
    try:
        return await adapter.get_native_transfers(address, from_block, to_block)
    except Exception as exc:
        _handle_provider_error(exc)


@router.post("/{network_id}/index/blocks")
@router.post("/{network_id}/index/native-transfers")
async def index_evm_native_transfers(
    network_id: str,
    from_block: int = Query(..., ge=0),
    to_block: int = Query(..., ge=0),
):
    adapter = _adapter(network_id)
    store = _index_store()
    try:
        return await EVMIndexer(adapter, store).index_range(from_block, to_block)
    except Exception as exc:
        _handle_provider_error(exc)


@router.get("/{network_id}/index/status")
async def get_evm_index_status(network_id: str):
    if network_id not in EVM_NETWORK_CONFIGS:
        raise HTTPException(status_code=404, detail="Unsupported EVM network")
    return _index_store().status(network_id)


@router.get("/{network_id}/address/{address}/indexed-native-transfers")
async def get_indexed_evm_native_transfers(
    network_id: str,
    address: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    if network_id not in EVM_NETWORK_CONFIGS:
        raise HTTPException(status_code=404, detail="Unsupported EVM network")
    try:
        normalized = EVMNetworkAdapter._validate_address(address)
        result = _index_store().address_activity(network_id, normalized, limit, offset)
        result["asset"] = EVM_NETWORK_CONFIGS[network_id].native_symbol
        for transfer in result["transfers"]:
            transfer["asset"] = EVM_NETWORK_CONFIGS[network_id].native_symbol
        return result
    except Exception as exc:
        _handle_provider_error(exc)


@router.get("/{network_id}/address/{address}/indexed-activity")
async def get_indexed_evm_wallet_activity(
    network_id: str,
    address: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    if network_id not in EVM_NETWORK_CONFIGS:
        raise HTTPException(status_code=404, detail="Unsupported EVM network")
    try:
        normalized = EVMNetworkAdapter._validate_address(address)
        result = _index_store().wallet_activity(network_id, normalized, limit, offset)
        for activity in result["activities"]:
            if activity["activity_type"] == "native":
                activity["asset"] = EVM_NETWORK_CONFIGS[network_id].native_symbol
        return result
    except Exception as exc:
        _handle_provider_error(exc)


@router.get("/{network_id}/index/transaction/{tx_hash}")
async def get_indexed_evm_transaction(network_id: str, tx_hash: str):
    if network_id not in EVM_NETWORK_CONFIGS:
        raise HTTPException(status_code=404, detail="Unsupported EVM network")
    try:
        normalized_hash = EVMNetworkAdapter._validate_tx_hash(tx_hash)
        result = _index_store().transaction_details(network_id, normalized_hash)
        if result is None:
            raise HTTPException(status_code=404, detail="Transaction is not present in the local index")
        return result
    except HTTPException:
        raise
    except Exception as exc:
        _handle_provider_error(exc)


@router.post("/{network_id}/index/next")
async def index_next_evm_activity(
    network_id: str,
    start_block: int | None = Query(None, ge=0),
    batch_size: int = Query(25, ge=1, le=100),
    confirmations: int = Query(12, ge=0, le=10000),
):
    adapter = _adapter(network_id)
    store = _index_store()
    try:
        return await EVMIndexer(adapter, store).index_next(
            start_block=start_block,
            batch_size=batch_size,
            confirmations=confirmations,
        )
    except Exception as exc:
        _handle_provider_error(exc)
