"""Wallet intelligence: one profile built from normalised chain data,
labels, sanctions screening, behaviour and risk."""
import asyncio
import time
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, localcontext

from app import address_index
from app.chains import replaced
from app.chains.base import CACHE, ChainError, NotSupported, RepeatedRows, address_key, now_iso, read_lists
from app.chains.registry import get_adapter
from app.db import connect
from app.intel import balance_reconciliation, dna, timing, exposure_breakdown, funding, history_notice, risk_tiers, assistant, behaviour, incidents, risk, risk_history, sanctions, wallet_time
from app.intel.fund_models import _instrument
from app.intel.poisoning import _identity, is_noise, is_unsettled
from app.intel.labels import labels_for

HIGH_RISK = set(risk.HIGH_RISK_CATEGORIES) - {"gambling"}


def sample_amount(value) -> Decimal | None:
    try:
        d = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return d if d.is_finite() and abs(d.adjusted()) <= 120 else None


HISTORY_SECONDS = 60  # a slow source gives what it has; the page must not wait without end


async def collect_history(adapter, address: str, pages: int, start: str | None = None) -> tuple[list, dict]:
    deadline = time.monotonic() + HISTORY_SECONDS
    items, cursor, fetched, complete, note, error = [], start, 0, None, adapter.history_note, None
    sources = set()
    source_retrievals = []
    seen_cursors = set()
    partial_note, read, fees, repeats, repeated = None, [], [], RepeatedRows(), 0
    for _ in range(pages):
        try:
            page = await asyncio.wait_for(adapter.history(address, 50, cursor), timeout=max(0.001, deadline - time.monotonic()))
        except asyncio.TimeoutError:
            error = "The history source took too long. What is shown was read before that; the rest is unknown."
            break
        except NotSupported as exc:
            error = str(exc)
            break
        except ChainError as exc:
            error = str(exc)
            break
        fetched += 1
        read.append(page)
        fees.append(page.get("fees_paid"))
        fresh = repeats.page(page["items"])  # a page can start with rows of the page before, when new transfers arrived in between
        repeated += len(page["items"]) - len(fresh)
        items += fresh
        sources.add(page.get("source"))
        retrieval = {key: page[key] for key in ("source", "source_url", "retrieved_at", "from_cache") if page.get(key)}
        retrieval["data_kind"] = "history"
        if any(retrieval.get(key) for key in ("source", "source_url", "retrieved_at")):
            retrieval.update(page=fetched, scanned_range=page.get("scanned_range"),
                             returned_transfers=len(page["items"]))
            source_retrievals.append(retrieval)
        complete, note = page.get("complete_history"), page.get("coverage_note") or note
        if page.get("partial_note"):
            partial_note = partial_note or page["partial_note"]
        if page.get("partial_source") or page.get("history_coverage") == "bounded":
            partial_note = partial_note or page.get("coverage_note") or "A source returned partial history."
        cursor = page.get("next_cursor")
        if cursor in (None, ""):
            break
        if not isinstance(cursor, str) or cursor in seen_cursors:
            error = "The history source returned an invalid or repeated cursor."
            cursor = None
            break
        seen_cursors.add(cursor)
    if partial_note:
        note = partial_note
    items, moved, note = await replaced.settle_pages(adapter, items, read, note, min(replaced.SECONDS, deadline - time.monotonic()))
    if fetched and (partial_note or error or cursor):
        complete = False
    return items, {"pages_fetched": fetched, "complete_history": complete if fetched else None, "more_available": bool(cursor),
                   "next_cursor": cursor, "coverage_note": note, "history_error": error, "sources": sorted(s for s in sources if s),
                   "source_retrievals": source_retrievals, "replaced_blocks": moved, "repeated_rows": repeated, "fees_paid": _fee_sum(fees), "lists": read_lists(read, items)}


def _fee_sum(pages: list) -> dict | None:
    """The fees of the transactions this address sent, where every page lists them: the sum in base units, and whether each one was a whole number."""
    if not pages or any(not isinstance(page, list) for page in pages):
        return None
    values = [str(fee) for page in pages for _, fee in page]
    exact = all(v.isdigit() for v in values)
    return {"raw": str(sum(map(int, values))) if exact else None, "transactions": len(values), "exact": exact}


