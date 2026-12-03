
from fastapi import APIRouter, HTTPException

from app.blockchain.adapters.bitcoin import BitcoinAdapter, BitcoinRPCError

router = APIRouter(
    prefix="/bitcoin",
    tags=["Bitcoin Investigation"],
)


def get_bitcoin_adapter() -> BitcoinAdapter:
    try:
        return BitcoinAdapter()
    except ValueError as error:
        raise HTTPException(
            status_code=503,
            detail=str(error),
        )


@router.get("/transaction/{tx_hash}")
async def get_bitcoin_transaction(tx_hash: str):
    adapter = get_bitcoin_adapter()

    try:
        return await adapter.get_transaction(tx_hash)

    except BitcoinRPCError as error:
        raise HTTPException(
            status_code=502,
            detail=error.message,
        )

    except Exception as error:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin transaction retrieval failed",
        )


@router.get("/balance/{address}")
async def get_bitcoin_balance(address: str):
    adapter = get_bitcoin_adapter()

    try:
        return await adapter.get_balance(address)

    except BitcoinRPCError as error:
        raise HTTPException(
            status_code=502,
            detail=error.message,
        )

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin balance retrieval failed",
        )


@router.get("/validate/{address}")
async def validate_bitcoin_address(address: str):
    adapter = get_bitcoin_adapter()

    try:
        is_valid = await adapter.validate_address(address)

        return {
            "network": "bitcoin",
            "address": address,
            "valid": is_valid,
        }

    except BitcoinRPCError as error:
        raise HTTPException(
            status_code=502,
            detail=error.message,
        )
