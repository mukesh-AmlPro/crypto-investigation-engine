"""Unified multi-chain investigation API (all supported networks)."""
from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app import audit
from app.auth import get_current_user, require_roles
from app.roles import SUPER_ADMIN
from app.chains import health
from app.chains.base import ChainError
from app.chains.registry import ORDER, UnknownNetwork, all_networks, describe, get_adapter
from app.chains.validation import FORMAT_ONLY, InvalidAddress, detect, validate

router = APIRouter(prefix="/chains", tags=["Multi-chain investigation"])

NETWORK = Path(..., pattern=r"^[a-z0-9-]{2,40}$")
ADDRESS = Path(..., min_length=2, max_length=130)
TXHASH = Path(..., min_length=8, max_length=160, pattern=r"^[A-Za-z0-9_\-+/=:]+$")


def _adapter(network: str):
    try:
        return get_adapter(network)
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail=f"Unsupported network: {network}")


async def _call(coro):
    try:
        return await coro
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ChainError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})


@router.get("")
def list_networks():
    stored = health.load()
    items = []
    for info in all_networks():
        h = stored.get(info["id"])
        info["runtime_status"] = h["status"] if h else "UNVERIFIED"
        info["health"] = h
        items.append(info)
    return {"count": len(items), "networks": items,
            "status_legend": {"LIVE": "real source check succeeded", "PARTIAL": "works with limitations (key or by design)",
                              "DEGRADED": "source reachable but a capability failed", "UNAVAILABLE": "source unreachable",
                              "RATE_LIMITED": "free source limit reached during the check; retry later or add a key",
                              "UNVERIFIED": "not yet checked against a real source"}}


@router.get("/detect/{address}")
def detect_networks(address: str = ADDRESS):
    matches = detect(address)
    return {"address": address.strip(), "candidates": [
        {"id": n, "name": describe(n)["name"], "validation": "format_only" if n in FORMAT_ONLY else "checksum_or_format"}
        for n in matches],
        "notice": "Address format can match several chains (all EVM chains share one format). Choose the chain before querying."}


@router.get("/health")
def network_health():
    return {"items": health.load()}


@router.post("/health/check")
async def run_health_check(network: str | None = Query(default=None, pattern=r"^[a-z0-9-]{2,40}$"),
                           advanced: bool = Query(default=False),
                           user=Depends(require_roles(SUPER_ADMIN))):
    if network and network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    results = await health.check_all([network] if network else None, advanced=advanced)
    audit.record_standalone("network.health_check", actor=user, details={"networks": len(results),
                                                                          "live": sum(r["status"] == "LIVE" for r in results),
                                                                          "advanced_capability_probes": advanced})
    return {"items": results}


@router.get("/{network}")
def network_info(network: str = NETWORK):
    _adapter(network)
    info = describe(network)
    info["health"] = health.load().get(network)
    return info


@router.get("/{network}/validate/{address}")
def validate_address(network: str = NETWORK, address: str = ADDRESS):
    _adapter(network)
    try:
        normalised = validate(network, address)
    except InvalidAddress as exc:
        return {"network": network, "address": address, "valid": False, "reason": str(exc)}
    return {"network": network, "address": normalised, "valid": True,
            "validation": "format_only" if network in FORMAT_ONLY else "checksum_or_format"}


@router.get("/{network}/address/{address}/balance")
async def address_balance(network: str = NETWORK, address: str = ADDRESS):
    return await _call(_adapter(network).balance(address))


@router.get("/{network}/address/{address}/history")
async def address_history(network: str = NETWORK, address: str = ADDRESS,
                          limit: int = Query(default=50, ge=1, le=200),
                          cursor: str | None = Query(default=None, max_length=2000)):
    return await _call(_adapter(network).history(address, limit, cursor))


@router.get("/{network}/tx/{tx_hash}")
async def transaction(network: str = NETWORK, tx_hash: str = TXHASH):
    return await _call(_adapter(network).transaction(tx_hash))