def _asset_names(volumes: dict) -> dict:
    """Retain single-symbol keys for older consumers. Disambiguate across the whole wallet."""
    counts = Counter(asset for asset, _, _ in volumes)
    names, used = {}, set()
    for key in volumes:
        asset, contract, token_id = key
        label = asset
        if counts[asset] > 1 or token_id:
            label = f"{asset} ({contract or 'native'})" + (f" #{token_id}" if token_id else "")
        # A provider may itself send a symbol that looks like our qualified name.
        name, suffix = label, 1
        while name in used:
            suffix += 1
            name = f"{label} [{suffix}]"
        used.add(name)
        names[key] = name
    return names


def summarise(items: list, address: str) -> dict:
    summary, _ = _wallet_sample(items)
    return summary


def _wallet_sample(items: list) -> tuple[dict, list]:
    with localcontext() as ctx:
        # Match snapshot precision. The default Decimal context rounds large token amounts.
        ctx.prec = max(ctx.prec, 200)
        return _summarise(items)


def _summarise(items: list) -> tuple[dict, list]:
    dated = sorted([t for t in items if t.get("timestamp")], key=lambda t: t["timestamp"])
    volumes = defaultdict(lambda: {"incoming": Decimal(0), "outgoing": Decimal(0), "in_count": 0, "out_count": 0, "contract": None})
    excluded = {"unsettled": 0, "invalid_amount": 0, "missing_identity": 0}
    cps, movements, unreadable = {}, [], Counter()
    for t in items:
        d = t.get("direction")
        if is_noise(t):
            continue
        if is_unsettled(t):
            excluded["unsettled"] += 1
            continue
        if d not in ("in", "out"):
            continue
        amount = sample_amount(t.get("amount"))
        if amount is None or amount <= 0:
            excluded["invalid_amount"] += 1
            if t.get("amount") is None:
                unreadable[str(t.get("asset") or "").strip() or "unnamed", t.get("contract")] += 1
            continue
        contract, token_id = _instrument(t)
        asset = str(t.get("asset") or "").strip()
        kind = t.get("kind")
        missing = (not asset or (not contract and (kind in ("token", "multi_token", "nft") or bool(token_id)))
                   or (kind in ("nft", "multi_token") and not token_id))
        key = (asset, contract, token_id)
        if missing:
            excluded["missing_identity"] += 1
        else:
            movements.append((t, key))
            v = volumes[key]
            v["contract"] = contract or None
            v["incoming" if d == "in" else "outgoing"] += amount
            v["in_count" if d == "in" else "out_count"] += 1
        cp = t.get("from_address") if d == "in" else t.get("to_address")
        if not cp or cp == "coinbase":
            continue
        cp = _identity(cp)
        c = cps.setdefault(cp, {"address": cp, "in_count": 0, "out_count": 0, "assets": defaultdict(lambda: {"in": Decimal(0), "out": Decimal(0)}),
                                "first_seen": t.get("timestamp"), "last_seen": t.get("timestamp"), "tx_hashes": []})
        c["in_count" if d == "in" else "out_count"] += 1
        if not missing:
            c["assets"][key][d] += amount
        else:
            # Still screen the observed counterparty even if no asset can be priced or summed.
            c["amounts_omitted"] = c.get("amounts_omitted", 0) + 1
        ts = t.get("timestamp")
        if ts:
            c["first_seen"] = min(filter(None, [c["first_seen"], ts]))
            c["last_seen"] = max(filter(None, [c["last_seen"], ts]))
        if len(c["tx_hashes"]) < 5:
            c["tx_hashes"].append(t["tx_hash"])
    cp_list = sorted(cps.values(), key=lambda c: -(c["in_count"] + c["out_count"]))
    names = _asset_names(volumes)
    # Value-based panels group by asset name. Give them the same qualified keys
    # without changing the source symbol on evidence, searches or citations.
    eligible = [t if names[key] == t.get("asset") else {**t, "asset": names[key]} for t, key in movements]
    for c in cp_list:
        c["assets"] = {names[k]: {"in": str(v["in"]), "out": str(v["out"])} for k, v in c["assets"].items()}
        c["interactions"] = c["in_count"] + c["out_count"]
    return {
        "transfers_in_sample": len(items),
        "suspected_spam_in_sample": sum(is_noise(t) for t in items),
        "transaction_count_in_sample": len({t["tx_hash"] for t in items}),
        "first_seen_in_sample": dated[0]["timestamp"] if dated else None,
        "last_seen_in_sample": dated[-1]["timestamp"] if dated else None,
        "volume_exclusions": excluded,
        "volumes": [{"asset": a, "contract": v["contract"], "incoming": str(v["incoming"]), "outgoing": str(v["outgoing"]),
                     "net": format(v["incoming"] - v["outgoing"], "f"), "in_count": v["in_count"], "out_count": v["out_count"], **({"token_id": tid} if tid else {})}
                    for (a, _, tid), v in volumes.items()],
        "unknown_amounts": [{"asset": a, "contract": c, "transfers": n} for (a, c), n in unreadable.most_common(50)],  # in no total above
        "counterparties": cp_list,
    }, eligible


