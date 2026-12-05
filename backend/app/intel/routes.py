"""Investigation intelligence API: wallet profile, transaction investigation,
tracing, cross-chain correlation, sanctions, reports and data transparency."""
import re

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user, require_roles
from app.roles import SUPER_ADMIN
from app.chains.base import ChainError, now_iso
from app.chains.evm import EVMChain
from app.chains.registry import ORDER, UnknownNetwork, all_networks, get_adapter
from app.chains.validation import InvalidAddress
from app.db import connect
from app.intel import crosschain, incidents, reports, risk, sanctions
from app.intel.labels import labels_for
from app.intel.profile import build_profile, summarise
from app.intel.trace import trace as run_trace
from app.intel.evm_execution import trace_evm_execution
from app.intel.evm_transaction_evidence import build_transaction_evidence
from app.intel.evm_balance_delta import trace_evm_balance_delta
from app.intel.evm_contract import inspect_contract

router = APIRouter(prefix="/intel", tags=["Investigation intelligence"])
router.include_router(incidents.router)
NET = Path(..., pattern=r"^[a-z0-9-]{2,40}$")


def _lending_risk_pair(event: dict) -> tuple[str | None, str | None]:
    kind = event.get("event_type")
    if kind in ("Supply", "Borrow"):
        return event.get("user"), event.get("on_behalf_of")
    if kind == "Withdraw":
        return event.get("user"), event.get("recipient")
    if kind == "Repay":
        return event.get("repayer"), event.get("user")
    if kind == "LiquidationCall":
        return event.get("liquidator"), event.get("user")
    if kind in ("CompoundSupply", "CompoundWithdraw", "CompoundSupplyCollateral", "CompoundWithdrawCollateral"):
        return event.get("from_address"), event.get("to_address")
    if kind in ("CompoundAbsorbDebt", "CompoundAbsorbCollateral"):
        return event.get("absorber"), event.get("borrower")
    return None, None


async def _guard(coro):
    try:
        return await coro
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail="Unsupported network")
    except (InvalidAddress, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ChainError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})


@router.get("/wallet/{network}/{address}")
async def wallet_intelligence(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                              pages: int = Query(default=2, ge=1, le=6), user=Depends(get_current_user)):
    return await _guard(build_profile(network, address, pages, user.get("tenant_id", "default")))


@router.get("/wallet/{network}/{address}/transfers.csv")
async def wallet_csv(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                     pages: int = Query(default=2, ge=1, le=6), user=Depends(get_current_user)):
    profile = await _guard(build_profile(network, address, pages, user.get("tenant_id", "default")))
    body = reports.transfers_csv(profile)
    return Response(body, media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="amlpro-{network}-transfers.csv"',
        "X-Content-SHA256": reports.hashlib.sha256(body.encode()).hexdigest()})


