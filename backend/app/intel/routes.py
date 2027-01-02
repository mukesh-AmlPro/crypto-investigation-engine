"""Investigation intelligence API: wallet profile, transaction investigation,
tracing, cross-chain correlation, sanctions, reports and data transparency."""
import asyncio
import logging
import re
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import address_index, audit
from app.auth import get_current_user, require_roles
from app.roles import SUPER_ADMIN
from app.chains.base import ChainError, current_provider_call_budget, now_iso
from app.chains.registry import ORDER, UnknownNetwork, all_networks, get_adapter
from app.chains.validation import InvalidAddress, same_transaction, tx_hash_ok
from app.db import connect
from app.intel import documented_incidents
from app.intel.burn_addresses import is_burn
from app.intel.poisoning import is_noise
from app.intel import tx_replacement
from app.intel import account_clustering, trace_start, assistant, cluster_corrections, clustering, crosschain, incidents, reports, risk, risk_history, sanctions, trace_cost, wallet_snapshot, workspace
from app.intel.labels import labels_for
from app.intel.label_usage import (label_ids_from_nodes,
                                   profile_label_ids, record_label_usage)
from app.intel.profile import build_profile, summarise
from app.intel.trace import trace as run_trace
from app.intel.evm_execution import trace_evm_execution
from app.entitlements import download_user, reserve as reserve_search, finish as finish_search

router = APIRouter(prefix="/intel", tags=["Investigation intelligence"])
NET = Path(..., pattern=r"^[a-z0-9-]{2,40}$")
router.include_router(incidents.router)


async def _guard(coro):
    try:
        return await coro
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail="Unsupported network")
    except trace_start.ChoiceNeeded as exc:  # several wallets or tokens fit: the investigator chooses, nothing is guessed
        raise HTTPException(status_code=409, detail=exc.detail())
    except (InvalidAddress, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ChainError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})


def _apply_trace_exposure(profile: dict, trace_result: dict) -> dict:
    summary = risk.summarize_trace_exposure(trace_result)
    if summary is None:
        return profile
    exposure = profile.setdefault("exposure", {})
    exposure["trace"] = summary
    if summary["findings"]:
        if exposure.get("classification") == "No direct exposure found in sample":
            exposure["classification"] = "Indirect exposure in retrieved trace sample"
        exposure["indirect"] = (f"{len(summary['findings'])} indirect flagged counterparty finding(s) "
                                f"in a {summary.get('status', 'unknown')} trace sample.")
    profile["trace_exposure"] = summary
    counterparties = profile.get("counterparties") or []
    profile["risk"] = risk.wallet_risk(
        sanctions=profile.get("sanctions") or {},
        exposure=exposure,
        behaviour=profile.get("behaviour"),
        labels=profile.get("labels") or [],
        counterparty_labels={c.get("address"): c.get("labels") or [] for c in counterparties},
        coverage=profile.get("coverage") or {},
        counterparties=counterparties,
        last_seen=profile.get("last_seen_in_sample"),
        trace_exposure=summary,
    )
    return profile


@router.get("/wallet/{network}/{address}")
async def wallet_intelligence(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                              pages: int = Query(default=2, ge=1, le=6),
                              trace_hops: int = Query(default=0, ge=0, le=4), user=Depends(get_current_user)):
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await _guard(build_profile(network, address, pages, user.get("tenant_id", "default")))
        with connect() as db:
            record_label_usage(db, profile_label_ids(result), user=user, surface="wallet_profile")
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    if trace_hops:
        trace_reservation = reserve_search(user, "wallet_searches")
        try:
            traced = await _guard(run_trace(network, address, direction="both", max_hops=trace_hops,
                                            max_addresses=15, tenant_id=user.get("tenant_id", "default")))
        except BaseException:
            finish_search(trace_reservation, False)
            raise
        finish_search(trace_reservation, True)
        result = _apply_trace_exposure(result, traced)
    return result


@router.get("/balance-volume/{network}/{address}")
async def balance_volume(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                         pages: int = Query(default=2, ge=1, le=6), user=Depends(get_current_user)):
    """S2.15.04: balance per asset with its value now, and volume over the history read (one wallet search)."""
    reservation = reserve_search(user, "wallet_searches")
    try:
        async def run():
            return await wallet_snapshot.build(get_adapter(network), address, pages)
        result = await _guard(run())
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, result["balance"]["available"] or result["volume"]["available"])
    return result


@router.get("/balance-volume-compare")
async def balance_volume_compare(first: str = Query(min_length=4, max_length=80), second: str = Query(min_length=4, max_length=80),
                           user=Depends(get_current_user)):
    """Change per asset between two of the caller's saved balance snapshots. Only the blocks of the two snapshots are asked for again."""
    items = [workspace.get_investigation(i, user) for i in (first, second)]
    try:
        result = wallet_snapshot.compare(*items)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return await wallet_snapshot.confirm(get_adapter(result["network"]), result)


@router.get("/tx-search/{network}/{address}")
async def tx_search(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                    hash_part: str = Query(default="", max_length=160), counterparty_part: str = Query(default="", max_length=130),
                    asset: str = Query(default="", max_length=40), amount: str = Query(default="", max_length=60),
                    tolerance_pct: float = Query(default=1.0, ge=0, le=50), fee: str = Query(default="", max_length=60),
                    date_from: str = Query(default="", max_length=40), date_to: str = Query(default="", max_length=40),
                    direction: str = Query(default="", pattern="^(|in|out)$"), pages: int = Query(default=2, ge=1, le=6),
                    user=Depends(get_current_user)):
    """S4.10: find a transaction in a wallet's history from partial details."""
    from app.intel import tx_search as ts
    reservation = reserve_search(user, "wallet_searches")
    try:
        profile = await _guard(build_profile(network, address, pages, user.get("tenant_id", "default")))
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    try:
        return ts.fingerprint(profile.get("transfers") or [], hash_part=hash_part, counterparty_part=counterparty_part, asset=asset,
                              amount=amount, tolerance_pct=tolerance_pct, fee=fee, date_from=date_from, date_to=date_to,
                              direction=direction) | {"coverage": profile.get("coverage")}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/tx-compare/{network}/{tx_a}/{tx_b}")
