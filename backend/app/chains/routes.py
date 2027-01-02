"""Unified multi-chain investigation API (all supported networks)."""
from fastapi import APIRouter, Depends, HTTPException, Path, Query

import re
from app import audit
from app.auth import get_current_user, require_roles
from app.roles import SUPER_ADMIN
from app.chains import capability_contracts, health
from app.chains.base import ChainError
from app.chains.registry import ALL_NETWORKS, ORDER, UnknownNetwork, all_networks, describe, get_adapter
from app.chains.validation import FORMAT_ONLY, InvalidAddress, detect, same_transaction, tx_hash_ok, validate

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
    from app.chains.registry import DISABLED
    disabled = [{"id": n, "name": describe(n)["name"], "runtime_status": "DISABLED",
                 "reason": "disabled by configuration (AMLPRO_DISABLED_NETWORKS); adapter code is kept"}
                for n in sorted(DISABLED)]
    return {"count": len(items), "networks": items, "disabled": disabled,
            "status_legend": {"DISABLED": "intentionally switched off by configuration","LIVE": "real source check succeeded", "PARTIAL": "works with limitations (key or by design)",
                              "DEGRADED": "source rate-limited or one or more capabilities failed",
                              "OFFLINE": "source unreachable during the latest check",
                              "UNVERIFIED": "not yet checked against a real source"}}


@router.get("/detect/{address}")
def detect_networks(address: str = ADDRESS):
    matches = detect(address)
    if re.fullmatch(r"0x[0-9a-fA-F]{40}", address.strip()):
        # A 0x + 40-hex address is an EVM address first: Ethereum, then the other EVM chains, then non-EVM chains
        # that also accept the format (NEAR ETH-implicit accounts, Aptos short addresses).
        def rank(n):
            return 0 if n == "ethereum" else 1 if describe(n).get("family") == "EVM" else 2
        matches = sorted(matches, key=rank)
    return {"address": address.strip(), "candidates": [
        {"id": n, "name": describe(n)["name"], "validation": "format_only" if n in FORMAT_ONLY else "checksum_or_format"}
        for n in matches],
        "notice": "Address format can match several chains (all EVM chains share one format). Choose the chain before querying."}


@router.get("/health")
def network_health():
    return {"items": health.load()}


@router.get("/health/history")
def network_health_history(network: str | None = Query(default=None, pattern=r"^[a-z0-9-]{2,40}$"),
                           limit: int = Query(default=20, ge=1, le=50),
                           _user=Depends(get_current_user)):
    if network and network not in ALL_NETWORKS:
        raise HTTPException(status_code=404, detail="Unsupported network")
    return {"items": health.load_history(network, limit), "jobs": health.load_job_history(limit)}


@router.post("/health/check")
async def run_health_check(network: str | None = Query(default=None, pattern=r"^[a-z0-9-]{2,40}$"),
                           user=Depends(require_roles(SUPER_ADMIN))):
    if network and network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    results = await health.run_check_job("admin_manual", [network] if network else None,
                                           retry_offline=True, retry_delay=5)
    audit.record_standalone("network.health_check", actor=user, details={"networks": len(results),
                                                                          "live": sum(r["status"] == "LIVE" for r in results)})
    return {"items": results}


@router.get("/capability-contracts")
def network_capability_contracts():
    """Public-safe structural adapter checks; no provider calls or secret material."""
    return capability_contracts.public_contract_matrix()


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
        return {"network": network, "address": address, "entered_address": address, "valid": False, "reason": str(exc)}
    return {"network": network, "address": normalised, "entered_address": address.strip(), "valid": True,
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
    if not tx_hash_ok(network, tx_hash):
        raise HTTPException(status_code=422, detail="This is not a transaction hash for the selected network")
    found = await _call(_adapter(network).transaction(tx_hash))
    if not same_transaction(tx_hash, found.get("tx_hash")):
        raise HTTPException(status_code=502, detail="The source answered with another transaction, so its answer is not shown. Try again later.")
    return found


@router.get("/{network}/block/{height}")
async def block_summary(network: str = NETWORK, height: int = Path(ge=0, le=2**53 - 1)):
    from app.intel.chain_check import block_state
    adapter = _adapter(network)
    block = await _call(adapter.block(height))
    return {**block, **await block_state(adapter, block)}