@router.get("/tx/{network}/{tx_hash}")
async def transaction_investigation(network: str = NET, tx_hash: str = Path(..., min_length=8, max_length=160),
                                    user=Depends(get_current_user)):
    adapter = get_adapter(network)
    tx = await _guard(adapter.transaction(tx_hash))
    parties = sorted({p for t in tx["transfers"] for p in (t.get("from_address"), t.get("to_address")) if p} |
                     {p for t in tx.get("nft_transfers", []) for p in (t.get("from_address"), t.get("to_address")) if p} |
                     {e.get("mailbox_contract") for e in tx.get("bridge_messages", []) if e.get("mailbox_contract")} |
                     {p for a in tx.get("token_approvals", []) for p in (a.get("owner"), a.get("operator")) if p} |
                     {p for s in tx.get("defi_swaps", []) for p in (
                         s.get("sender"), s.get("recipient"), s.get("pool"), s.get("pool_manager"),
                         s.get("token0_address") if not s.get("token0_is_native") else None,
                         s.get("token1_address") if not s.get("token1_is_native") else None
                     ) if p} |
                     {p for e in tx.get("defi_liquidity_events", []) for p in (e.get("sender"), e.get("pool_manager")) if p} |
                     {p for e in tx.get("defi_pool_initializations", []) for p in (
                         e.get("pool_manager"), e.get("currency0"), e.get("currency1"), e.get("hooks")
                     ) if p and p != "0x0000000000000000000000000000000000000000"} |
                     {p for e in tx.get("lending_events", []) for p in (
                         e.get("pool_contract"), e.get("reserve_address"), e.get("collateral_asset_address"),
                         e.get("debt_asset_address"), e.get("asset_address"), e.get("user"), e.get("on_behalf_of"),
                         e.get("recipient"), e.get("repayer"), e.get("liquidator"),
                         e.get("from_address"), e.get("to_address"), e.get("absorber"), e.get("borrower")) if p} |
                     {p for e in tx.get("vault_events", []) for p in (
                         e.get("vault_contract"), e.get("sender"), e.get("owner"), e.get("receiver")) if p} |
                     {p for e in tx.get("balancer_liquidity_events", []) for p in (
                         e.get("vault"), e.get("liquidity_provider"), e.get("asset_manager"), e.get("token_address")) if p} |
                     ({tx["from"]} if tx.get("from") else set()) | ({tx["to"]} if tx.get("to") else set()))
    with connect() as db:
        screens = {p: sanctions.screen_address(db, network, p) for p in parties}
        labels = labels_for(db, network, parties, user.get("tenant_id", "default"))
        dataset = sanctions.dataset_available(db)
        incident_matches = incidents.accepted_for_tx_hash(db, network, tx_hash)
        incident_matches += incidents.accepted_for_addresses(db, network, parties)
    incident_by_id = {item["id"]: item for item in incident_matches}
    tx["incident_matches"] = list(incident_by_id.values())
    tx["parties"] = [{"address": p, "sanctions": screens[p]["classification"], "labels": labels.get(p, [])} for p in parties]
    tx["risk"] = risk.transaction_risk(tx["transfers"] + tx.get("nft_transfers", []) + [
        {"from_address": a.get("owner"), "to_address": a.get("operator")} for a in tx.get("token_approvals", [])
    ] + [
        {"from_address": s.get("sender"), "to_address": s.get("recipient") or s.get("pool_manager")} for s in tx.get("defi_swaps", [])
    ] + [
        {"from_address": e.get("sender"), "to_address": e.get("pool_manager")}
        for e in tx.get("defi_liquidity_events", [])
    ] + [
        {"from_address": _lending_risk_pair(e)[0], "to_address": _lending_risk_pair(e)[1]}
        for e in tx.get("lending_events", [])
    ] + [
        {"from_address": e.get("from_address"), "to_address": e.get("to_address")}
        for e in tx.get("vault_events", [])
    ] + [
        {"from_address": e.get("liquidity_provider") or e.get("asset_manager"), "to_address": e.get("vault")}
        for e in tx.get("balancer_liquidity_events", [])
    ], screens) if dataset else {
        "band": "Insufficient data", "explanation": "No sanctions dataset ingested yet.", "disclaimer": risk.DISCLAIMER}
    if isinstance(adapter, EVMChain):
        tx["evidence_index"] = build_transaction_evidence(tx)
    return tx


@router.get("/contract/{network}/{address}")
async def contract_intelligence(
    network: str = NET,
    address: str = Path(..., min_length=2, max_length=130),
    user=Depends(get_current_user),
):
    """Read-only EVM bytecode, token metadata and standardized proxy evidence."""
    result = await _guard(inspect_contract(network, address))
    audit.record_standalone(
        "contract.intelligence_inspected",
        actor=user,
        target_type="contract",
        target_id=f"{network}:{result['address']}",
        details={"is_contract": result["is_contract"], "proxy_detected": result.get("proxy", {}).get("detected", False)},
    )
    return result