async def tx_compare(network: str = NET, tx_a: str = Path(..., min_length=8, max_length=160),
                     tx_b: str = Path(..., min_length=8, max_length=160), user=Depends(get_current_user)):
    """S4.10.02: two transactions side by side (counts as two transaction searches)."""
    from app.intel import tx_search as ts
    if not (tx_hash_format_ok(network, tx_a.strip()) and tx_hash_format_ok(network, tx_b.strip())):
        raise HTTPException(status_code=422, detail="Both values must be transaction hashes for the selected network")
    out = []
    for h in (tx_a.strip(), tx_b.strip()):
        reservation = reserve_search(user, "transaction_searches")
        try:
            out.append(await _guard(get_adapter(network).transaction(h)))
        except Exception:
            finish_search(reservation, False)
            raise
        finish_search(reservation, True)
    return ts.compare(*out)


@router.get("/fund-models/{network}/{address}")
async def fund_models(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                      tx_hash: str = Query(..., min_length=8, max_length=160), asset: str = Query(..., min_length=1, max_length=40),
                      pages: int = Query(default=2, ge=1, le=6), user=Depends(get_current_user)):
    """S3.15.01: one outgoing transfer split by source under FIFO, LIFO and pro-rata models."""
    from app.intel import fund_models as fm
    reservation = reserve_search(user, "wallet_searches")
    try:
        profile = await _guard(build_profile(network, address, pages, user.get("tenant_id", "default")))
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    try:
        return fm.attribute(profile.get("transfers") or [], profile.get("address") or address, tx_hash.strip(), asset) | {
            "coverage": profile.get("coverage")}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/dossier/{network}/{address}")
async def counterparty_dossier(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                               counterparty: str = Query(..., min_length=2, max_length=130), pages: int = Query(default=2, ge=1, le=6),
                               user=Depends(get_current_user)):
    """S7.22.06: one counterparty of a wallet, investigated in one view (one wallet search)."""
    from app.chains.validation import validate
    from app.intel import dossier, risk_tiers
    from app.intel.entity_groups import groups_for
    try:
        counterparty = validate(network, counterparty)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    tenant = user.get("tenant_id", "default")
    reservation = reserve_search(user, "wallet_searches")
    try:
        profile = await _guard(build_profile(network, address, pages, tenant))
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    out = dossier.build(profile.get("transfers") or [], profile.get("address") or address, counterparty)
    with connect() as db:
        labels = labels_for(db, network, [counterparty], tenant).get(counterparty, [])
        out["counterparty_facts"] = {
            "labels": [{k: l.get(k) for k in ("label", "category", "classification", "source", "source_url")} for l in labels],
            "sanctions": sanctions.screen_address(db, network, counterparty).get("classification"),
            "workspace_tier": (risk_tiers.tiers_for(db, tenant, network, [counterparty]).get(counterparty) or {}).get("tier"),
            "entity_groups": groups_for(db, tenant, network, counterparty)}
    out["coverage"] = profile.get("coverage")
    return out


@router.get("/recipient-check/{network}/{address}")
async def recipient_check(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                          recipient: str = Query(..., min_length=2, max_length=130), user=Depends(get_current_user)):
    """S7.20.02: address-poisoning safety check of a recipient before the sender pays it."""
    from app.chains.validation import InvalidAddress, validate
    from app.intel import recipient_check as rc, sanctions
    from app.intel.labels import labels_for
    try:
        recipient = validate(network, recipient)
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    reservation = reserve_search(user, "wallet_searches")
    try:
        profile = await _guard(build_profile(network, address, 2, user.get("tenant_id", "default")))
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    with connect() as db:
        labels = labels_for(db, network, [recipient], user.get("tenant_id", "default")).get(recipient, [])
        screen = sanctions.screen_address(db, network, recipient).get("classification")
    return rc.assess(profile, recipient, labels, screen)


@router.get("/wallet/{network}/{address}/transfers.csv")
async def wallet_csv(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                     pages: int = Query(default=2, ge=1, le=6), user=Depends(download_user)):
    reservation = reserve_search(user, "wallet_searches")
    try:
        profile = await _guard(build_profile(network, address, pages, user.get("tenant_id", "default")))
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    body = reports.transfers_csv(profile)
    content_sha256 = reports.hashlib.sha256(body.encode()).hexdigest()
    audit.record_standalone(
        "wallet.transfers_csv_exported", actor=user, target_type="address",
        target_id=f"{network}:{profile.get('address') or address}",
        details={"format": "csv", "rows": len(profile.get("transfers") or []), "content_sha256": content_sha256},
    )
    return Response(body, media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="amlpro-{network}-transfers.csv"',
        "X-Content-SHA256": content_sha256})


@router.get("/pending/{network}/{address}")
async def pending_snapshot(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                           limit: int = Query(50, ge=1, le=50), user=Depends(get_current_user)):
    """Point-in-time unconfirmed transactions for an address (Esplora-compatible networks)."""
    adapter = await _guard(_pending_adapter(network))
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await _guard(adapter.pending(address, limit))
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    audit.record_standalone("pending.snapshot_viewed", actor=user, target_type="address", target_id=result["address"],
                            details={"network": network, "transactions": result["transaction_count"]})
    return result


@router.get("/tx-lifecycle/{network}/{txid}")
async def transaction_lifecycle(network: str = NET, txid: str = Path(..., min_length=64, max_length=64),
                                inputs: str = Query("", max_length=800,
                                                    description="Comma-separated <txid>:<vout> inputs from an earlier observation"),
                                expect_to: str = Query("", max_length=130), expect_amount: str = Query("", max_length=40),
                                user=Depends(get_current_user)):
    """Confirmed, unconfirmed, replaced, not found or unavailable, with the evidence for the phase."""
    adapter = await _guard(_pending_adapter(network))
    watched = [x for x in inputs.split(",") if x.strip()]
    if len(watched) > 10:
        raise HTTPException(status_code=422, detail="At most 10 watched inputs")
    reservation = reserve_search(user, "transaction_searches")
    try:
        history = tx_replacement.observations(user, network, txid)
        result = await _guard(tx_replacement.check_utxo(adapter, txid, history, watched, expect_to, expect_amount))
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, result["phase"] != "UNAVAILABLE")
    audit.record_standalone("pending.lifecycle_checked", actor=user, target_type="transaction", target_id=result["txid"],
                            details={"network": network, "phase": result["phase"],
                                     **({"fields": result["unmined"]} if result.get("unmined") else {})})
    return result


