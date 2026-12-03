import httpx
from fastapi import APIRouter, HTTPException

from app.blockchain.adapters.tron import (
    TronAdapter,
    TronTransactionNotFound,
)


router = APIRouter(prefix="/tron", tags=["TRON Investigation"])


def get_tron_adapter() -> TronAdapter:
    try:
        return TronAdapter()
    except ValueError:
        raise HTTPException(
            status_code=503,
            detail="TRON API configuration is unavailable or invalid",
        )


@router.get("/transaction/{tx_hash}")
async def get_tron_transaction(tx_hash: str):
    try:
        tx_hash = TronAdapter._validate_tx_hash(tx_hash)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid TRON transaction ID")
    adapter = get_tron_adapter()
    try:
        return await adapter.get_transaction(tx_hash)
    except TronTransactionNotFound:
        raise HTTPException(status_code=404, detail="TRON transaction was not found")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="TRON API connection failed")
    except Exception:
        raise HTTPException(status_code=502, detail="TRON API returned invalid transaction data")


@router.get("/balance/{address}")
async def get_tron_balance(address: str):
    try:
        TronAdapter.validate_tron_address(address)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid TRON address")
    adapter = get_tron_adapter()
    try:
        return await adapter.get_balance(address)
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="TRON API connection failed")
    except Exception:
        raise HTTPException(status_code=502, detail="TRON balance retrieval failed")


@router.get("/validate/{address}")
async def validate_tron_address(address: str):
    try:
        valid = TronAdapter.validate_tron_address(address)
    except ValueError:
        valid = False
    return {
        "network": "tron",
        "address": address,
        "valid": valid,
        "validation_type": "base58check",
    }