def defi_exposure(counterparties: list[dict]) -> dict:
    """Direct transfers with labelled DeFi protocol contracts in the retrieved sample, grouped by protocol."""
    protocols: dict[str, dict] = {}
    for c in counterparties:
        defi_labels = [l for l in c.get("labels") or [] if l.get("category") == "defi"]
        if not defi_labels:
            continue
        label = defi_labels[0]
        name = label.get("entity") or label.get("label")
        p = protocols.setdefault(name, {"protocol": name, "interactions": 0, "in_count": 0, "out_count": 0,
                                        "assets": set(), "contracts": []})
        p["interactions"] += c.get("interactions", 0)
        p["in_count"] += c.get("in_count", 0)
        p["out_count"] += c.get("out_count", 0)
        p["assets"].update((c.get("assets") or {}).keys())
        p["contracts"].append({"address": c["address"], "label": label.get("label"),
                               "classification": label.get("classification"), "source": label.get("source"),
                               "source_url": label.get("source_url")})
    rows = sorted(protocols.values(), key=lambda p: (-p["interactions"], p["protocol"]))
    for p in rows:
        p["assets"] = sorted(p["assets"])
    return {"protocols": rows, "note": (
        "Direct transfers between this wallet and labelled DeFi protocol contracts in the retrieved sample. Activity "
        "routed through unlabelled routers, aggregators or pools is not counted, and an interaction does not show "
        "ownership or intent.")}


async def balance_and_history(adapter, address: str, pages: int, balance_seconds: float | None = None) -> tuple[dict, list, dict]:
    """Balance and history at the same time. A failed balance is an {"error"}; an incomplete token list is filled with tokens the history shows."""
    async def balance():
        try:
            return await asyncio.wait_for(adapter.balance(address), balance_seconds)
        except asyncio.TimeoutError:
            return {"error": "The balance source took too long."}
        except ChainError as exc:
            return {"error": str(exc), "code": exc.code}
    reading = asyncio.create_task(balance())
    try:
        items, coverage = await collect_history(adapter, address, pages)
        result = await reading
    finally:
        reading.cancel()
    if result.get("token_balances_note") and hasattr(adapter, "add_tokens_seen"):
        seen = [(address_key(t["contract"]), t.get("asset")) for t in items
                if isinstance(t.get("contract"), str) and t["contract"].strip()
                and t.get("direction") in ("in", "out") and not is_noise(t) and not is_unsettled(t)]
        result = await adapter.add_tokens_seen(address, result, seen)
    return result, items, coverage