@router.get("/tx-replacement/{network}/{tx_hash}")
async def transaction_replacement(network: str = NET, tx_hash: str = Path(..., min_length=64, max_length=66),
                                  sender: str = Query("", max_length=42), nonce: int | None = Query(None, ge=0, le=10**12),
                                  inputs: str = Query("", max_length=800), expect_to: str = Query("", max_length=130),
                                  expect_amount: str = Query("", max_length=40), user=Depends(get_current_user)):
    """S4.10.01: replaced, cancelled or sped up? Only the same sender and nonce (EVM) or the same input (UTXO) count."""
    tx_hash = tx_hash.strip()
    if not tx_hash_format_ok(network, tx_hash):
        raise HTTPException(status_code=422, detail="This is not a transaction hash for the selected network")
    adapter = await _guard(_adapter(network))
    evm = getattr(adapter, "family", "") == "EVM"
    if not evm:
        adapter = await _guard(_pending_adapter(network))
    watched = [x for x in inputs.split(",") if x.strip()]
    if len(watched) > 10:
        raise HTTPException(status_code=422, detail="At most 10 watched inputs")
    reservation = reserve_search(user, "transaction_searches")
    try:
        history = tx_replacement.observations(user, network, tx_hash)
        result = await _guard(
            tx_replacement.check_evm(adapter, tx_hash, history, sender.strip(), nonce, expect_to.strip()) if evm else
            tx_replacement.check_utxo(adapter, tx_hash, history, watched, expect_to.strip(), expect_amount.strip()))
    except Exception:
        finish_search(reservation, False)
        raise
    outcome = result.get("outcome") or result.get("phase")
    finish_search(reservation, outcome not in ("UNAVAILABLE", "NEEDS_DETAILS"))
    # the sender and nonce typed by the investigator are not recorded as an observation of the chain
    fields = {"evm": result["original"]} if result.get("original") else result.get("unmined")
    audit.record_standalone("transaction.replacement_checked", actor=user, target_type="transaction",
                            target_id=f"{network}:{tx_hash.lower()}",
                            details={"network": network, "outcome": outcome, **({"fields": fields} if fields else {})})
    result["history"] = [{"at": x["at"], "what": x["what"]} for x in history]
    result["history_note"] = ("Only what AMLPro itself recorded." if history else
                              "AMLPro has no earlier record of this transaction.")
    return result


async def _adapter(network: str):
    return get_adapter(network)


async def _pending_adapter(network: str):
    adapter = get_adapter(network)
    if not callable(getattr(adapter, "tx_lifecycle", None)):
        raise HTTPException(status_code=501, detail={"code": "not_supported", "message":
                            "Pending-transaction lifecycle is available only on Esplora-compatible networks (Bitcoin, Litecoin)."})
    return adapter


@router.get("/contract/{network}/{address}")
async def contract_inspection(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                              section: str = Query("", pattern="^(forensics|nft|holders|compare)?$"),
                              token_id: str = Query("", pattern="^[0-9]{0,78}$"),
                              other: str = Query("", pattern="^(0x[0-9a-fA-F]{40})?$"),
                              other_network: str = Query("", pattern="^([a-z0-9-]{2,40})?$"),
                              user=Depends(get_current_user)):
    """Read-only verified ABI metadata from the configured EVM explorer. section=forensics returns privileged
    controls, ownership and upgrade events and deployer funding instead; section=nft with token_id returns the
    owner timeline of one ERC-721 token; section=holders returns supply, largest holders and concentration;
    section=compare compares the code with the contract in other (on other_network)."""
    adapter = get_adapter(network)
    if getattr(adapter, "family", None) != "EVM" or not callable(getattr(adapter, "inspect_contract", None)):
        raise HTTPException(status_code=501, detail={"code": "not_supported",
                            "message": "Verified contract ABI inspection is currently supported only on EVM adapters."})
    lookup = adapter.inspect_contract
    if section == "forensics":
        from app.intel.contract_forensics import forensics
        lookup = lambda a: forensics(network, a, adapter)
    elif section == "nft":
        if not token_id:
            raise HTTPException(status_code=422, detail="Enter the token ID")
        from app.intel.nft_timeline import timeline
        lookup = lambda a: timeline(network, a, token_id, adapter)
    elif section == "holders":
        from app.intel.token_holders import holders
        lookup = lambda a: holders(network, a, adapter, user.get("tenant_id", "default"))
    elif section == "compare":
        second = get_adapter(other_network) if other_network else adapter
        if not other or getattr(second, "family", None) != "EVM":
            raise HTTPException(status_code=422, detail="Enter another contract address on an EVM network")
        from app.intel.contract_compare import compare
        lookup = lambda a: compare((network, a, adapter), (other_network or network, other, second))
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await _guard(lookup(address))
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    return result


@router.get("/stablecoin-freeze/{network}/{address}")
async def stablecoin_freeze(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                            user=Depends(get_current_user)):
    """Tether / Circle issuer freeze status, read from the token contracts."""
    from app.intel.stablecoin_freeze import NOT_HERE, freeze_status, supported
    if not supported(network):
        raise HTTPException(status_code=501, detail={"code": "not_supported",
                            "message": NOT_HERE})
    return await _guard(freeze_status(network, address))


@router.get("/freeze-similarity/tron/{address}")
async def freeze_similarity(address: str = Path(..., min_length=34, max_length=34), user=Depends(get_current_user)):
    """Does a TRON wallet look like wallets that Tether froze later? A lead with its measured error rates, outside the risk score."""
    from app.chains.registry import get_adapter
    from app.intel.freeze_similarity import assess
    return await _guard(assess(get_adapter("tron"), address))


@router.get("/issuer-freezes/status")
def issuer_freeze_status(user=Depends(get_current_user)):
    """How many wallets Tether and Circle froze on TRON and Ethereum, since when, and when each list was last read."""
    from app.db import connect
    from app.intel import issuer_freezes
    with connect() as db:
        return issuer_freezes.status(db)


def tx_hash_format_ok(network: str, tx_hash: str) -> bool:
    """Shape check before any provider call (a malformed hash used to reach the RPC and come back as a 502)."""
    return tx_hash_ok(network, tx_hash)


