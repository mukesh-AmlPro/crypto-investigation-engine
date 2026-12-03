import httpx
from fastapi import APIRouter, HTTPException, Query

from app.blockchain.tron_history import TronHistoryClient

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


@router.get("/address/{address}/history")
async def get_tron_address_history(
    address: str,
    limit: int = Query(default=50, ge=1, le=200),
    native_fingerprint: str | None = Query(default=None, max_length=2048),
    trc20_fingerprint: str | None = Query(default=None, max_length=2048),
    only_confirmed: bool = True,
):
    try:
        TronAdapter.validate_tron_address(address)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid TRON address")
    adapter = get_tron_adapter()
    if not adapter.history_base_url:
        raise HTTPException(
            status_code=503,
            detail="TRON history provider is not configured",
        )
    try:
        return await TronHistoryClient(adapter).get_address_history(
            address=address,
            limit=limit,
            native_fingerprint=native_fingerprint,
            trc20_fingerprint=trc20_fingerprint,
            only_confirmed=only_confirmed,
        )
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="TRON history provider request failed")
    except ValueError:
        raise HTTPException(status_code=502, detail="TRON history provider returned invalid data")
    except Exception:
        raise HTTPException(status_code=502, detail="TRON wallet history retrieval failed")