def assess_sample(*, network: str, address: str, family: str, real: list, summary: dict, coverage: dict, own_labels: list, cp_labels: dict, cp_screens: dict,
                  screen: dict, stale: bool, complete: bool, trace_exposure: dict | None = None) -> tuple[dict, dict, dict]:
    """Exposure, behaviour and risk score of one address from the transfers that were read. The wallet page and the screening both use it, so that they cannot disagree."""
    cp_addrs = [c["address"] for c in summary["counterparties"]]
    direct = [{"address": cp, "classification": s["classification"], "entities": [m["entity_name"] for m in s["confirmed"] + s["potential"]]}
              for cp, s in cp_screens.items() if s["classification"] in ("Confirmed sanctions address match", "Potential match")]
    historical = [{"address": cp} for cp, s in cp_screens.items() if s["classification"] == "Historical exposure"]
    high_risk = [{"address": cp, "labels": [l["label"] for l in ls],
                  "freeze_only": all(l.get("category") == risk.FREEZE for l in ls if l.get("category") in HIGH_RISK)} for cp, ls in cp_labels.items()
                 if any(l.get("category") in HIGH_RISK and l.get("category") != "sanctioned" for l in ls)]
    exposure = {"direct_sanctioned": direct, "direct_high_risk": high_risk, "historical_sanctioned": historical,
                "indirect": "Run a fund-flow trace (2+ hops) to measure indirect exposure.",
                "classification": ("Direct exposure" if direct else "Historical exposure" if historical else
                                   "No direct exposure found in sample" if cp_addrs and not stale and len(cp_addrs) <= 500 else "Insufficient data")}
    beh = behaviour.analyse(real, address, family, network, complete=coverage.get("complete_history"))
    score = risk.assess(sanctions=screen, exposure=exposure, behaviour=beh, labels=own_labels, counterparty_labels=cp_labels,
                        coverage={"transfers": len(real), "complete_history": complete}, counterparties=summary["counterparties"],
                        last_seen=max((t["timestamp"] for t in real if t.get("timestamp")), default=None), trace_exposure=trace_exposure)
    return exposure, beh, score