@router.get("/tx/{network}/{tx_hash}")
async def transaction_investigation(network: str = NET, tx_hash: str = Path(..., min_length=8, max_length=160),
                                    preview: bool = False, user=Depends(get_current_user)):
    if not tx_hash_format_ok(network, tx_hash.strip()):
        raise HTTPException(status_code=422, detail="This is not a transaction hash for the selected network")
    tx_hash = tx_hash.strip()
    reservation = reserve_search(user, "transaction_searches")
    try:
        tx = await _guard(get_adapter(network).transaction(tx_hash))
        if not same_transaction(tx_hash, tx.get("tx_hash")):
            raise HTTPException(status_code=502, detail="The source answered with another transaction, so its answer is not shown. Try again later.")
    except Exception:
        finish_search(reservation, False)
        raise
    unmined = tx.pop("unmined", None)
    if preview:  # what the provider returned, with no list, label, incident or risk check
        finish_search(reservation, True)
        keep = ("tx_hash", "status", "block", "timestamp", "from", "to", "fee", "fee_asset", "source")
        return {**{k: tx.get(k) for k in keep}, "network": network, "preview": True, "screened": False,
                "transfer_count": len(tx["transfers"]),
                "transfers": [{k: t.get(k) for k in ("from_address", "to_address", "asset", "amount")}
                              for t in tx["transfers"][:10]],
                "note": "Preview only. Nothing was screened, so this says nothing about sanctions or risk."}
    if unmined:  # kept in the audit log so a later replacement can be checked after nodes forget this hash
        audit.record_standalone("transaction.pending_observed", actor=user, target_type="transaction",
                                target_id=f"{network}:{tx_hash.lower()}",
                                details={"network": network, "fields": {"evm": unmined} if "nonce" in unmined else unmined})
    parties = sorted({p for t in tx["transfers"] for p in (t.get("from_address"), t.get("to_address")) if p} |
                     ({tx["from"]} if tx.get("from") else set()) | ({tx["to"]} if tx.get("to") else set()))
    with connect() as db:
        screens = {p: sanctions.screen_address(db, network, p) for p in parties}
        labels = labels_for(db, network, parties, user.get("tenant_id", "default"))
        used_label_ids = {str(label["id"]) for rows in labels.values() for label in rows if label.get("id")}
        record_label_usage(db, used_label_ids, user=user, surface="transaction_investigation")
        dataset = sanctions.dataset_available(db)
        matches = incidents.accepted_for_tx_hash(db, network, tx_hash) + incidents.accepted_for_addresses(db, network, parties)
    tx["incident_matches"] = list({m["id"]: m for m in matches}.values())
    tx["parties"] = [{"address": p, "sanctions": screens[p]["classification"], "labels": labels.get(p, []), "code": address_index.short(network, p)} for p in parties]
    if not dataset:  # without a loaded list no address was screened, so nothing may read as checked
        screens = {p: {"classification": "Insufficient data"} for p in parties}
    tx["risk"] = risk.transaction_risk(tx["transfers"], screens, participants=parties, incomplete=risk.transfers_unknown(tx),
                                       labels=labels, documented=documented_incidents.find(network, tx_hash),
                                       incidents=tx["incident_matches"])
    if not dataset:
        tx["risk"]["explanation"] += " No sanctions dataset ingested yet."
    try:
        risk_history.record_assessment(network, tx_hash, str(user.get("tenant_id") or "default"),
                                       tx["risk"], scope="transaction")
        tx["risk_history"] = {"status": "recorded", "scope": "transaction"}
    except Exception:
        logging.getLogger(__name__).exception("Transaction risk history could not be recorded")
        tx["risk_history"] = {"status": "unavailable", "scope": "transaction",
                              "note": "The transaction risk result is available; history could not be saved."}
    from app.intel.recipient_check import token_safety
    tx["token_safety"] = token_safety(network, tx["transfers"])
    from app.intel.privacy_visibility import assess as visibility
    tx["visibility"] = visibility(tx)
    tx["assistant"] = assistant.explain_transaction(tx)
    finish_search(reservation, True)
    return tx


@router.get("/tx/{network}/{tx_hash}/execution")
async def transaction_execution_trace(
    network: str = NET,
    tx_hash: str = Path(..., min_length=8, max_length=160),
    user=Depends(get_current_user),
):
    """Optional bounded EVM callTracer output; requires a provider that supports debug_traceTransaction."""
    reservation = reserve_search(user, "transaction_searches")
    try:
        result = await _guard(trace_evm_execution(network, tx_hash))
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    audit.record_standalone(
        "transaction.execution_trace",
        actor=user,
        target_type="transaction",
        target_id=f"{network}:{tx_hash.lower()}",
        details={"call_count": result["call_count"], "truncated": result["truncated"]},
    )
    return result


@router.get("/flow/{network}/{address}")
async def flow_node(network: str = NET, address: str = Path(..., min_length=2, max_length=130),
                    cursor: str | None = Query(default=None, max_length=2000), user=Depends(get_current_user)):
    """One page of an address's transfers plus labels and sanctions screening for every
    counterparty: the building block of the interactive fund-flow canvas."""
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await _guard(_flow_node(network, address, cursor, user.get("tenant_id", "default")))
    except Exception:
        finish_search(reservation, False)
        raise
    flow_labels = list((result.get("labels") or []))
    for counterparty in result.get("counterparties") or []:
        if isinstance(counterparty, dict):
            flow_labels.extend(counterparty.get("labels") or [])
    with connect() as db:
        record_label_usage(db, {str(x["id"]) for x in flow_labels if isinstance(x, dict) and x.get("id")},
                           user=user, surface="fund_flow")
    finish_search(reservation, True)
    return result