@router.get("/pool-history/{network}/{pool_manager}/{pool_id}")
async def evm_v4_pool_history(
    network: str = NET,
    pool_manager: str = Path(..., min_length=42, max_length=42),
    pool_id: str = Path(..., min_length=66, max_length=66),
    from_block: int = Query(..., ge=0),
    to_block: int = Query(..., ge=0),
    user=Depends(get_current_user),
):
    """Bounded read-only V4 pool history by PoolManager address and opaque pool ID."""
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", pool_manager):
        raise HTTPException(status_code=422, detail="Invalid PoolManager address")
    if not re.fullmatch(r"0x[0-9a-fA-F]{64}", pool_id):
        raise HTTPException(status_code=422, detail="Pool ID must be a 32-byte hex value")
    if to_block < from_block or to_block - from_block + 1 > 2000:
        raise HTTPException(status_code=422, detail="Block range must be ordered and no wider than 2,000 blocks")

    try:
        adapter = get_adapter(network)
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail="Unsupported network")
    if not isinstance(adapter, EVMChain):
        raise HTTPException(status_code=400, detail="V4 pool history is available for EVM networks only")

    from app.intel.evm_defi import (
        V4_SWAP_TOPIC, V4_MODIFY_LIQUIDITY_TOPIC, V4_INITIALIZE_TOPIC,
        decode_dex_swap_logs, decode_v4_liquidity_logs, decode_v4_pool_initializations,
        attach_v4_pool_initializations,
    )

    raw_logs = await _guard(adapter.rpc(
        "eth_getLogs",
        [{
            "address": pool_manager.lower(),
            "fromBlock": hex(from_block),
            "toBlock": hex(to_block),
            "topics": [[V4_SWAP_TOPIC, V4_MODIFY_LIQUIDITY_TOPIC, V4_INITIALIZE_TOPIC], pool_id.lower()],
        }],
        cache=False,
    ))
    if not isinstance(raw_logs, list):
        raise HTTPException(status_code=502, detail="RPC provider returned an invalid logs response")

    max_logs = 500
    logs = raw_logs[:max_logs]
    provider_truncated = len(raw_logs) > max_logs
    swaps = decode_dex_swap_logs(logs, max_logs=max_logs, max_items=250)
    liquidity = decode_v4_liquidity_logs(logs, max_logs=max_logs, max_items=250)
    initializations = decode_v4_pool_initializations(logs, max_logs=max_logs, max_items=250)
    linked = attach_v4_pool_initializations(
        swaps["swaps"], initializations["pool_initializations"],
        resolution_status="pool_history_initialize_event",
    )

    zero = "0x0000000000000000000000000000000000000000"
    parties = {pool_manager.lower()}
    for row in swaps["swaps"]:
        parties.update(p for p in (
            row.get("sender"), row.get("recipient"), row.get("token0_address"), row.get("token1_address")
        ) if p and p.lower() != zero)
    for row in liquidity["liquidity_events"]:
        if row.get("sender"):
            parties.add(row["sender"])
    for row in initializations["pool_initializations"]:
        parties.update(p for p in (row.get("currency0"), row.get("currency1"), row.get("hooks")) if p and p.lower() != zero)

    with connect() as db:
        screens = {address: sanctions.screen_address(db, network, address) for address in parties}
        labels = labels_for(db, network, parties, user.get("tenant_id", "default"))

    truncated = provider_truncated or swaps["summary"]["truncated"] or liquidity["summary"]["truncated"] or initializations["summary"]["truncated"]
    audit.record_standalone(
        "defi.v4_pool_history_inspected",
        actor=user,
        target_type="defi_pool",
        target_id=f"{network}:{pool_manager.lower()}:{pool_id.lower()}",
        details={
            "from_block": from_block, "to_block": to_block,
            "logs_returned": len(raw_logs), "logs_inspected": len(logs),
            "swap_count": len(swaps["swaps"]),
            "liquidity_event_count": len(liquidity["liquidity_events"]),
            "initialization_count": len(initializations["pool_initializations"]),
            "v4_currency_links": linked, "truncated": truncated,
        },
    )
    return {
        "network": network,
        "pool_manager": pool_manager.lower(),
        "pool_id": pool_id.lower(),
        "from_block": from_block,
        "to_block": to_block,
        "logs_inspected": len(logs),
        "logs_returned_by_provider": len(raw_logs),
        "truncated": truncated,
        "swaps": swaps["swaps"],
        "liquidity_events": liquidity["liquidity_events"],
        "pool_initializations": initializations["pool_initializations"],
        "currency_links_from_initialization_events": linked,
        "coverage": [
            {"section": "swaps", **swaps["summary"]},
            {"section": "liquidity_modifications", **liquidity["summary"]},
            {"section": "pool_initializations", **initializations["summary"]},
        ],
        "parties": [
            {"address": address, "sanctions": screens[address]["classification"], "labels": labels.get(address, [])}
            for address in sorted(parties)
        ],
        "interpretation": "Bounded PoolManager receipt-log history for one pool ID. Event ABI compatibility does not authenticate the contract. This is not a complete pool state, LP ownership ledger, token balance history, price feed or USD valuation.",
    }


