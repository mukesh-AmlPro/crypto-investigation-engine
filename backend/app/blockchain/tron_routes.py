import httpx
import sqlite3
from fastapi import APIRouter, HTTPException, Query

from app.blockchain.tron_history import TronHistoryClient
from app.blockchain.tron_indexer import TronIndexStore, TronIndexer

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



def _tron_index_store() -> TronIndexStore:
    try:
        return TronIndexStore()
    except (OSError, RuntimeError, sqlite3.Error):
        raise HTTPException(status_code=503, detail="TRON index storage is unavailable")


def _handle_tron_index_error(exc: Exception):
    if isinstance(exc, HTTPException):
        raise exc
    if isinstance(exc, sqlite3.Error):
        raise HTTPException(status_code=503, detail="TRON index storage is unavailable")
    if isinstance(exc, (httpx.HTTPError, ValueError)):
        raise HTTPException(status_code=502, detail="TRON provider request failed or returned invalid data")
    raise HTTPException(status_code=502, detail="Unexpected TRON indexer error")


@router.post("/index/blocks")
async def index_tron_blocks(
    from_block: int = Query(..., ge=0),
    to_block: int = Query(..., ge=0),
):
    adapter = get_tron_adapter()
    try:
        return await TronIndexer(adapter, _tron_index_store()).index_range(from_block, to_block)
    except Exception as exc:
        _handle_tron_index_error(exc)


@router.post("/index/next")
async def index_next_tron_blocks(
    start_block: int | None = Query(None, ge=0),
    batch_size: int = Query(10, ge=1, le=100),
    confirmations: int = Query(20, ge=0, le=10000),
):
    adapter = get_tron_adapter()
    try:
        return await TronIndexer(adapter, _tron_index_store()).index_next(
            start_block=start_block, batch_size=batch_size, confirmations=confirmations
        )
    except Exception as exc:
        _handle_tron_index_error(exc)


@router.get("/index/status")
async def get_tron_index_status():
    return _tron_index_store().status()


@router.get("/address/{address}/indexed-activity")
async def get_indexed_tron_wallet_activity(
    address: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    try:
        TronAdapter.validate_tron_address(address)
        return _tron_index_store().wallet_activity(address, limit, offset)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid TRON address")
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="TRON index storage is unavailable")
