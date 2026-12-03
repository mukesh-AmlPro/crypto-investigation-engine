
from fastapi import APIRouter, HTTPException

from app.blockchain.registry import create_default_registry
from app.blockchain.networks import (
    get_initial_networks,
    get_planned_networks,
)

router = APIRouter(
    prefix="/networks",
    tags=["Blockchain Networks"],
)


@router.get("/initial")
def list_initial_networks():
    return {
        "networks": get_initial_networks()
    }


@router.get("/planned")
def list_planned_networks():
    return {
        "networks": get_planned_networks()
    }



@router.get("/available")
def list_configured_network_adapters():
    try:
        registry = create_default_registry()
    except ValueError:
        raise HTTPException(
            status_code=503,
            detail="One or more configured blockchain providers are invalid",
        )

    networks = registry.list_networks()
    return {
        "count": len(networks),
        "networks": networks,
        "status": "ready" if networks else "no_providers_configured",
    }