@router.get("/balancer-pool-history/{network}/{vault}/{pool_id}")
async def balancer_v2_pool_history(
    network: str = NET,
    vault: str = Path(..., min_length=42, max_length=42),
    pool_id: str = Path(..., min_length=66, max_length=66),
    from_block: int = Query(..., ge=0),
    to_block: int = Query(..., ge=0),
    user=Depends(get_current_user),
):
    """Bounded read-only Balancer V2 Vault history for one pool ID."""
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", vault):
        raise HTTPException(status_code=422, detail="Invalid Balancer Vault address")
    if not re.fullmatch(r"0x[0-9a-fA-F]{64}", pool_id):
        raise HTTPException(status_code=422, detail="Pool ID must be a 32-byte hex value")
    if to_block < from_block or to_block - from_block + 1 > 2000:
        raise HTTPException(status_code=422, detail="Block range must be ordered and no wider than 2,000 blocks")

    try:
        adapter = get_adapter(network)
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail="Unsupported network")
    if not isinstance(adapter, EVMChain):
        raise HTTPException(status_code=400, detail="Balancer V2 pool history is available for EVM networks only")

    from app.intel.evm_defi import BALANCER_V2_SWAP_TOPIC, decode_dex_swap_logs
    from app.intel.evm_balancer import (
        POOL_BALANCE_CHANGED_TOPIC, POOL_BALANCE_MANAGED_TOPIC,
        POOL_REGISTERED_TOPIC, TOKENS_REGISTERED_TOPIC, TOKENS_DEREGISTERED_TOPIC,
        decode_balancer_v2_liquidity_logs, decode_balancer_v2_registry_logs,
    )
    topics = [
        BALANCER_V2_SWAP_TOPIC,
        POOL_BALANCE_CHANGED_TOPIC,
        POOL_BALANCE_MANAGED_TOPIC,
        POOL_REGISTERED_TOPIC,
        TOKENS_REGISTERED_TOPIC,
        TOKENS_DEREGISTERED_TOPIC,
    ]
    raw_logs = await _guard(adapter.rpc(
        "eth_getLogs",
        [{
            "address": vault.lower(),
            "fromBlock": hex(from_block),
            "toBlock": hex(to_block),
            "topics": [topics, pool_id.lower()],
        }],
        cache=False,
    ))
    if not isinstance(raw_logs, list):
        raise HTTPException(status_code=502, detail="RPC provider returned an invalid logs response")

    max_logs = 500
    logs = raw_logs[:max_logs]
    provider_truncated = len(raw_logs) > max_logs
    swaps = decode_dex_swap_logs(logs, max_logs=max_logs, max_items=250)
    liquidity = decode_balancer_v2_liquidity_logs(logs, max_logs=max_logs, max_items=250)
    registry = decode_balancer_v2_registry_logs(logs, max_logs=max_logs, max_items=250)

    zero = "0x0000000000000000000000000000000000000000"
    parties = {vault.lower()}
    for row in swaps["swaps"]:
        parties.update(p for p in (row.get("token0_address"), row.get("token1_address")) if p and p.lower() != zero)
    for row in liquidity["events"]:
        parties.update(p for p in (
            row.get("liquidity_provider"), row.get("asset_manager"), row.get("token_address")
        ) if p and p.lower() != zero)
    for row in registry["events"]:
        parties.update(p for p in (
            row.get("pool_address"), *(row.get("tokens") or []), *(row.get("asset_managers") or [])
        ) if p and p.lower() != zero)

    with connect() as db:
        screens = {address: sanctions.screen_address(db, network, address) for address in parties}
        labels = labels_for(db, network, parties, user.get("tenant_id", "default"))

    truncated = (
        provider_truncated or swaps["summary"]["truncated"]
        or liquidity["summary"]["truncated"] or registry["summary"]["truncated"]
    )
    audit.record_standalone(
        "defi.balancer_v2_pool_history_inspected",
        actor=user,
        target_type="defi_pool",
        target_id=f"{network}:{vault.lower()}:{pool_id.lower()}",
        details={
            "from_block": from_block, "to_block": to_block,
            "logs_returned": len(raw_logs), "logs_inspected": len(logs),
            "swap_count": len(swaps["swaps"]),
            "liquidity_row_count": len(liquidity["events"]),
            "registry_event_count": len(registry["events"]),
            "truncated": truncated,
        },
    )
    return {
        "network": network,
        "vault": vault.lower(),
        "pool_id": pool_id.lower(),
        "from_block": from_block,
        "to_block": to_block,
        "logs_inspected": len(logs),
        "logs_returned_by_provider": len(raw_logs),
        "truncated": truncated,
        "swaps": swaps["swaps"],
        "liquidity_events": liquidity["events"],
        "registry_events": registry["events"],
        "coverage": [
            {"section": "swaps", **swaps["summary"]},
            {"section": "pool_liquidity", **liquidity["summary"]},
            {"section": "pool_registry", **registry["summary"]},
        ],
        "parties": [
            {"address": address, "sanctions": screens[address]["classification"], "labels": labels.get(address, [])}
            for address in sorted(parties)
        ],
        "interpretation": "Bounded Balancer V2 Vault receipt-log history for one pool ID. Event ABI compatibility does not authenticate the Vault or pool. This is not a complete pool state, LP share ownership ledger, token balance history, price feed or USD valuation.",
    }