async def _flow_node(network: str, address: str, cursor: str | None, tenant_id: str) -> dict:
    adapter = get_adapter(network)
    a = adapter.validate(address)
    page = await adapter.history(a, 50, cursor)
    # Suspected address-poisoning spam and fake tokens (app.intel.poisoning) stay out of the canvas: they are not
    # fund flows and they bury the real ones. The count is reported so nothing disappears silently.
    # The canvas merges pages. Keep the original page provenance on each row
    # without mutating adapter records or substituting the API response time.
    items = [
        {**item, "source": item.get("source") or page.get("source"),
         "retrieved_at": item.get("retrieved_at") or page.get("retrieved_at")}
        for item in page["items"] if not is_noise(item) and item.get("direction") != "failed"
    ]
    failed_hidden = sum(item.get("direction") == "failed" for item in page["items"])
    spam_hidden = len(page["items"]) - len(items) - failed_hidden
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
        c["labels"], c["code"] = labels.get(c["address"], []), address_index.short(network, c["address"])
        c["sanctions"] = screens.get(c["address"])
    return {"network": network, "address": a, "generated_at": now_iso(), "labels": labels.get(a, []),
            "sanctions": screens[a], "sanctions_dataset": dataset, "transfers": items, "counterparties": cps,
            "node_info": {x: {"labels": labels.get(x, []), "sanctions": screens.get(x), **({"code": code} if (code := address_index.short(network, x)) else {})} for x in addrs},
            "next_cursor": page.get("next_cursor"), "complete_history": page.get("complete_history"),
            "coverage_note": (page.get("coverage_note") or adapter.history_note)
            + (f" {spam_hidden} suspected spam transfer(s) (zero-value, dust or fake token) are hidden."
               if spam_hidden else "")
            + (f" {failed_hidden} failed transaction(s) moved nothing and are hidden." if failed_hidden else ""), "spam_hidden": spam_hidden, "source": page.get("source")}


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
    through_services: bool = False
    resume: str | None = Field(default=None, max_length=40, description="The id that a trace which ended at a limit gave, to go on from there")


@router.post("/trace")
async def trace_funds(payload: TraceIn, user=Depends(get_current_user)):
    calls = current_provider_call_budget()
    calls_before = calls.used if calls else None
    settings = {k: getattr(payload, k) for k in trace_start.SETTINGS}
    kept: dict = {}
    if payload.resume:
        try:
            found = trace_start.KEPT.take(payload.resume, user, settings)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        if found is None:
            raise HTTPException(status_code=410, detail="The first part of this trace is no longer kept. Start the trace again.")
        kept = found
    reservation = reserve_search(user, "wallet_searches")

    async def run():
        start = await trace_start.from_transaction(payload.network, payload.seed, payload.direction)
        limits = {"date_from": payload.date_from, "date_to": payload.date_to}
        if start:
            limits["date_from"] = max(filter(None, (limits["date_from"], start.get("date_from"))), default=None)
            limits["date_to"] = min(filter(None, (limits["date_to"], start.get("date_to"))), default=None)
        result = await run_trace(payload.network, start["seed"] if start else payload.seed, direction=payload.direction, max_hops=payload.max_hops,
                                 max_addresses=payload.max_addresses, asset=payload.asset, min_amount=payload.min_amount, **limits,
                                 through_services=payload.through_services, exclude=payload.exclude,
                                 target=payload.target, tenant_id=user.get("tenant_id", "default"), hypotheses=True, kept=kept)
        return {**result, "started_from": start["transaction"] if start else None}
    try:
        result = await _guard(run())
    except Exception:
        finish_search(reservation, False)
        raise
    with connect() as db:
        record_label_usage(db, label_ids_from_nodes(result.get("nodes")), user=user, surface="trace")
        trace_cost.record(db, user, payload, result, calls.used - calls_before if calls else None)
    finish_search(reservation, True)
    result["path_explanation"] = assistant.explain_selected_path(result) if result.get("target") else None
    left = trace_start.unopened(result)
    result["resume"] = ({**trace_start.KEPT.put(user, settings, kept), "unopened": left}
                        if left and result["summary"]["expanded"] < trace_start.MAX_WALLETS else None)
    return result


class TraceEdgeIn(BaseModel):
    """One transfer of a trace, as the trace returned it. Other fields of the edge are ignored."""
    from_: str = Field(alias="from", min_length=2, max_length=130)
    to: str = Field(min_length=2, max_length=130)
    tx_hash: str = Field(min_length=8, max_length=160)
    amount: str | None = Field(default=None, max_length=90)
    asset: str | None = Field(default=None, max_length=120)
    contract: str | None = Field(default=None, max_length=130)
    kind: str | None = Field(default=None, max_length=40)
    source: str | None = Field(default=None, max_length=120)
    timestamp: str | None = Field(default=None, max_length=40)
    hop: int = Field(default=1, ge=1, le=10)


class TraceHistoryIn(BaseModel):
    """How much of one wallet's history the trace read."""
    model_config = {"extra": "forbid"}
    address: str = Field(min_length=2, max_length=130)
    transactions_read: int = Field(ge=0, le=100000)
    history_complete: bool | None = None


HexHash, HexAddress = Annotated[str, Field(pattern=r"^0x[0-9a-f]{64}$")], Annotated[str, Field(pattern=r"^(0x[0-9a-f]{40})?$")]
BlockNumber = Annotated[int, Field(ge=0, le=10**12)]


class TraceReceivedIn(BaseModel):
    """What the history of one opened wallet had, as the trace returned it (received_check.digest)."""
    model_config = {"extra": "forbid"}
    address: str = Field(pattern=r"^0x[0-9a-fA-F]{40}$")
    source: str = Field(max_length=120)
    source_url: str = Field(max_length=300)
    read_at: str = Field(max_length=40)
    tokens_after: BlockNumber
    tokens: list[tuple[BlockNumber, HexHash, HexAddress, HexAddress, bool]] = Field(max_length=1000)
    native_after: BlockNumber | None = None
    native: list[tuple[BlockNumber, Annotated[str, Field(pattern=r"^-?[0-9]{1,40}$")]]] = Field(default_factory=list, max_length=2000)


class TraceVerifyIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    edges: list[TraceEdgeIn] = Field(min_length=1, max_length=3000)
    priority: list[str] = Field(default_factory=list, max_length=100)
    histories: list[TraceHistoryIn] = Field(default_factory=list, max_length=60)
    received: list[TraceReceivedIn] = Field(default_factory=list, max_length=10)


