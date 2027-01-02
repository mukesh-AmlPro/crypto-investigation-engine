"""Address screening (master prompt section 15). Methodology `screening-0.2`.

One result status per address, decided in this order (the first that applies):
1. Official Sanctions Match      exact, network-aware match on an official list (OFAC today).
2. Verified Illicit Attribution  own label in an illicit category, classified OFFICIALLY CONFIRMED or INDEPENDENTLY VERIFIED.
3. High-Risk Exposure            a direct counterparty is officially sanctioned or carries a verified illicit label
                                 (or, when requested, such an address is reached within 2 hops: indirect exposure).
                                 A chain of payments must lead there in a possible order of time. Two wallets that only
                                 paid the same third one are connected; that is named as a gap and is no exposure.
4. Suspicious / Under Review     weaker evidence: potential or historical sanctions match, illicit labels with lower
                                 classifications, or a record awaiting Super Admin review.
5. No Direct Match Found         the checks ran and found nothing. This is NOT a low-risk finding.
6. Insufficient Data             missing or stale sanctions dataset, or transactions could not be retrieved.
Matching is exact and network-aware; addresses are never fuzzy-matched.
"""
import asyncio
import hashlib
import json
import logging

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.chains.base import ChainError, NotSupported, history_coverage_confidence, now_iso
from app.chains.registry import ORDER, get_adapter
from app.chains.validation import InvalidAddress, detect
from app.db import connect
from app.intel import documented_incidents, sanctions
from app.intel import document_addresses, org_lists, risk_rules, screening_queue, transaction_screenings
from app.intel import advanced, kyt_decisions, kyt_report, screening_case_evidence, transfer_screenings
from app.intel import exposure_breakdown, risk_tiers
from app.intel.poisoning import is_noise
from app.intel.risk import transfers_unknown
from app.intel.labels import labels_for
from app.entitlements import reserve as reserve_search, finish as finish_search

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/intel/screen", tags=["Address screening"])
router.include_router(screening_queue.router)
router.include_router(document_addresses.router)
router.include_router(transaction_screenings.router)
router.include_router(screening_case_evidence.router)
router.include_router(transfer_screenings.router)
router.include_router(kyt_report.router)
router.include_router(advanced.router)
router.include_router(kyt_decisions.router)
METHODOLOGY = "screening-0.2"
BALANCE_SECONDS, FREEZE_SECONDS = 15, 10   # a slow balance source must not hold up the screening
ILLICIT = {"sanctioned", "scam", "ransomware", "darknet", "hack", "mixer", "law-enforcement-seizure"}
VERIFIED = {"OFFICIALLY CONFIRMED", "INDEPENDENTLY VERIFIED"}
SERVICE = {"exchange", "bridge", "defi", "custodian", "merchant", "gambling"}
STATUSES = ["Official Sanctions Match", "Verified Illicit Attribution", "High-Risk Exposure", "Suspicious / Under Review",
            "No Direct Match Found", "Insufficient Data"]
NOTE = ("No direct match does not mean low risk. Screening covers only the sanctions data and labelled intelligence in "
        "AMLPro, and the transactions retrieved from the network's public source.")


Purpose = Literal["general", "sending", "receiving", "p2p_buy", "p2p_sell", "received", "own_wallet", "exchange_deposit", "scam", "investigation"]      # next_step.PURPOSES


class ScreenIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    addresses: list[str] = Field(min_length=1, max_length=25)
    check_exposure: bool = True
    include_indirect: bool = False
    purpose: Purpose = "general"


class ScreenTransactionIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    tx_hash: str = Field(min_length=8, max_length=160)
    purpose: Purpose = "general"


def _label_view(l: dict) -> dict:
    return {"label": l.get("label"), "category": l.get("category"), "classification": l.get("classification"),
            "source": l.get("source"), "source_url": l.get("source_url"), "evidence_reference": l.get("evidence_reference"),
            "confidence": l.get("confidence"), "last_reviewed": l.get("last_reviewed") or l.get("retrieved_at"),
            "review_status": l.get("review_status") or "approved"}


def _frozen(labels):
    """Frozen by Tether or Circle: a decision of the issuer, so it is no illicit attribution of its own."""
    return [l for l in labels if l.get("category") == "issuer-freeze"]


def _strong(labels):
    return [l for l in labels if l.get("category") in ILLICIT and l.get("classification") in VERIFIED
            and (l.get("review_status") or "approved") == "approved"]


def _weak(labels):
    return [l for l in labels if l.get("category") in ILLICIT and l not in _strong(labels)]


