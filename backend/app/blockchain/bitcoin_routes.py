from fastapi import APIRouter, HTTPException

from app.blockchain.adapters.bitcoin import (
    BitcoinAdapter,
    BitcoinRPCError,
)


router = APIRouter(
    prefix="/bitcoin",
    tags=["Bitcoin Investigation"],
)


def get_bitcoin_adapter() -> BitcoinAdapter:
    try:
        return BitcoinAdapter()

    except ValueError:
        raise HTTPException(
            status_code=503,
            detail="Bitcoin RPC configuration is unavailable",
        )


@router.get("/transaction/{tx_hash}")
async def get_bitcoin_transaction(tx_hash: str):

    if not tx_hash.strip():
        raise HTTPException(
            status_code=400,
            detail="Transaction hash is required",
        )

    adapter = get_bitcoin_adapter()

    try:
        return await adapter.get_transaction(tx_hash)

    except BitcoinRPCError:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin transaction retrieval failed",
        )

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin RPC service error",
        )


@router.get("/balance/{address}")
async def get_bitcoin_balance(address: str):

    if not address.strip():
        raise HTTPException(
            status_code=400,
            detail="Bitcoin address is required",
        )

    adapter = get_bitcoin_adapter()

    try:
        return await adapter.get_balance(address)

    except BitcoinRPCError:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin balance retrieval failed",
        )

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin RPC service error",
        )


@router.get("/validate/{address}")
async def validate_bitcoin_address(address: str):

    if not address.strip():
        raise HTTPException(
            status_code=400,
            detail="Bitcoin address is required",
        )

    adapter = get_bitcoin_adapter()

    try:
        is_valid = await adapter.validate_address(address)

        return {
            "network": "bitcoin",
            "address": address,
            "valid": is_valid,
        }

    except BitcoinRPCError:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin address validation failed",
        )

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin RPC service error",
        )