@router.post("/trace/verify")
async def verify_trace(payload: TraceVerifyIn, user=Depends(get_current_user)):
    """Read the transfers of a trace again from a second, independent source. Uses one transaction search, returned when nothing could be compared."""
    from app.intel import received_check, trace_verification
    if payload.network not in ORDER:
        raise HTTPException(status_code=404, detail="Unknown network")
    edges = [e.model_dump(by_alias=True) for e in payload.edges]
    if not all(tx_hash_format_ok(payload.network, e["tx_hash"].strip()) for e in edges):
        raise HTTPException(status_code=422, detail="A transfer has no valid transaction hash for this network")
    reservation = reserve_search(user, "transaction_searches")
    try:
        result, received = await asyncio.gather(  # different servers, so both at once
            _guard(trace_verification.verify(payload.network, edges, payload.priority)),
            _guard(received_check.check(payload.network, [r.model_dump() for r in payload.received], len(payload.histories))))
        result["received"] = received
        result["histories"] = await _guard(trace_verification.verify_histories(payload.network, [h.model_dump() for h in payload.histories]))
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, bool(result["summary"].get("compared")))
    return result


class ForensicReportIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    seed: str = Field(min_length=2, max_length=130)
    max_hops: int = Field(default=2, ge=1, le=3)
    max_addresses: int = Field(default=10, ge=1, le=25)


@router.post("/forensic-report")
async def forensic_evidence_report(payload: ForensicReportIn, user=Depends(download_user)):
    """One signed report: exposure paths in both directions, cited narrative, behaviour similarity and block anchors."""
    from app import report_signing
    from app.intel import forensic_report
    reservation = reserve_search(user, "wallet_searches")
    try:
        traced = await _guard(run_trace(payload.network, payload.seed, direction="both", max_hops=payload.max_hops,
                                        max_addresses=payload.max_addresses, tenant_id=user.get("tenant_id", "default")))
        if (traced.get("data_coverage") or {}).get("status") == "ERROR":
            raise HTTPException(status_code=502, detail="No history could be read from the provider, so no report was made")
        report = await _guard(forensic_report.build(traced))
        with connect() as db:
            # Sign first: creating the signing key uses its own connection and would wait for a write opened here.
            report_signing.sign_report(db, report, "")
            record_label_usage(db, label_ids_from_nodes(traced.get("nodes")), user=user, surface="trace")
            audit.record(db, "forensic_report.created", actor=user, target_type="address",
                         target_id=f"{payload.network}:{report['seed']}",
                         details={"report_id": report["report_id"], "content_sha256": report["content_sha256"]})
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    return report


class CrossChainIn(BaseModel):
    source_network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    source_tx: str = Field(min_length=8, max_length=160)
    dest_network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    dest_tx: str = Field(min_length=8, max_length=160)


@router.post("/crosschain")
async def cross_chain(payload: CrossChainIn, user=Depends(get_current_user)):
    reservation = reserve_search(user, "transaction_searches")
    try:
        result = await _guard(crosschain.correlate(payload.source_network, payload.source_tx, payload.dest_network, payload.dest_tx,
                                                   user.get("tenant_id", "default")))
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    return result


# ------------------------------------------------------------------ sanctions
@router.get("/sanctions/status")
def sanctions_status(user=Depends(get_current_user)):
    return sanctions.status()


@router.get("/sanctions/screen/{network}/{address}")
def sanctions_screen(network: str = NET, address: str = Path(..., min_length=2, max_length=130), user=Depends(get_current_user)):
    if network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    with connect() as db:
        snapshot = sanctions.snapshot_state(db)
        result = sanctions.screen_address(db, network, address, snapshot=snapshot)
        result["dataset_available"] = snapshot["last_successful_update"] is not None
        result["dataset_stale"] = snapshot["stale"]
        result["dataset_version"] = snapshot["last_successful_update"] or {}
    return result


@router.get("/hotspots")
def compliance_hotspots(limit: int = Query(default=8, ge=1, le=20), user=Depends(get_current_user)):
    """Recent OFAC-listed entities and reviewed incident addresses, each with its source."""
    from app.intel.hotspots import hotspots
    with connect() as db:
        return {"items": hotspots(db, limit)}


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


SANCTIONS_UPLOAD_MAX_BYTES = 200 * 1024 * 1024


@router.post("/sanctions/update")
async def sanctions_update(file: UploadFile | None = File(default=None), user=Depends(require_roles(SUPER_ADMIN))):
    try:
        if file is not None:
            # Read one byte past the limit: a larger file is refused, never truncated, so a partial list
            # cannot replace the current dataset (S1.16 upload limits).
            data = await file.read(SANCTIONS_UPLOAD_MAX_BYTES + 1)
            if len(data) > SANCTIONS_UPLOAD_MAX_BYTES:
                raise HTTPException(status_code=413, detail=f"Sanctions file exceeds the {SANCTIONS_UPLOAD_MAX_BYTES} byte limit; "
                                                            "previous dataset kept.")
            if not data:
                raise HTTPException(status_code=400, detail="Sanctions file is empty; previous dataset kept.")
            result = sanctions.ingest(data, f"upload:{file.filename}")
        else:
            import asyncio
            result = await asyncio.to_thread(sanctions.update_from_source)
    except HTTPException:
        raise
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
async def wallet_report(payload: ReportIn, user=Depends(download_user)):
    tenant = user.get("tenant_id", "default")
    reservation = reserve_search(user, "wallet_searches")
    try:
        profile = await _guard(build_profile(payload.network, payload.address, payload.pages, tenant))
    except Exception:
        finish_search(reservation, False)
        raise
    tr = None
    if payload.include_trace:
        trace_reservation = reserve_search(user, "wallet_searches")
        try:
            tr = await _guard(run_trace(payload.network, payload.address, direction=payload.trace_direction,
                                        max_hops=payload.trace_hops, max_addresses=15, tenant_id=tenant, hypotheses=True))
        except BaseException:
            finish_search(trace_reservation, False)
            raise
        with connect() as db:
            record_label_usage(db, label_ids_from_nodes(tr.get("nodes")), user=user, surface="trace")
        finish_search(trace_reservation, True)
        profile = _apply_trace_exposure(profile, tr)
    pdf, meta = reports.build_pdf(profile, trace=tr, notes=payload.notes, analyst=user["email"])
    with connect() as db:
        report_labels = profile_label_ids(profile) | (label_ids_from_nodes(tr.get("nodes")) if tr else set())
        record_label_usage(db, report_labels, user=user, surface="wallet_report")
    finish_search(reservation, True)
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
    from app.intel import mbal_import
    from app.db import database_path
    mb = mbal_import.state()
    mc, mv = mb.get("counters") or {}, mb.get("verification") or {}
    items.append({"name": mbal_import.SOURCE_INFO["name"], "category": "address intelligence (research dataset)",
                  "url": mbal_import.SOURCE_INFO["url"], "type": "third-party research dataset",
                  "terms": mbal_import.SOURCE_INFO["licence"], "network": "ethereum, bitcoin, bnb-smart-chain, polygon, avalanche-c",
                  "coverage": "Shown only for an exact address looked up; never browsable or downloadable",
                  "update_frequency": "one-time import", "last_update": mb.get("finished_at"),
                  "status": {"finalized": "IMPORTED AND VERIFIED", "verified": "IMPORTED AND VERIFIED"}.get(mb["status"], mb["status"].upper()),
                  "notes": "The dataset's 'sanctioned' category is unverified intelligence, never an official sanctions match."})
    dataset_stats = {"mbal": {"status": mb["status"], "total_imported_records": mc.get("rows_read"),
                              "stored_records": mv.get("stored_records", mc.get("inserted")),
                              "unique_valid_addresses": mv.get("unique_valid_addresses"), "duplicate_records": mc.get("duplicates"),
                              "quarantined_addresses": mc.get("quarantined"), "quarantine_reasons": mc.get("quarantine_reasons"),
                              "overlap_with_existing_labels": mv.get("overlap_with_existing_labels"),
                              "by_network": mc.get("by_network"), "per_network_verified": mv.get("per_network"),
                              "by_category": dict(sorted((mc.get("by_category") or {}).items(), key=lambda kv: -kv[1])),
                              "verified": mv.get("passed"), "verified_at": mv.get("checked_at"), "licence": mbal_import.SOURCE_INFO["licence"]},
                     "database_bytes": database_path().stat().st_size if database_path().exists() else None}
    return {"items": items, "datasets": dataset_stats, "methodology": {"risk": risk.METHODOLOGY_VERSION, "behaviour": "behaviour-0.1", "assistant": "assistant-0.1",
                                            "documents": ["docs/RISK_METHODOLOGY.md", "docs/DATA_SOURCES.md", "docs/NETWORK_COVERAGE.md"]},
            "statement": "AMLPro shows no user counts, uptime or usage statistics. All results come from the sources listed here."}