async def screen_one(network: str, address: str, adapter, *, check_exposure=True, include_indirect=False,
                     tenant_id="default", pages: int = 1, with_check: bool = False, purpose: str = "general") -> dict:
    """``pages``: how many pages of the history are read. ``with_check``: add the score and the exposure in percent (wallet_check)."""
    reasons, direct, indirect, gaps = [], [], [], []
    page, cp_labels, cp_screens, tiers, traced, trace_state = {}, {}, {}, {}, None, None
    with connect() as db:
        snapshot = sanctions.snapshot_state(db)
        dataset_version = snapshot["last_successful_update"]
        dataset_stale = snapshot["stale"]
        sync_info = sanctions.list_info(db)
        sanc = sanctions.screen_address(db, network, address, snapshot=snapshot)
        own_labels = labels_for(db, network, [address], tenant_id, include_pending=True).get(address, [])
        org_entry = org_lists.lookup(db, tenant_id, network, [address]).get(address)
        from app.features import is_enabled  # switched off by the Super Admin → no custom rules applied
        rules = risk_rules.active_rules(db, tenant_id) if is_enabled(db, tenant_id, "risk_rules") else []
    blacklisted_cps, rule_hits, frozen_cps = [], [], []
    retrieved_at, history_ok = None, None
    source_use = None  # S7.21.01: source and use of funds by category, only when transactions were read
    history_evidence = {"status": "NOT_REQUESTED"}
    if check_exposure:
        try:
            page = await _history(adapter, address, pages)
            retrieved_at, history_ok = now_iso(), True
            coverage = history_coverage_confidence(page.get("complete_history"), page.get("next_cursor"))
            history_evidence = {
                "status": coverage["status"],
                "source": page.get("source") if isinstance(page.get("source"), str) else None,
                "retrieved_at": page.get("retrieved_at") if isinstance(page.get("retrieved_at"), str) else None,
                "transfer_count": len(page.get("items", [])),
            }
            cps = sorted({(t.get("to_address") if t.get("direction") == "out" else t.get("from_address"))
                          for t in page.get("items", []) if t.get("direction") in ("in", "out") and not is_noise(t)}
                         - {None, "coinbase"})  # anyone can write a zero-value row between two wallets; that is not exposure
            with connect() as db:
                cp_labels = labels_for(db, network, cps, tenant_id)
                cp_lists = org_lists.lookup(db, tenant_id, network, cps)
                for cp, entry in cp_lists.items():
                    if entry["list"] == "blacklist":
                        txs = [t["tx_hash"] for t in page["items"] if cp in (t.get("from_address"), t.get("to_address"))][:5]
                        blacklisted_cps.append({"address": cp, "reason": entry["reason"], "transactions": txs})
                cp_categories = {}
                for cp in cps:
                    s = sanctions.screen_address(db, network, cp)
                    cp_screens[cp] = s
                    cats = {l.get("category") for l in cp_labels.get(cp, []) if l.get("category")}
                    if s["classification"] == "Confirmed sanctions address match":
                        cats.add("sanctioned")
                    cp_categories[cp] = cats
                    strong = _strong(cp_labels.get(cp, []))
                    if frozen := _frozen(cp_labels.get(cp, [])):
                        frozen_cps.append({"address": cp, "labels": [_label_view(l) for l in frozen], "transactions": [t["tx_hash"] for t in page["items"] if cp in (t.get("from_address"), t.get("to_address"))][:5]})
                    if s["classification"] == "Confirmed sanctions address match" or strong:
                        txs = [t["tx_hash"] for t in page["items"] if cp in (t.get("from_address"), t.get("to_address"))][:5]
                        direct.append({"address": cp, "sanctions": s["classification"],
                                       "labels": [_label_view(l) for l in strong], "transactions": txs})
                tiers = risk_tiers.tiers_for(db, tenant_id, network, cps[:500])
            source_use = exposure_breakdown.breakdown(page.get("items", []), address, cp_labels, cp_screens, tiers)
            if rules:
                rule_hits = risk_rules.evaluate(rules, page.get("items", []), cp_categories)
            try:  # S6.16: keep categorised transfers so draft rules can be backtested on recent screenings
                with connect() as sample_db:
                    risk_rules.record_sample(sample_db, tenant_id, network, address, page.get("items", []), cp_categories)
            except Exception:  # noqa: BLE001  the sample is optional; screening must not fail because of it
                pass
            if page.get("stopped"):
                gaps.append(f"The source stopped answering after {len(page['items'])} transfers, so later pages are missing. Screen again to read more.")
            if page.get("next_cursor"):
                gaps.append("Only the newest transfers were read, so exposure through older ones is not covered." if pages > 1 else "Exposure checked against the most recent ~50 transfers only.")
        except ChainError as exc:
            history_ok = False
            history_evidence = {"status": "UNAVAILABLE"}
            gaps.append(f"Transactions could not be retrieved: {exc}")
        if include_indirect and direct:
            trace_state = "not_needed"
        if include_indirect and history_ok and not direct:
            from app.intel.trace import trace
            trace_state = "failed"
            try:
                t = traced = await trace(network, address, direction="both", max_hops=2, max_addresses=15, tenant_id=tenant_id)
                indirect = [x for x in t["exposures"] if x["exposure"] == "Indirect exposure"]
                if only := [x for x in t["exposures"] if x["exposure"] == "Connection only"]:
                    gaps.append(f"{len(only)} flagged address(es) within two hops are connected to this one, but no possible chain of payments runs between them, so they "
                                f"are not counted as exposure: {', '.join(x['address'] for x in only[:5])}{' and more' if len(only) > 5 else ''}.")
                trace_state = "limit" if t["summary"]["truncated"] else "read"
                if t["summary"]["truncated"]:
                    gaps.append("Indirect exposure trace reached its address limit.")
            except ChainError as exc:
                gaps.append(f"Indirect exposure trace failed: {exc}")
    else:
        gaps.append("Exposure check was not requested.")

    strong, weak = _strong(own_labels), _weak(own_labels)
    pending = [l for l in own_labels if (l.get("review_status") or "approved") == "pending"]
    if dataset_stale:
        gaps.append(sanc["note"])
    if sanc["classification"] == "Confirmed sanctions address match":
        status = STATUSES[0]
        reasons.append("Exact match for this network in the last verified official sanctions snapshot.")
    elif strong:
        status = STATUSES[1]
        reasons.append("Labelled with an illicit category from an officially confirmed or independently verified source.")
    elif _frozen(own_labels):
        status = STATUSES[2]
        reasons.append(_frozen(own_labels)[0]["label"] + ". That is a decision of the issuer, no court finding.")
    elif direct or indirect:
        status = STATUSES[2]
        reasons.append(f"{len(direct)} direct counterparty(ies) and {len(indirect)} indirect path(s) to sanctioned or "
                       "verified illicit addresses.")
    elif (sanc["classification"] in ("Potential match", "Historical exposure") or weak or pending
          or (org_entry and org_entry["list"] == "blacklist") or blacklisted_cps or rule_hits or frozen_cps):
        status = STATUSES[3]
        if rule_hits:
            names = sorted({h["rule"] for h in rule_hits})
            reasons.append(f"Matched your organisation's risk rule(s): {', '.join(names)}.")
        if org_entry and org_entry["list"] == "blacklist":
            reasons.append("On your organisation's blacklist" + (f": {org_entry['reason']}" if org_entry["reason"] else "") + ".")
        if blacklisted_cps:
            reasons.append(f"Transacted with {len(blacklisted_cps)} address(es) on your organisation's blacklist.")
        if sanc["classification"] != "No match found":
            reasons.append(f"Sanctions: {sanc['classification']}.")
        if weak:
            reasons.append("Illicit-category label from a source that is not independently verified.")
        if frozen_cps:
            reasons.append(f"Dealt with {len(frozen_cps)} address(es) that Tether or Circle froze.")
        if pending:
            reasons.append("An intelligence record for this address is awaiting Super Admin review.")
    elif dataset_stale or (check_exposure and history_ok is False):
        status = STATUSES[5]
        reasons.append("Key data was unavailable, so a 'no match' result cannot be given.")
    else:
        status = STATUSES[4]
        reasons.append("None of the checks found a match.")
    if org_entry and org_entry["list"] == "whitelist":
        reasons.append("On your organisation's whitelist" + (f" ({org_entry['reason']})" if org_entry["reason"] else "")
                       + ". The whitelist is your own decision and does not change sanctions or label results.")
    elif org_entry and status in STATUSES[:3]:
        reasons.append("Also on your organisation's blacklist" + (f": {org_entry['reason']}" if org_entry["reason"] else "") + ".")
    for source in sanctions.match_sources(sanc):
        reasons.append(f"Sanctions evidence: {source}.")
    # Keep the organisation's transfer checks visible even when sanctions take priority.
    if not check_exposure:
        rule_status = "NOT_REQUESTED"
    elif not rules:
        rule_status = "NO_ACTIVE_RULES"
    elif not history_ok:
        rule_status = "UNAVAILABLE"
    elif rule_hits:
        rule_status = "MATCHED"
    elif not history_evidence["transfer_count"]:
        rule_status = "EMPTY_PAGE"
    else:
        rule_status = "NO_HITS_ON_PAGE"
    services = [_label_view(l) for l in own_labels if l.get("category") in SERVICE]
    check = None
    if with_check:
        check = await _check(network, address, adapter, page=page, read=bool(history_ok), own_labels=own_labels, cp_labels=cp_labels, cp_screens=cp_screens, tiers=tiers, sanc=sanc,
                             dataset=dataset_version, stale=dataset_stale, traced=traced, trace_state=trace_state, live=pages > 1, asked=check_exposure, purpose=purpose)
    decided_on = {"network": network, "address": address, "method": METHODOLOGY, "sanctions_list": (dataset_version or {}).get("version_id") or (dataset_version or {}).get("id"),
                  "labels": sorted((str(l.get("id")), str(l.get("last_reviewed") or "")) for l in own_labels if l.get("id")),
                  "organisation_list": [org_entry["list"], org_entry["created_at"]] if org_entry else None, "rules": hashlib.sha256(json.dumps(rules, sort_keys=True, default=str).encode()).hexdigest()[:16] if rules else None,
                  "checks": {"exposure": check_exposure, "indirect": include_indirect}}
    return {
        "decided_on": {**decided_on, "sha256": hashlib.sha256(json.dumps(decided_on, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()},
        "network": network, "address": address, "status": status, "status_rank": STATUSES.index(status) + 1,
        "reasons": reasons,
        "sanctions": {"classification": sanc["classification"], "confirmed": sanc["confirmed"], "potential": sanc["potential"],
                      "historical": sanc["historical"], "dataset_available": dataset_version is not None,
                      "dataset_stale": dataset_stale if dataset_version else None, "dataset_version": dataset_version or {},
                      "sync_status": {key: sync_info[key] for key in (
                          "source", "version_id", "last_successful_sync", "publication_date", "age_hours",
                          "last_failed_sync", "warning")}},
        "labels": [_label_view(l) for l in own_labels], "entity_or_service": services,
        "direct_exposure": direct, "indirect_exposure": indirect,
        "organisation_list": org_entry, "blacklist_interactions": blacklisted_cps, "frozen_interactions": frozen_cps, "rule_hits": rule_hits,
        "rule_status": rule_status,
        "history_evidence": history_evidence,
        "source_use": source_use,
        "freshness": {"screened_at": now_iso(), "transactions_retrieved_at": retrieved_at},
        "data_gaps": gaps, "note": NOTE, **({"check": check} if with_check else {}),
    }


async def _history(adapter, address: str, pages: int) -> dict:
    """One page as the source gives it, or several as the wallet page reads them, so that both show the same score for the same address."""
    if pages <= 1:
        return await adapter.history(address, 50)
    from app.intel.profile import balance_and_history
    balance, items, seen = await balance_and_history(adapter, address, getattr(adapter, "first_view_pages", pages), BALANCE_SECONDS)
    if not seen["pages_fetched"]:
        raise ChainError(seen["history_error"] or "The history could not be read.")
    first = next(iter(seen["source_retrievals"]), {})
    return {"items": items, "complete_history": seen["complete_history"], "next_cursor": seen["next_cursor"], "source": first.get("source") or next(iter(seen["sources"]), None), "retrieved_at": first.get("retrieved_at"), "balance": balance, "stopped": seen["history_error"]}


async def _freeze(network: str, address: str, adapter) -> dict | None:
    """Asks the contracts of USDT and USDC whether the address is blocked now. No answer stays "not known"."""
    from app.intel import stablecoin_freeze
    if not stablecoin_freeze.supported(network):
        return None
    try:
        return await asyncio.wait_for(stablecoin_freeze.freeze_status(network, address, adapter), FREEZE_SECONDS)
    except (ChainError, ValueError, asyncio.TimeoutError, AttributeError):
        return None


async def _check(network: str, address: str, adapter, *, page: dict, read: bool, own_labels: list, cp_labels: dict, cp_screens: dict, tiers: dict, sanc: dict, dataset: dict | None, stale: bool,
                 traced: dict | None, trace_state: str | None, live: bool, asked: bool, purpose: str) -> dict | None:
    """The score and the percentages. Whatever goes wrong here must not take the screening result away."""
    from app.intel import issuer_freezes, profile, risk, wallet_check
    try:
        labels = [l for l in own_labels if (l.get("review_status") or "approved") == "approved"]
        summary, real = profile._wallet_sample(page.get("items") or [])
        omitted = summary["volume_exclusions"]
        whole = page.get("complete_history") is True and not page.get("next_cursor")
        trace, hops_seen, traced = traced, (traced or {}).get("summary"), risk.summarize_trace_exposure(traced)
        _, seen, score = profile.assess_sample(
            network=network, address=address, family=adapter.family, real=real, summary=summary, coverage={"complete_history": whole}, own_labels=labels, cp_labels=cp_labels, cp_screens=cp_screens,
            screen={**sanc, "dataset_available": dataset is not None}, stale=stale, complete=whole and not (omitted["invalid_amount"] or omitted["missing_identity"]), trace_exposure=traced)
        frozen = await _freeze(network, address, adapter) if live else None
        with connect() as db:
            events = next(iter(issuer_freezes.lookup(db, network, [address]).values()), [])
        prices = await wallet_check.quotes(list(dict.fromkeys(wallet_check.price_keys(network, adapter.symbol, real) + wallet_check.balance_keys(network, adapter.symbol, page.get("balance"))))[:80])
        times = sorted(t["timestamp"] for t in real if t.get("timestamp"))
        check = wallet_check.build(
            network=network, address=address, symbol=adapter.symbol, score=score, real=real, labels=labels, cp_labels=cp_labels, cp_screens=cp_screens, tiers=tiers, prices=prices, indirect=trace_state, sanc=sanc, behaviour=seen, balance=page.get("balance"), trace_exposure=traced, hops_seen=hops_seen, items=page.get("items") or [],
            freeze=frozen, freeze_events=events, freeze_asked=live, family=adapter.family, network_name=adapter.name, purpose=purpose, dataset=dataset, stale=stale, screened_at=now_iso(),
            sample={"read": read, "asked": asked, "transfers": len(real), "complete": whole, "from": times[0] if times else None, "to": times[-1] if times else None, "transactions": summary.get("transaction_count_in_sample"), "rows": summary["transfers_in_sample"],
                    "left_out": {"noise": summary["suspected_spam_in_sample"], "unsettled": omitted["unsettled"], "unreadable": omitted["invalid_amount"] + omitted["missing_identity"]},
                    "source": page.get("source"), "retrieved_at": page.get("retrieved_at"), "stopped": bool(page.get("stopped"))})
        if live:                                                                    # one address: what the figures rest on is kept for the advanced report
            check["_sample"] = advanced.sample(network, adapter.symbol, address, page.get("items") or [], real, whole, labels, cp_labels, cp_screens, tiers, prices, score, trace)
        return check
    except Exception:  # noqa: BLE001
        logger.exception("the score of a screening could not be worked out")
        return None


@router.post("")
async def screen(payload: ScreenIn, user=Depends(get_current_user)):
    if payload.network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    adapter = get_adapter(payload.network)
    valid_addresses, invalid, seen = [], [], set()
    entered: dict[str, str] = {}   # the spelling that was typed, kept next to the form the networks compare (S01-02)
    for raw in payload.addresses:
        address = raw.strip()
        try:
            normalized = adapter.validate(address)
        except (InvalidAddress, ValueError) as exc:
            fits = [get_adapter(n).name for n in detect(address) if n in ORDER and n != payload.network][:4]      # the most common slip: the right address on the wrong network
            invalid.append({"address": address, "status": "Invalid address", "reason": str(exc) + (f". It has the form of an address on {', '.join(fits)}. Choose that network if it is the one you use." if fits else "")})
            continue
        if normalized not in seen:
            seen.add(normalized)
            valid_addresses.append(normalized)
            entered[normalized] = address

    # Reserve one wallet search per distinct valid address before doing any
    # provider work. If a batch exceeds the allowance, roll back all reservations.
    reservations = []
    try:
        for _ in valid_addresses:
            reservations.append(reserve_search(user, "wallet_searches"))
    except BaseException:
        for reservation in reservations:
            finish_search(reservation, False)
        raise

    results = []
    for index, (address, reservation) in enumerate(zip(valid_addresses, reservations)):
        try:
            result = await screen_one(payload.network, address, adapter, check_exposure=payload.check_exposure,
                                      include_indirect=payload.include_indirect and len(payload.addresses) == 1,
                                      tenant_id=user.get("tenant_id", "default"), pages=2 if len(valid_addresses) == 1 else 1, with_check=True, purpose=payload.purpose)
        except BaseException:
            finish_search(reservation, False)
            for pending in reservations[index + 1:]:
                finish_search(pending, False)
            raise
        # A provider-history outage returns an explicit Insufficient Data result;
        # release that address's quota rather than charging for a failed lookup.
        succeeded = not payload.check_exposure or result["freshness"]["transactions_retrieved_at"] is not None
        finish_search(reservation, succeeded)
        results.append({**result, "entered_address": entered[address]})

    counts = {s: sum(r["status"] == s for r in results) for s in STATUSES}
    audit.record_standalone("screening.run", actor=user, target_type="network", target_id=payload.network,
                            details={"addresses": len(results), "counts": {k: v for k, v in counts.items() if v}})
    # Saving to the review queue must never hide or fail the screening itself.
    try:
        screening_queue.compare_with_last(results, user)
        screening_queue.record(results, user, METHODOLOGY)
        saved = {"status": "saved"}
    except Exception:
        logger.exception("screening results could not be saved")
        saved = {"status": "unavailable", "warning": "These results could not be saved to your screening queue."}
    advanced.detach(results)
    return {"methodology_version": METHODOLOGY, "network": payload.network, "results": results, "invalid": invalid,
            "counts": counts, "note": NOTE, "queue": saved,
            "indirect_note": None if len(payload.addresses) == 1 else "Indirect exposure is checked only when screening one address."}


async def _transaction_check(network: str, adapter, tx: dict, roles: dict, executed: bool | None, user: dict, truncated: bool, purpose: str) -> dict | None:
    """The transaction score and its facts. A failure here must not take the screening result away."""
    from app.intel import transaction_check
    try:
        return await transaction_check.build(network, adapter.symbol, {**tx, "tx_hash": tx.get("tx_hash") or ""}, roles={a: sorted(r, key=ROLE_ORDER.index) for a, r in roles.items()}, executed=executed,
                                             tenant_id=user.get("tenant_id", "default"), parties_truncated=truncated, purpose=purpose, screened_at=now_iso())
    except Exception:  # noqa: BLE001
        logger.exception("the score of a transaction screening could not be worked out")
        return None


ROLE_ORDER = ["sender", "receiver", "owner", "spender", "operator", "token or contract", "named in a log"]


def _role(place: str) -> str:
    """What an address did in the transaction, from the field that named it."""
    field = place.rsplit(".", 1)[-1]
    if field in ("contract_address", "token_address", "contract"):
        return "token or contract"
    if field in ("owner", "spender", "operator"):
        return field
    if field == "address":
        return {"inputs": "sender", "outputs": "receiver"}.get(place.split(".")[0], "named in a log")
    return "sender" if field in ("from_address", "from", "sender") else "receiver"


@router.post("/transaction")
async def screen_transaction(payload: ScreenTransactionIn, user=Depends(get_current_user)):
    """Screen the distinct addresses directly present in one normalized blockchain transaction."""
    if payload.network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    reservation = reserve_search(user, "transaction_searches")
    try:
        adapter = get_adapter(payload.network)
        try:
            tx = await adapter.transaction(payload.tx_hash)
        except NotSupported as exc:
            raise HTTPException(status_code=501, detail={"code": "not_supported", "message": str(exc)}) from exc
        except ChainError as exc:
            raise HTTPException(status_code=502, detail={"code": "provider_error",
                                "message": "The configured transaction provider could not retrieve this transaction."}) from exc
        except (InvalidAddress, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        candidates, places = [], {}   # places: the fields in which each address stood (R01-07)
        candidate_cap = 200
        candidates_truncated = False
        for key in ("from_address", "to_address", "from", "to", "sender", "recipient",
                    "contract_address", "token_address", "contract"):
            value = tx.get(key)
            if isinstance(value, str):
                candidates.append(value)
                places.setdefault(value.strip(), set()).add(key)
        for key in ("transfers", "inputs", "outputs", "token_transfers", "erc20_transfers",
                    "trc20_transfers", "internal_calls", "calls", "logs", "events"):
            for item in tx.get(key) or []:
                if not isinstance(item, dict):
                    continue
                for field in ("from_address", "to_address", "from", "to", "address", "sender",
                              "recipient", "owner", "spender", "operator", "contract",
                              "contract_address", "token_address"):
                    value = item.get(field)
                    if isinstance(value, str):
                        if len(candidates) >= candidate_cap:
                            candidates_truncated = True
                            break
                        candidates.append(value)
                        places.setdefault(value.strip(), set()).add(f"{key}.{field}")
                if candidates_truncated:
                    break
            if candidates_truncated:
                break
        addresses, invalid, seen = [], [], set()
        addresses_truncated = candidates_truncated
        normalized_seen = set()
        for raw in candidates:
            value = raw.strip()
            if not value or value in seen:
                continue
            seen.add(value)
            try:
                normalized = adapter.validate(value)
            except (InvalidAddress, ValueError) as exc:
                invalid.append({"address": value, "reason": str(exc)})
                continue
            if normalized in normalized_seen:
                continue
            if len(addresses) >= 25:
                addresses_truncated = True
                break
            normalized_seen.add(normalized)
            addresses.append({"address": normalized})
        roles: dict[str, set] = {}
        for raw, fields in places.items():
            try:
                roles.setdefault(adapter.validate(raw), set()).update(_role(f) for f in fields)
            except (InvalidAddress, ValueError):
                continue
        failed = str(tx.get("status") or "").lower() in ("failed", "reverted")
        if not addresses:
            raise HTTPException(status_code=422, detail="Transaction contained no valid screenable addresses")
        results = []
        for item in addresses:
            results.append(await screen_one(payload.network, item["address"], adapter,
                                            check_exposure=False, include_indirect=False,
                                            tenant_id=user.get("tenant_id", "default")))
            results[-1]["roles"] = sorted(roles.get(item["address"], set()), key=ROLE_ORDER.index)
            if failed:
                results[-1]["reasons"].append("The transaction failed, so nothing moved. This address is named in it, and no funds were sent or received by it.")
        counts = {status: sum(item["status"] == status for item in results) for status in STATUSES}
        audit.record_standalone("screening.transaction_run", actor=user, target_type="transaction",
                                target_id=f"{payload.network}:{payload.tx_hash}"[:180],
                                details={"addresses_screened": len(results),
                                         "counts": {key: value for key, value in counts.items() if value}})
        result = {
            "network": payload.network, "tx_hash": tx.get("tx_hash") or payload.tx_hash,
            "transaction": {key: tx.get(key) for key in ("timestamp", "block", "status", "fee", "fee_asset", "source", "source_url")},
            "executed": False if failed else True if str(tx.get("status") or "").lower() in ("success", "confirmed", "ok") else None,
            "addresses_screened": len(results), "addresses_truncated": addresses_truncated,
            "results": results, "invalid_addresses": invalid,
            "counts": counts,
            "overall": transaction_screenings.overall(results, addresses_truncated, transfers_unknown(tx),
                                                     documented_incidents.find(payload.network, payload.tx_hash)),
            "scope": transaction_screenings.SCOPE,
            "check": await _transaction_check(payload.network, adapter, tx, roles, False if failed else True if str(tx.get("status") or "").lower() in ("success", "confirmed", "ok") else None, user, addresses_truncated, payload.purpose),
            "note": "Each distinct transaction participant was screened against the currently loaded blockchain-address sanctions dataset and approved/pending intelligence labels. This does not establish ownership or intent.",
        }
    except BaseException:
        finish_search(reservation, False)
        raise
    finish_search(reservation, True)
    # S7.21.02: saving the screening (and its participants to the review queue) must never hide or fail the result.
    try:
        result["saved"] = {"status": "saved", "id": transaction_screenings.record(result, user, METHODOLOGY)}
        screening_queue.record(results, user, METHODOLOGY)
    except Exception:
        logger.exception("transaction screening could not be saved")
        result["saved"] = {"status": "unavailable",
                           "warning": "This screening could not be saved to your screening history or queue."}
    return result


# Analyst dispositions are separate review records. They never modify sanctions,
# intelligence labels, alerts, or risk calculations.
from typing import Literal as _DispositionLiteral
import uuid as _disposition_uuid
from datetime import datetime as _DispositionDateTime, timezone as _DispositionTimezone
from fastapi import Query as _DispositionQuery


class ScreeningDispositionIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    subject_type: _DispositionLiteral["address", "transaction", "alert"]
    subject_id: str = Field(min_length=1, max_length=256)
    decision: _DispositionLiteral["confirm", "reject", "escalate"]
    rationale: str = Field(min_length=1, max_length=2000)
    case_id: str | None = Field(default=None, min_length=1, max_length=80)


def _ensure_disposition_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS screening_dispositions (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        network TEXT NOT NULL,
        subject_type TEXT NOT NULL CHECK(subject_type IN ('address','transaction','alert')),
        subject_id TEXT NOT NULL,
        decision TEXT NOT NULL CHECK(decision IN ('confirm','reject','escalate')),
        rationale TEXT NOT NULL,
        case_id TEXT,
        analyst_user_id TEXT NOT NULL,
        analyst_email TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""")
    db.execute("""CREATE INDEX IF NOT EXISTS idx_screening_disposition_subject
                  ON screening_dispositions(tenant_id,network,subject_type,subject_id,created_at)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS screening_dispositions_no_update
                  BEFORE UPDATE ON screening_dispositions
                  BEGIN SELECT RAISE(ABORT, 'screening dispositions are append-only'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS screening_dispositions_no_delete
                  BEFORE DELETE ON screening_dispositions
                  BEGIN SELECT RAISE(ABORT, 'screening dispositions are append-only'); END""")


def _disposition_subject(db, payload, user):
    import re
    from app.chains.registry import ALL_NETWORKS, get_adapter
    if payload.network not in ALL_NETWORKS:
        raise HTTPException(status_code=404, detail="Unsupported network")
    subject_id = payload.subject_id.strip()
    if not subject_id:
        raise HTTPException(status_code=422, detail="A non-empty subject ID is required")
    if payload.subject_type == "alert":
        from app.intel import monitoring
        monitoring.ensure_schema(db)
        alert = monitoring._get_alert(db, subject_id, user)
        if alert["network"] != payload.network:
            raise HTTPException(status_code=422, detail="Alert network does not match")
        return alert["case_id"] or payload.case_id, subject_id
    if payload.subject_type == "address":
        try:
            subject_id = get_adapter(payload.network, include_disabled=True).validate(subject_id)
        except (InvalidAddress, ValueError):
            raise HTTPException(status_code=422, detail="Invalid address for the selected network")
        return payload.case_id, subject_id

    # Match the established chain transaction route syntax. This is local
    # input-shape validation only; no provider is called and no transaction is fetched.
    if not re.fullmatch(r"[A-Za-z0-9_\-+/=:]{8,160}", subject_id):
        raise HTTPException(status_code=422, detail="Invalid transaction hash format")
    return payload.case_id, subject_id


@router.post("/dispositions", status_code=201)
def create_screening_disposition(payload: ScreeningDispositionIn, user=Depends(get_current_user)):
    rationale = payload.rationale.strip()
    subject_id = payload.subject_id.strip()
    if not rationale:
        raise HTTPException(status_code=422, detail="A non-empty rationale is required")
    if not subject_id:
        raise HTTPException(status_code=422, detail="A non-empty subject ID is required")
    tenant_id = str(user.get("tenant_id") or "default")
    disposition_id = str(_disposition_uuid.uuid4())
    created_at = _DispositionDateTime.now(_DispositionTimezone.utc).isoformat()
    with connect() as db:
        _ensure_disposition_schema(db)
        case_id, subject_id = _disposition_subject(db, payload, user)
        if case_id:
            from app.case_management import ensure_case
            ensure_case(db, case_id, user)
        db.execute("BEGIN IMMEDIATE")
        db.execute("""INSERT INTO screening_dispositions
                      (id,tenant_id,network,subject_type,subject_id,decision,rationale,case_id,
                       analyst_user_id,analyst_email,created_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                   (disposition_id, tenant_id, payload.network, payload.subject_type, subject_id,
                    payload.decision, rationale, case_id, str(user.get("id") or ""),
                    str(user.get("email") or ""), created_at))
        details = {"disposition_id": disposition_id, "network": payload.network,
                   "subject_type": payload.subject_type, "subject_id": subject_id,
                   "decision": payload.decision, "rationale": rationale, "case_id": case_id}
        audit.record(db, "screening.disposition_recorded", actor=user,
                     target_type="screening_disposition", target_id=disposition_id,
                     tenant_id=tenant_id, details=details)
        if case_id:
            from app.case_management import record_event
            record_event(db, case_id, "screening_disposition_recorded", user.get("email", ""),
                         details, user=user)
    return {"id": disposition_id, "network": payload.network, "subject_type": payload.subject_type,
            "subject_id": subject_id, "decision": payload.decision, "rationale": rationale,
            "case_id": case_id, "analyst_user_id": str(user.get("id") or ""),
            "analyst_email": str(user.get("email") or ""), "created_at": created_at,
            "meaning": "Analyst review only; this record does not change sanctions facts or risk scores."}


@router.get("/dispositions")
def list_screening_dispositions(network: str = _DispositionQuery(min_length=2, max_length=40),
                                 subject_type: _DispositionLiteral["address", "transaction", "alert"] = "address",
                                 subject_id: str = _DispositionQuery(min_length=1, max_length=256),
                                 limit: int = _DispositionQuery(default=100, ge=1, le=500),
                                 user=Depends(get_current_user)):
    tenant_id = str(user.get("tenant_id") or "default")
    with connect() as db:
        _ensure_disposition_schema(db)
        from app.case_management import can_edit_case
        meaning = "Analyst review history only; it does not change sanctions facts or risk scores."
        if subject_type == "alert":
            from app.intel import monitoring
            monitoring.ensure_schema(db)
            try:
                monitoring._get_alert(db, subject_id, user)
            except HTTPException as exc:
                if exc.status_code != 404:
                    raise
                return {"items": [], "meaning": meaning}

        # Stream the scoped history so inaccessible cases cannot consume the caller's limit.
        rows = db.execute("""SELECT id,network,subject_type,subject_id,decision,rationale,case_id,
                                    analyst_user_id,analyst_email,created_at
                             FROM screening_dispositions
                             WHERE tenant_id=? AND network=? AND subject_type=? AND subject_id=?
                             ORDER BY created_at DESC,id DESC""",
                          (tenant_id, network, subject_type, subject_id))
        visible = []
        case_access = {}
        for row in rows:
            case_id = row["case_id"]
            if case_id:
                if case_id not in case_access:
                    case = db.execute("SELECT * FROM cases WHERE id=? AND tenant_id=?",
                                      (case_id, tenant_id)).fetchone()
                    case_access[case_id] = case is not None and can_edit_case(case, user)
                if not case_access[case_id]:
                    continue
            visible.append(dict(row))
            if len(visible) == limit:
                break
    return {"items": visible, "meaning": meaning}
