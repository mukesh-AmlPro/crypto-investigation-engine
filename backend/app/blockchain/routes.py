from fastapi import APIRouter, Body, HTTPException

from app.blockchain.registry import create_default_registry
from app.blockchain.networks import (
    get_initial_networks,
    get_network_catalog,
    get_planned_networks,
)
from app.blockchain.address_detection import detect_address_networks

router = APIRouter(
    prefix="/networks",
    tags=["Blockchain Networks"],
)


@router.get("/catalog")
def list_network_catalog():
    networks = get_network_catalog()
    return {
        "count": len(networks),
        "implemented_count": sum(item["adapter_implemented"] for item in networks),
        "planned_count": sum(not item["adapter_implemented"] for item in networks),
        "networks": networks,
    }


@router.post("/detect")
def detect_network(address: str = Body(..., embed=True, min_length=1, max_length=128)):
    try:
        return detect_address_networks(address)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/initial")
def list_initial_networks():
    return {"networks": get_initial_networks()}


@router.get("/planned")
def list_planned_networks():
    return {"networks": get_planned_networks()}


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
        "status": "configured" if networks else "no_providers_configured",
        "note": "Provider configuration is checked; live RPC reachability is not probed.",
    }