@router.get("/tx/{network}/{tx_hash}/balance-delta")
async def transaction_balance_delta(
    network: str = NET,
    tx_hash: str = Path(..., min_length=8, max_length=160),
    user=Depends(get_current_user),
):
    """Transaction-scoped native balance changes from a provider state-diff trace."""
    result = await _guard(trace_evm_balance_delta(network, tx_hash))
    audit.record_standalone(
        "transaction.balance_delta_trace",
        actor=user,
        target_type="transaction",
        target_id=f"{network}:{tx_hash.lower()}",
        details={"account_count": result["account_count"], "truncated": result["truncated"]},
    )
    return result


@router.get("/tx/{network}/{tx_hash}/execution")
async def transaction_execution_trace(
    network: str = NET,
    tx_hash: str = Path(..., min_length=8, max_length=160),
    user=Depends(get_current_user),
):
    """Optional bounded EVM callTracer output; requires a provider that supports debug_traceTransaction."""
    result = await _guard(trace_evm_execution(network, tx_hash))
    audit.record_standalone(
        "transaction.execution_trace",
        actor=user,
        target_type="transaction",
        target_id=f"{network}:{tx_hash.lower()}",
        details={"call_count": result["call_count"], "truncated": result["truncated"]},
    )
    return result


@router.post("/tx/{network}/{tx_hash}/simulate")
async def transaction_simulation(
    network: str = NET,
    tx_hash: str = Path(..., min_length=66, max_length=66),
    user=Depends(get_current_user),
):
    """Read-only latest-state eth_call preflight; not a historical replay or broadcast."""
    adapter = get_adapter(network)
    if not isinstance(adapter, EVMChain):
        raise HTTPException(status_code=400, detail="Read-only simulation is available for EVM networks only")
    result = await _guard(adapter.simulate_transaction(tx_hash))
    audit.record_standalone(
        "transaction.read_only_simulation",
        actor=user,
        target_type="transaction",
        target_id=f"{network}:{tx_hash.lower()}",
        details={
            "status": result["status"],
            "simulation_block": result.get("simulation_block"),
            "gas_estimate": result.get("gas_estimate"),
            "gas_estimate_status": result.get("gas_estimate_status"),
        },
    )
    return result


