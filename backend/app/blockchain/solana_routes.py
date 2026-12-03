import httpx
from fastapi import APIRouter, HTTPException, Query

from app.blockchain.adapters.solana import SolanaAdapter, SolanaRPCError


router = APIRouter(prefix="/solana", tags=["Solana Investigation"])


def _adapter() -> SolanaAdapter:
    try:
        return SolanaAdapter()
    except ValueError:
        raise HTTPException(status_code=503, detail="Solana RPC configuration is unavailable or invalid")


def _handle_error(exc: Exception):
    if isinstance(exc, HTTPException):
        raise exc
    if isinstance(exc, SolanaRPCError):
        raise HTTPException(status_code=502, detail="Solana RPC returned an error")
    if isinstance(exc, httpx.HTTPError):
        raise HTTPException(status_code=502, detail="Solana RPC connection failed")
    if isinstance(exc, ValueError):
        message = str(exc)
        if "not found" in message.lower():
            raise HTTPException(status_code=404, detail=message)
        raise HTTPException(status_code=400, detail=message)
    raise HTTPException(status_code=502, detail="Unexpected Solana provider error")


@router.get("/verify")
async def verify_solana_network():
    try:
        return await _adapter().verify_network()
    except Exception as exc:
        _handle_error(exc)


@router.get("/transaction/{signature}")
async def get_solana_transaction(signature: str):
    try:
        signature = SolanaAdapter._validate_signature(signature)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Solana transaction signature")
    try:
        return await _adapter().get_transaction(signature)
    except Exception as exc:
        _handle_error(exc)


@router.get("/balance/{address}")
async def get_solana_balance(address: str):
    try:
        SolanaAdapter.validate_solana_address(address)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Solana address")
    try:
        return await _adapter().get_balance(address)
    except Exception as exc:
        _handle_error(exc)


@router.get("/address/{address}/transactions")
async def get_solana_address_transactions(
    address: str,
    limit: int = Query(100, ge=1, le=100),
    before: str | None = Query(None, min_length=80, max_length=90),
):
    try:
        SolanaAdapter.validate_solana_address(address)
        if before is not None:
            SolanaAdapter._validate_signature(before)
        return await _adapter().get_transaction_signatures(address, limit, before)
    except Exception as exc:
        _handle_error(exc)


@router.get("/validate/{address}")
async def validate_solana_address(address: str):
    try:
        valid = SolanaAdapter.validate_solana_address(address)
    except ValueError:
        valid = False
    return {
        "network": "solana",
        "address": address,
        "valid": valid,
        "validation_type": "base58_public_key_length",
        "note": "Syntax validation only; it does not prove that the address has on-chain activity.",
    }