async def build_profile(network: str, address: str, pages: int = 2, tenant_id: str = "default") -> dict:
    adapter = get_adapter(network)
    a = adapter.validate(address)
    result = {"network": network, "network_name": adapter.name, "address": a, "generated_at": now_iso(),
              "family": adapter.family, "sources": adapter.sources}
    if pages == 2:  # the default first view; slow sources (one RPC call per transaction) show one short page first
        pages = getattr(adapter, "first_view_pages", pages)
    result["balance"], items, coverage = await balance_and_history(adapter, a, pages)
    summary, real = _wallet_sample(items)
    coverage["eligible_movements"] = len(real)
    omitted = summary["volume_exclusions"]
    value_complete = bool(coverage.get("complete_history")) and not (omitted["invalid_amount"] or omitted["missing_identity"])
    coverage["transfers"] = len(items)
    result.update(summary)
    result["coverage"] = coverage
    result["balance_check"] = balance_reconciliation.compare(adapter, items, result["balance"] or {}, coverage)
    result["transfers"] = items[:300]
    with connect() as db:
        own_labels = labels_for(db, network, [a], tenant_id).get(a, [])
        cp_addrs = [c["address"] for c in summary["counterparties"]]
        cp_labels = labels_for(db, network, cp_addrs, tenant_id)
        snapshot = sanctions.snapshot_state(db)
        screen = sanctions.screen_address(db, network, a, snapshot=snapshot)
        screen["dataset_available"] = snapshot["last_successful_update"] is not None
        screen["dataset_stale"] = snapshot["stale"] if screen["dataset_available"] else None
        screen["list"] = sanctions.list_info(db)
        cp_screens = {cp: sanctions.screen_address(db, network, cp, snapshot=snapshot) for cp in cp_addrs[:500]}
        tier_map = risk_tiers.tiers_for(db, tenant_id, network, [a] + cp_addrs[:500])
        research_obs = None
        if network == "bitcoin":
            from app.intel.bitcoinheist import observed_for
            research_obs = observed_for(db, a)
        from app.policy_templates import current as current_policy
        workspace_policy = current_policy(db, tenant_id)
        from app.intel.entity_groups import groups_for
        entity_groups = groups_for(db, tenant_id, network, a)
        from app.intel.mbal_import import lookup as mbal_lookup
        mbal_labels = mbal_lookup(db, network, a)
        incident_matches = incidents.accepted_for_address(db, network, a) + incidents.accepted_for_addresses(db, network, cp_addrs, limit=50)
        incident_matches = list({m["id"]: m for m in incident_matches}.values())
    for c in result["counterparties"]:
        c["labels"], c["code"] = cp_labels.get(c["address"], []), address_index.short(network, c["address"])
        c["sanctions"] = cp_screens.get(c["address"], {}).get("classification")
    exposure, beh, score = assess_sample(network=network, address=a, family=adapter.family, real=real, summary=summary, coverage=coverage, own_labels=own_labels, cp_labels=cp_labels,
                                         cp_screens=cp_screens, screen=screen, stale=snapshot["stale"], complete=value_complete)
    helper = assistant.analyse(items, a, network, cp_labels, coverage, beh)
    source_retrievals = list(coverage.get("source_retrievals", []))
    balance = result.get("balance") or {}
    if isinstance(balance, dict) and any(balance.get(key) for key in ("source", "source_url", "retrieved_at")):
        source_retrievals.append({**{key: balance[key] for key in ("source", "source_url", "retrieved_at", "from_cache") if balance.get(key)},
                                  "data_kind": "balance"})
    retrieved_times = [item["retrieved_at"] for item in source_retrievals if item.get("retrieved_at")]
    coverage["source_retrievals"] = [item for item in source_retrievals if item.get("data_kind") == "history"]
    data_freshness = {
        "retrieved_at": max(retrieved_times) if retrieved_times else None,
        "assembled_at": now_iso(),
        "cache_ttl_seconds": CACHE.ttl,
        "source_retrievals": source_retrievals,
    }
    result.update({
        "labels": own_labels, "contract_type": address_index.find(network, a), "sanctions": screen, "exposure": exposure, "behaviour": beh, "assistant": helper,
        "behaviour_profile": dna.profile(real, a),
        "timing": timing.view(real),   # S3.18.02: 7×24 UTC grid and gap statistics per transfer or transaction
        "time_view": wallet_time.view(real, a, value_complete),
        "exposure_breakdown": exposure_breakdown.breakdown(real, a, cp_labels, cp_screens, tier_map),
        "workspace_risk_tier": tier_map.get(a),
        "research_observation": research_obs,
        "entity_groups": entity_groups,
        "mbal_labels": mbal_labels,
        "first_funder": funding.first_funder(real, a, value_complete, cp_labels, cp_screens),
        "exchange_endpoints": funding.exchange_endpoints(real, a, cp_labels),
        "destination_priority": funding.destination_priority(real, a, cp_labels, cp_screens),
        "defi_exposure": defi_exposure(result["counterparties"]),
        "incident_matches": incident_matches,
        "risk": score,
        "history_notice": history_notice.assess(transfers=len(items), first_seen=summary["first_seen_in_sample"], last_seen=summary["last_seen_in_sample"],
                                                complete_history=coverage.get("complete_history")),
        "data_freshness": data_freshness,
        "limitations": [coverage["coverage_note"],
                        "Counts, volumes, first/last seen describe the retrieved sample, not necessarily the full history."
                        if not coverage.get("complete_history") else "Full history retrieved from the source.",
                        "Fund movement does not establish ownership or control of a wallet."],
    })
    if any(omitted.values()):
        result["limitations"].append(
            f"Value analysis used {len(real)} of {len(items)} retrieved rows. Exclusions include "
            f"{omitted['unsettled']} unsettled, {omitted['invalid_amount']} invalid or non-positive amounts "
            f"and {omitted['missing_identity']} incomplete asset identifiers."
        )
    from app.policy_templates import evaluate as evaluate_policy
    own_cats = [str(l.get("category") or "") for l in own_labels]
    if screen.get("classification") in ("Confirmed sanctions address match", "Potential match"):
        own_cats.append("sanctioned")
    result["policy_check"] = evaluate_policy(workspace_policy, result["risk"], own_cats)
    try:
        result["risk_history"] = {"status": "recorded", "assessment_id": risk_history.record_assessment(
            network, a, tenant_id, result["risk"])}
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Wallet risk assessment history could not be recorded")
        result["risk_history"] = {"status": "unavailable",
                                  "warning": "The risk assessment was calculated but could not be saved to history."}
    return result
