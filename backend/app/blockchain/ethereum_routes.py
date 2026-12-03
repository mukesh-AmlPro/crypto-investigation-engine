import httpx
from fastapi import APIRouter, HTTPException

from app.blockchain.adapters.ethereum import (
    EthereumAdapter,
    EthereumRPCError,
    EthereumTransactionNotFound,
)


router = APIRouter(prefix="/ethereum", tags=["Ethereum Investigation"])


def get_ethereum_adapter() -> EthereumAdapter:
    try:
        return EthereumAdapter()
    except ValueError:
        raise HTTPException(
            status_code=503,
            detail="Ethereum RPC configuration is unavailable or invalid",
        )


@router.get("/transaction/{tx_hash}")
async def get_ethereum_transaction(tx_hash: str):
    try:
        tx_hash = EthereumAdapter._validate_tx_hash(tx_hash)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Ethereum transaction hash")
    adapter = get_ethereum_adapter()
    try:
        return await adapter.get_transaction(tx_hash)
    except EthereumTransactionNotFound:
        raise HTTPException(status_code=404, detail="Ethereum transaction was not found")
    except ValueError:
        raise HTTPException(status_code=502, detail="Ethereum RPC returned invalid transaction data")
    except EthereumRPCError:
        raise HTTPException(status_code=502, detail="Ethereum RPC transaction lookup failed")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Ethereum RPC connection failed")
    except Exception:
        raise HTTPException(status_code=502, detail="Unexpected Ethereum RPC service error")


@router.get("/balance/{address}")
async def get_ethereum_balance(address: str):
    try:
        EthereumAdapter._validate_address(address)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Ethereum address")
    adapter = get_ethereum_adapter()
    try:
        return await adapter.get_balance(address)
    except EthereumRPCError:
        raise HTTPException(status_code=502, detail="Ethereum balance retrieval failed")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Ethereum RPC connection failed")
    except Exception:
        raise HTTPException(status_code=502, detail="Unexpected Ethereum RPC service error")


@router.get("/validate/{address}")
async def validate_ethereum_address(address: str):
    try:
        EthereumAdapter._validate_address(address)
        valid = True
    except ValueError:
        valid = False
    return {
        "network": "ethereum",
        "address": address,
        "valid": valid,
        "validation_type": "address_syntax_only",
    }