@router.get("/flow/{network}/{address}")
async def flow_node(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                    cursor: str | None = Query(default=None, max_length=2000), user=Depends(get_current_user)):
    """One page of an address's transfers plus labels and sanctions screening for every
    counterparty: the building block of the interactive fund-flow canvas."""
    return await _guard(_flow_node(network, address, cursor, user.get("tenant_id", "default")))


async def _flow_node(network: str, address: str, cursor: str | None, tenant_id: str) -> dict:
    adapter = get_adapter(network)
    a = adapter.validate(address)
    page = await adapter.history(a, 50, cursor)
    items = page["items"]
    summary = summarise(items, a)
    cps = summary["counterparties"]
    addrs = [a] + [c["address"] for c in cps]
    with connect() as db:
        labels = labels_for(db, network, addrs, tenant_id)
        dataset = sanctions.dataset_available(db)
        screens = {x: sanctions.screen_address(db, network, x)["classification"] for x in addrs}
    if not dataset:
        screens = {x: "Insufficient data" for x in addrs}
    for c in cps:
        c["labels"] = labels.get(c["address"], [])
        c["sanctions"] = screens.get(c["address"])
    return {"network": network, "address": a, "generated_at": now_iso(), "labels": labels.get(a, []),
            "sanctions": screens[a], "sanctions_dataset": dataset, "transfers": items, "counterparties": cps,
            "node_info": {x: {"labels": labels.get(x, []), "sanctions": screens.get(x)} for x in addrs},
            "next_cursor": page.get("next_cursor"), "complete_history": page.get("complete_history"),
            "coverage_note": page.get("coverage_note") or adapter.history_note, "source": page.get("source")}


class TraceIn(BaseModel):
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    seed: str = Field(min_length=2, max_length=130)
    direction: str = Field(default="forward", pattern="^(forward|backward|both)$")
    max_hops: int = Field(default=2, ge=1, le=5)
    max_addresses: int = Field(default=20, ge=1, le=60)
    asset: str | None = Field(default=None, max_length=80)
    min_amount: str | None = Field(default=None, max_length=40)
    date_from: str | None = Field(default=None, max_length=40)
    date_to: str | None = Field(default=None, max_length=40)
    exclude: list[str] = Field(default_factory=list, max_length=50)
    target: str | None = Field(default=None, max_length=130)


@router.post("/trace")
async def trace_funds(payload: TraceIn, user=Depends(get_current_user)):
    return await _guard(run_trace(payload.network, payload.seed, direction=payload.direction, max_hops=payload.max_hops,
                                  max_addresses=payload.max_addresses, asset=payload.asset, min_amount=payload.min_amount,
                                  date_from=payload.date_from, date_to=payload.date_to, exclude=payload.exclude,
                                  target=payload.target, tenant_id=user.get("tenant_id", "default")))


class CrossChainIn(BaseModel):
    source_network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    source_tx: str = Field(min_length=8, max_length=160)
    dest_network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    dest_tx: str = Field(min_length=8, max_length=160)


@router.post("/crosschain")
async def cross_chain(payload: CrossChainIn, user=Depends(get_current_user)):
    return await _guard(crosschain.correlate(payload.source_network, payload.source_tx, payload.dest_network, payload.dest_tx,
                                             user.get("tenant_id", "default")))


# ------------------------------------------------------------------ sanctions
@router.get("/sanctions/status")
def sanctions_status(user=Depends(get_current_user)):
    return sanctions.status()


@router.get("/sanctions/screen/{network}/{address}")
def sanctions_screen(network: str = NET, address: str = Path(..., min_length=2, max_length=130), user=Depends(get_current_user)):
    if network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    with connect() as db:
        result = sanctions.screen_address(db, network, address)
        result["dataset_available"] = sanctions.dataset_available(db)
    return result


@router.get("/sanctions/changes")
def sanctions_changes(version_id: str | None = Query(default=None, max_length=60), limit: int = Query(default=200, ge=1, le=1000),
                      user=Depends(get_current_user)):
    with connect() as db:
        sanctions.ensure_schema(db)
        sql, params = "SELECT * FROM sanctions_changes", []
        if version_id:
            sql += " WHERE version_id=?"
            params.append(version_id)
        rows = db.execute(sql + " ORDER BY id DESC LIMIT ?", (*params, limit)).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/sanctions/update")
