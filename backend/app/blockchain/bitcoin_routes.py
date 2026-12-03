import httpx
from fastapi import APIRouter, HTTPException, Query

from app.blockchain.adapters.bitcoin import BitcoinAdapter, BitcoinRPCError
from app.blockchain.esplora_history import EsploraHistoryClient
from app.blockchain.wallet_profile import build_bitcoin_address_profile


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
            detail="Bitcoin RPC configuration is unavailable or invalid",
        )


@router.get("/transaction/{tx_hash}")
async def get_bitcoin_transaction(tx_hash: str):
    try:
        normalized_hash = BitcoinAdapter._validate_tx_hash(tx_hash)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Bitcoin transaction hash")

    adapter = get_bitcoin_adapter()
    try:
        return await adapter.get_transaction(normalized_hash)
    except BitcoinRPCError:
        raise HTTPException(status_code=502, detail="Bitcoin transaction retrieval failed")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Bitcoin RPC connection failed")
    except (ValueError, RuntimeError):
        raise HTTPException(status_code=502, detail="Bitcoin transaction response was invalid")
    except Exception:
        raise HTTPException(status_code=502, detail="Unexpected Bitcoin RPC service error")


@router.get("/balance/{address}")
async def get_bitcoin_balance(address: str):
    if not address or not address.strip():
        raise HTTPException(status_code=400, detail="Bitcoin address is required")

    adapter = get_bitcoin_adapter()
    try:
        return await adapter.get_balance(address.strip())
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Bitcoin address or balance request")
    except BitcoinRPCError:
        raise HTTPException(status_code=502, detail="Bitcoin balance retrieval failed")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Bitcoin RPC connection failed")
    except RuntimeError:
        raise HTTPException(status_code=502, detail="Bitcoin UTXO scan was unsuccessful")
    except Exception:
        raise HTTPException(status_code=502, detail="Unexpected Bitcoin RPC service error")


@router.get("/validate/{address}")
async def validate_bitcoin_address(address: str):
    if not address or not address.strip():
        raise HTTPException(status_code=400, detail="Bitcoin address is required")

    adapter = get_bitcoin_adapter()
    try:
        is_valid = await adapter.validate_address(address.strip())
        return {
            "network": "bitcoin",
            "address": address.strip(),
            "valid": is_valid,
        }
    except BitcoinRPCError:
        raise HTTPException(status_code=502, detail="Bitcoin address validation failed")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Bitcoin RPC connection failed")
    except Exception:
        raise HTTPException(status_code=502, detail="Unexpected Bitcoin RPC service error")



@router.get("/address/{address}/transactions")
async def get_bitcoin_address_transactions(
    address: str,
    limit: int = Query(default=50, ge=1, le=500),
):
    if not address or not address.strip():
        raise HTTPException(status_code=400, detail="Bitcoin address is required")

    try:
        history_client = EsploraHistoryClient()
    except ValueError:
        raise HTTPException(
            status_code=503,
            detail="Bitcoin address-history provider is not configured correctly",
        )

    try:
        transactions = await history_client.get_address_transactions(
            address.strip(),
            limit=limit,
        )
        return {
            "network": "bitcoin",
            "address": address.strip(),
            "count": len(transactions),
            "transactions": transactions,
            "source": "configured_esplora_provider",
        }
    except httpx.HTTPError:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin address-history provider request failed",
        )
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin address-history provider returned invalid data",
        )



@router.get("/address/{address}/profile")
async def get_bitcoin_address_profile(
    address: str,
    limit: int = Query(default=100, ge=1, le=500),
):
    if not address or not address.strip():
        raise HTTPException(status_code=400, detail="Bitcoin address is required")

    try:
        history_client = EsploraHistoryClient()
    except ValueError:
        raise HTTPException(
            status_code=503,
            detail="Bitcoin address-history provider is not configured correctly",
        )

    try:
        transactions = await history_client.get_address_transactions(
            address.strip(),
            limit=limit,
        )
        return build_bitcoin_address_profile(
            address.strip(),
            transactions,
            requested_limit=limit,
        )
    except httpx.HTTPError:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin address-history provider request failed",
        )
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Bitcoin address profile could not be generated from provider data",
        )