# ------------------------------------------------------------------ EVM account-model clustering
async def _evm_account_cluster(network: str, address: str, limit: int, tenant_id: str = "default") -> dict:
    adapter = get_adapter(network)
    if adapter.family != "EVM":
        raise HTTPException(status_code=501, detail={
            "code": "not_supported",
            "message": "Account-model funding links are currently supported only on EVM networks.",
        })
    validated = adapter.validate(address)
    seed_page = await adapter.history(validated, limit)
    seed_key = validated.lower()
    funders: dict[str, dict] = {}
    for item in seed_page.get("items", []):
        if (not account_clustering.native_payment(item, adapter.symbol)
                or str(item.get("to_address") or "").lower() != seed_key):
            continue
        funder = str(item.get("from_address") or "").strip()
        tx_hash = str(item.get("tx_hash") or "").strip()
        if not funder or not tx_hash or funder.lower() in (seed_key, "0x" + "0" * 40):
            continue
        try:
            funder = adapter.validate(funder)
        except InvalidAddress:
            continue
        key = funder.lower()
        funders.setdefault(key, {"address": funder, "funding_rows": []})
        if all(row.get("tx_hash") != tx_hash for row in funders[key]["funding_rows"]):
            funders[key]["funding_rows"].append(item)

    ranked_funders = sorted(funders.items(), key=lambda pair: (
        min(str(row.get("timestamp") or "") for row in pair[1]["funding_rows"]),
        pair[0],
    ))
    truncated_funders = len(ranked_funders) > account_clustering.MAX_FUNDERS
    funder_pages, errors = {}, []
    for key, funder_data in ranked_funders[:account_clustering.MAX_FUNDERS]:
        funding = funder_data["funding_rows"][0]
        block = funding.get("block")
        try:
            if isinstance(block, int) and block >= 0:
                block_tag = hex(block)
            elif isinstance(block, str) and block:
                block_tag = block if block.startswith("0x") else hex(int(block)) if block.isdigit() else "latest"
            else:
                block_tag = "latest"
            bytecode = await adapter.rpc("eth_getCode", [funder_data["address"], block_tag])
            if not isinstance(bytecode, str) or bytecode.lower() not in ("0x", "0x0", ""):
                continue
        except (ChainError, ValueError) as exc:
            errors.append({"address": key, "stage": "verify_eoa", "code": getattr(exc, "code", "provider_error"),
                           "message": str(exc)[:200]})
            continue
        try:
            page = await adapter.history(funder_data["address"], limit)
            funder_pages[key] = {"page": page}
        except ChainError as exc:
            errors.append({"address": key, "stage": "history", "code": exc.code, "message": str(exc)[:200]})

    result = account_clustering.build_evm_account_cluster(
        network, validated, adapter.symbol, seed_page, funder_pages,
        truncated_funders=truncated_funders, errors=errors,
    )
    # Second heuristic: wallets that paid into the same exchange deposit address as the seed (S3.6).
    recipients = []
    for item in sorted(seed_page.get("items", []), key=lambda i: str(i.get("timestamp") or ""), reverse=True):
        to = str(item.get("to_address") or "").lower()
        if (account_clustering.confirmed_payment(item) and str(item.get("tx_hash") or "").strip()
                and str(item.get("from_address") or "").lower() == seed_key
                and to and to != seed_key and to not in recipients and not is_burn(network, to)):
            recipients.append(to)
    deposit_pages, checked = {}, 0
    for dep in recipients[:account_clustering.MAX_DEPOSITS]:
        try:
            page = await adapter.history(adapter.validate(dep), limit)
        except (ChainError, InvalidAddress) as exc:
            errors.append({"address": dep, "stage": "deposit_history", "code": getattr(exc, "code", "provider_error"),
                           "message": str(exc)[:200]})
            continue
        checked += 1
        targets = {str(i.get("to_address") or "").lower() for i in page.get("items", []) if i.get("to_address")}
        with connect() as db:
            known = labels_for(db, network, sorted(targets), tenant_id)
        exchange = {a: [l for l in ls if l.get("category") == "exchange"] for a, ls in known.items()}
        prof = account_clustering.deposit_profile(dep, page, {a.lower(): ls for a, ls in exchange.items() if ls})
        if prof:
            deposit_pages[dep] = {"page": page, "profile": prof}
    deposits = account_clustering.deposit_candidates(validated, seed_page, deposit_pages)
    excluded = []
    if deposits:
        import asyncio
        with connect() as db:
            peer_labels = labels_for(db, network, [d["address"] for d in deposits], tenant_id)
        sem = asyncio.Semaphore(5)

        async def peek(addr):
            async with sem:
                try:
                    return await adapter.history(adapter.validate(addr), account_clustering.HOT_WALLET_PAGE)
                except (ChainError, InvalidAddress):
                    return None
        pages = await asyncio.gather(*(peek(d["address"]) for d in deposits))
        kept = []
        for d, page in zip(deposits, pages):
            labels = next((ls for a, ls in peer_labels.items() if a.lower() == d["address"].lower()), [])
            reason = account_clustering.service_wallet_reason(labels, page, d["address"])
            if reason:
                excluded.append({"address": d["address"], "reason": reason})
            else:
                kept.append(d)
        deposits = kept
    result["excluded_service_wallets"] = excluded
    result["candidates"] = (deposits + result["candidates"])[:account_clustering.MAX_CANDIDATES]
    result["candidate_count"] += len(deposits)
    result["deposit_addresses_checked"] = checked
    result["deposit_addresses_found"] = [{"address": d, **v["profile"]} for d, v in deposit_pages.items()]
    if deposits:
        result["method"] = "BOUNDED_EVM_SHARED_DEPOSIT_AND_COMMON_FUNDER_HEURISTICS"
    result["limitations"].append(
        f"Exchange deposit addresses: the {account_clustering.MAX_DEPOSITS} most recent recipients of the seed are checked; an address "
        f"counts as a deposit address only if at least {int(account_clustering.DEPOSIT_SHARE * 100)}% of its outgoing transfers "
        "go to one wallet labelled as an exchange. Senders that are service wallets (labelled exchange, bridge, DeFi or "
        "custodian, or with many different counterparties) are left out: they are other exchanges' withdrawals.")
    result["coverage_status"] = "PARTIAL" if errors or truncated_funders or result["coverage_status"] == "PARTIAL" else "COMPLETE"
    return result


