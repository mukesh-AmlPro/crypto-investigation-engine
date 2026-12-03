import httpx
from fastapi import APIRouter, HTTPException, Query

from app.blockchain.adapters.evm import EVMNetworkAdapter
from app.blockchain.evm_networks import EVM_NETWORK_CONFIGS
from app.blockchain.adapters.ethereum import EthereumRPCError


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
    if isinstance(exc, ValueError) and "chain mismatch" in str(exc):
        raise HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, (EthereumRPCError, httpx.HTTPError, ValueError)):
        raise HTTPException(status_code=502, detail="EVM RPC request failed or returned invalid data")
    raise HTTPException(status_code=502, detail="Unexpected EVM provider error")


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
