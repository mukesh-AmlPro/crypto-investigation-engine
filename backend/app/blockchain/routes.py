
from fastapi import APIRouter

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