async def sanctions_update(file: UploadFile | None = File(default=None), user=Depends(require_roles(SUPER_ADMIN))):
    try:
        if file is not None:
            data = await file.read(200 * 1024 * 1024)
            result = sanctions.ingest(data, f"upload:{file.filename}")
        else:
            import asyncio
            result = await asyncio.to_thread(sanctions.update_from_source)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Sanctions update failed; previous dataset kept. {type(exc).__name__}: {str(exc)[:200]}")
    audit.record_standalone("sanctions.update_requested", actor=user, details={k: result[k] for k in ("addresses", "added", "removed", "amended")})
    return result


# ------------------------------------------------------------------ reports
class ReportIn(BaseModel):
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(min_length=2, max_length=130)
    pages: int = Field(default=2, ge=1, le=6)
    include_trace: bool = False
    trace_direction: str = Field(default="both", pattern="^(forward|backward|both)$")
    trace_hops: int = Field(default=2, ge=1, le=4)
    notes: str = Field(default="", max_length=10000)


@router.post("/reports/wallet")
async def wallet_report(payload: ReportIn, user=Depends(get_current_user)):
    tenant = user.get("tenant_id", "default")
    profile = await _guard(build_profile(payload.network, payload.address, payload.pages, tenant))
    tr = None
    if payload.include_trace:
        tr = await _guard(run_trace(payload.network, payload.address, direction=payload.trace_direction,
                                    max_hops=payload.trace_hops, max_addresses=15, tenant_id=tenant))
    pdf, meta = reports.build_pdf(profile, trace=tr, notes=payload.notes, analyst=user["email"])
    audit.record_standalone("report.generated", actor=user, target_type="address", target_id=f"{payload.network}:{profile['address']}",
                            details=meta)
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{meta["reference"]}.pdf"',
        "X-Report-Reference": meta["reference"], "X-Evidence-SHA256": meta["evidence_sha256"], "X-PDF-SHA256": meta["pdf_sha256"]})


# ------------------------------------------------------------------ data transparency
@router.get("/data-sources")
def data_sources(user=Depends(get_current_user)):
    from app.chains import health
    stored = health.load()
    items = []
    for n in all_networks():
        for src in n["sources"]:
            items.append({**src, "category": "blockchain data", "network": n["name"], "coverage": n["history_note"],
                          "update_frequency": "live query per request (60 s cache)",
                          "last_update": (stored.get(n["id"]) or {}).get("checked_at"),
                          "status": (stored.get(n["id"]) or {}).get("status", "UNVERIFIED")})
    sanc = sanctions.status()
    items.append({"name": sanctions.SOURCE, "category": "sanctions", "url": sanctions.OFAC_URL, "type": "official government dataset",
                  "terms": "Public domain (U.S. Government work); see https://ofac.treasury.gov", "network": "all",
                  "coverage": "Blockchain addresses explicitly published by OFAC as Digital Currency Address identifiers",
                  "update_frequency": "on demand / scheduled (recommended daily)",
                  "last_update": (sanc.get("last_successful_update") or {}).get("retrieved_at"),
                  "status": "STALE" if sanc["stale"] else "CURRENT", "notes": sanc["other_lists"]})
    items.append({"name": "Analyst and imported labels", "category": "address intelligence", "type": "internal",
                  "url": "", "terms": "Each label stores its own source URL and evidence", "network": "all",
                  "coverage": "Only labels added or imported with provenance", "update_frequency": "manual",
                  "status": "INTERNAL", "notes": "Classifications: " + ", ".join(__import__('app.intel.labels', fromlist=['x']).CLASSIFICATIONS)})
    return {"items": items, "methodology": {"risk": risk.METHODOLOGY_VERSION, "behaviour": "behaviour-0.1", "assistant": "assistant-0.1",
                                            "documents": ["docs/RISK_METHODOLOGY.md", "docs/DATA_SOURCES.md", "docs/NETWORK_COVERAGE.md"]},
            "statement": "AMLPro shows no user counts, uptime or usage statistics. All results come from the sources listed here."}
