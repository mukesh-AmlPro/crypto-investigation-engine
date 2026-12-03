import httpx
from fastapi import APIRouter, HTTPException, Query

from app.blockchain.adapters.xrpl import XRPLAdapter, XRPLRPCError


router = APIRouter(prefix="/xrp-ledger", tags=["XRP Ledger Investigation"])


def _adapter() -> XRPLAdapter:
    try:
        return XRPLAdapter()
    except ValueError:
        raise HTTPException(status_code=503, detail="XRP Ledger RPC configuration is unavailable or invalid")


def _handle_error(exc: Exception):
    if isinstance(exc, HTTPException):
        raise exc
    if isinstance(exc, XRPLRPCError):
        if exc.error in {"actNotFound", "txnNotFound"}:
            raise HTTPException(status_code=404, detail="XRP Ledger account or transaction was not found")
        raise HTTPException(status_code=502, detail="XRP Ledger RPC returned an error")
    if isinstance(exc, httpx.HTTPError):
        raise HTTPException(status_code=502, detail="XRP Ledger RPC connection failed")
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc))
    raise HTTPException(status_code=502, detail="Unexpected XRP Ledger provider error")


@router.get("/verify")
async def verify_xrpl_network():
    try:
        return await _adapter().verify_network()
    except Exception as exc:
        _handle_error(exc)


@router.get("/balance/{address}")
async def get_xrpl_balance(address: str):
    try:
        XRPLAdapter.validate_xrp_address(address)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid XRP Ledger classic address")
    try:
        return await _adapter().get_balance(address)
    except Exception as exc:
        _handle_error(exc)


@router.get("/address/{address}/transactions")
async def get_xrpl_address_transactions(
    address: str,
    limit: int = Query(100, ge=1, le=200),
    marker: str | None = Query(None, max_length=2048),
):
    try:
        XRPLAdapter.validate_xrp_address(address)
        return await _adapter().get_account_transactions(address, limit, marker)
    except Exception as exc:
        _handle_error(exc)


@router.get("/transaction/{tx_hash}")
async def get_xrpl_transaction(tx_hash: str):
    try:
        tx_hash = XRPLAdapter._validate_tx_hash(tx_hash)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid XRP Ledger transaction hash")
    try:
        return await _adapter().get_transaction(tx_hash)
    except Exception as exc:
        _handle_error(exc)


@router.get("/validate/{address}")
async def validate_xrpl_address(address: str):
    try:
        valid = XRPLAdapter.validate_xrp_address(address)
    except ValueError:
        valid = False
    return {
        "network": "xrp-ledger",
        "address": address,
        "valid": valid,
        "validation_type": "ripple_base58check",
        "note": "Classic address syntax only; X-addresses are not accepted by this endpoint.",
    }
