
from fastapi import APIRouter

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
        return {
            "count": 0,
            "networks": [],
            "status": "configuration_error",
        }

    networks = registry.list_networks()
    return {
        "count": len(networks),
        "networks": networks,
        "status": "ready" if networks else "no_providers_configured",
    }