@router.get("/clusters/{network}/{address}/account-model")
async def evm_account_cluster(
    network: str = NET,
    address: str = Path(..., min_length=2, max_length=130),
    limit: int = Query(default=50, ge=1, le=50),
    user=Depends(get_current_user),
):
    """Find weak, provenance-backed common-funder links on EVM networks; never infer ownership."""
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await _guard(_evm_account_cluster(network, address, limit, user.get("tenant_id", "default")))
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    return result


# ------------------------------------------------------------------ UTXO co-spend clustering
async def _utxo_cluster(network: str, address: str, limit: int, hops: int, max_addresses: int, tenant_id: str | None = None, version: int | None = None) -> dict:
    adapter = get_adapter(network)
    if adapter.family != "UTXO":
        raise HTTPException(status_code=501, detail="Co-spend clustering is supported only for UTXO networks")
    validated = adapter.validate(address)
    saved = cluster_corrections.load(tenant_id, network, validated) if tenant_id else []
    if version is not None and version > len(saved):
        raise HTTPException(status_code=422, detail=f"This profile has {len(saved)} correction(s)")
    used = saved if version is None else saved[:version]
    rejected = cluster_corrections.excluded(used)
    histories = {}
    queue = [(validated, 0)]
    queued = {validated}
    errors = []
    invalid_peer_addresses = 0
    address_limit_reached = False
    while queue and len(histories) < max_addresses:
        current, depth = queue.pop(0)
        try:
            page = await adapter.history(current, limit)
            histories[current] = page
        except ChainError as exc:
            histories[current] = {"items": [], "source": adapter.source_name(),
                                  "complete_history": False, "error": str(exc)}
            errors.append({"address": current, "error": str(exc), "code": exc.code})
            continue
        if depth >= hops:
            continue
        peers = set()
        excluded = clustering.bitcoin_exclusions(network, page.get("items", []))
        for item in page.get("items", []):
            if str(item.get("tx_hash") or "").strip() in excluded or str(item.get("tx_hash") or "").strip() in rejected:
                continue
            inputs = item.get("input_addresses")
            if item.get("status") not in account_clustering.CONFIRMED_STATUSES or not isinstance(inputs, list) or current not in inputs:
                continue
            peers.update(value for value in inputs if isinstance(value, str) and value and value != current)
        for peer in sorted(peers):
            try:
                peer = adapter.validate(peer)
            except InvalidAddress:
                invalid_peer_addresses += 1
                continue
            if peer not in queued:
                if len(queued) >= max_addresses:
                    address_limit_reached = True
                    continue
                queued.add(peer)
                queue.append((peer, depth + 1))
    result = clustering.build_utxo_cluster_graph(
        network, validated, histories, max_hops=hops, max_addresses=max_addresses, corrections=used)
    if tenant_id and network == "bitcoin":
        cluster_corrections.describe(result, saved, tenant_id)
    result["errors"] = errors
    result["invalid_peer_addresses"] = invalid_peer_addresses
    result["truncated"] = bool(queue) or address_limit_reached
    result["coverage_status"] = "PARTIAL" if errors or result["truncated"] or any(
        page.get("complete_history") is not True or page.get("next_cursor") for page in histories.values()
    ) else "COMPLETE"
    return result


@router.get("/clusters/{network}/{address}")
async def utxo_address_cluster(
    network: str = NET,
    address: str = Path(..., min_length=2, max_length=130),
    limit: int = Query(default=50, ge=1, le=50),
    hops: int = Query(default=1, ge=1, le=3),
    max_addresses: int = Query(default=10, ge=2, le=25),
    version: int | None = Query(default=None, ge=0, le=1000),
    user=Depends(get_current_user),
):
    """Return bounded, evidence-backed UTXO co-spend links; never infer ownership. ``version`` shows the group as it was after that many corrections."""
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await _guard(_utxo_cluster(network, address, limit, hops, max_addresses, user.get("tenant_id", "default"), version))
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    return result
