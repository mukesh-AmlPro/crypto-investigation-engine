"""Wallet intelligence: one profile built from normalised chain data,
labels, sanctions screening, behaviour and risk."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from app.chains.base import ChainError, NotSupported, now_iso
from app.chains.registry import get_adapter
from app.db import connect
from app.intel import assistant, behaviour, incidents, risk, sanctions
from app.intel.labels import labels_for

HIGH_RISK = set(risk.HIGH_RISK_CATEGORIES) - {"gambling"}


def _d(v):
    try:
        return Decimal(str(v)) if v not in (None, "") else Decimal(0)
    except InvalidOperation:
        return Decimal(0)


async def collect_history(adapter, address: str, pages: int) -> tuple[list, dict]:
    items, cursor, fetched, error = [], None, 0, None
    sources, notes, page_provenance = set(), [], []
    completeness_flags = []
    nft_coverage_pages, vault_coverage_pages, protocol_coverage_pages = [], [], []
    vault_events, protocol_events = [], []
    for _ in range(pages):
        try:
            page = await adapter.history(address, 50, cursor)
        except NotSupported as exc:
            error = str(exc)
            break
        except ChainError as exc:
            error = str(exc)
            break
        fetched += 1
        items.extend(page["items"])
        source = page.get("source")
        if source:
            sources.add(source)
        page_complete = page.get("complete_history")
        completeness_flags.append(page_complete)
        page_note = page.get("coverage_note")
        if page_note and page_note not in notes:
            notes.append(page_note)
        page_provenance.append({
            "page": fetched,
            "source": source,
            "complete_history": page_complete,
            "coverage_note": page_note or "",
            "nft_history_coverage": page.get("nft_history_coverage") if isinstance(page.get("nft_history_coverage"), dict) else None,
            "vault_history_coverage": page.get("vault_history_coverage") if isinstance(page.get("vault_history_coverage"), dict) else None,
            "protocol_history_coverage": page.get("protocol_history_coverage") if isinstance(page.get("protocol_history_coverage"), dict) else None,
        })
        if isinstance(page.get("nft_history_coverage"), dict):
            nft_coverage_pages.append(page["nft_history_coverage"])
        if isinstance(page.get("vault_history_coverage"), dict):
            vault_coverage_pages.append(page["vault_history_coverage"])
        if isinstance(page.get("protocol_history_coverage"), dict):
            protocol_coverage_pages.append(page["protocol_history_coverage"])
        vault_events.extend(item for item in page.get("vault_events", []) if isinstance(item, dict))
        protocol_events.extend(item for item in page.get("protocol_events", []) if isinstance(item, dict))
        cursor = page.get("next_cursor")
        if not cursor:
            break
    if not fetched or any(value is False for value in completeness_flags):
        complete = False if fetched and any(value is False for value in completeness_flags) else None
    elif all(value is True for value in completeness_flags):
        complete = True
    else:
        complete = None
    note = " | ".join(notes) if notes else adapter.history_note
    coverage = {
        "pages_fetched": fetched,
        "complete_history": complete,
        "more_available": bool(cursor),
        "next_cursor": cursor,
        "coverage_note": note,
        "coverage_notes": notes,
        "history_error": error,
        "sources": sorted(sources),
        "page_provenance": page_provenance,
    }
    if nft_coverage_pages:
        starts = [p.get("scanned_block_start") for p in nft_coverage_pages if isinstance(p.get("scanned_block_start"), int)]
        ends = [p.get("scanned_block_end") for p in nft_coverage_pages if isinstance(p.get("scanned_block_end"), int)]
        coverage["nft_history_coverage"] = {
            "page_count": len(nft_coverage_pages),
            "provider_available": all(p.get("provider_available", False) for p in nft_coverage_pages),
            "erc721_transfer_count": sum(p.get("erc721_transfer_count", 0) for p in nft_coverage_pages),
            "erc1155_transfer_count": sum(p.get("erc1155_transfer_count", 0) for p in nft_coverage_pages),
            "malformed_event_count": sum(p.get("malformed_event_count", 0) for p in nft_coverage_pages),
            "scanned_log_count": sum(p.get("scanned_log_count", 0) for p in nft_coverage_pages),
            "log_limit_per_page": max((p.get("log_limit", 0) for p in nft_coverage_pages), default=0),
            "truncated": any(p.get("truncated", False) for p in nft_coverage_pages),
            "scanned_block_start": min(starts) if starts else None,
            "scanned_block_end": max(ends) if ends else None,
            "coverage_note": next((p.get("coverage_note") for p in nft_coverage_pages if p.get("coverage_note")), ""),
        }
    if vault_coverage_pages:
        starts = [p.get("scanned_block_start") for p in vault_coverage_pages if isinstance(p.get("scanned_block_start"), int)]
        ends = [p.get("scanned_block_end") for p in vault_coverage_pages if isinstance(p.get("scanned_block_end"), int)]
        coverage["vault_history_coverage"] = {
            "page_count": len(vault_coverage_pages),
            "provider_available": all(p.get("provider_available", False) for p in vault_coverage_pages),
            "deposit_count": sum(p.get("deposit_count", 0) for p in vault_coverage_pages),
            "withdraw_count": sum(p.get("withdraw_count", 0) for p in vault_coverage_pages),
            "event_count": sum(p.get("event_count", 0) for p in vault_coverage_pages),
            "malformed_event_count": sum(p.get("malformed_event_count", 0) for p in vault_coverage_pages),
            "scanned_log_count": sum(p.get("scanned_log_count", 0) for p in vault_coverage_pages),
            "log_limit_per_page": max((p.get("log_limit", 0) for p in vault_coverage_pages), default=0),
            "truncated": any(p.get("truncated", False) for p in vault_coverage_pages),
            "scanned_block_start": min(starts) if starts else None,
            "scanned_block_end": max(ends) if ends else None,
            "coverage_note": next((p.get("coverage_note") for p in vault_coverage_pages if p.get("coverage_note")), ""),
        }
    if vault_events:
        coverage["vault_events"] = vault_events
    if protocol_coverage_pages:
        starts = [p.get("scanned_block_start") for p in protocol_coverage_pages if isinstance(p.get("scanned_block_start"), int)]
        ends = [p.get("scanned_block_end") for p in protocol_coverage_pages if isinstance(p.get("scanned_block_end"), int)]
        coverage["protocol_history_coverage"] = {
            "page_count": len(protocol_coverage_pages),
            "provider_available": all(p.get("provider_available", False) for p in protocol_coverage_pages),
            "dex_swap_count": sum(p.get("dex_swap_count", 0) for p in protocol_coverage_pages),
            "balancer_v2_swap_count": sum(p.get("balancer_v2_swap_count", 0) for p in protocol_coverage_pages),
            "balancer_v2_liquidity_row_count": sum(p.get("balancer_v2_liquidity_row_count", 0) for p in protocol_coverage_pages),
            "balancer_v2_pool_balance_changed_event_count": sum(p.get("balancer_v2_pool_balance_changed_event_count", 0) for p in protocol_coverage_pages),
            "balancer_v2_pool_balance_managed_event_count": sum(p.get("balancer_v2_pool_balance_managed_event_count", 0) for p in protocol_coverage_pages),
            "lending_event_count": sum(p.get("lending_event_count", 0) for p in protocol_coverage_pages),
            "malformed_event_count": sum(p.get("malformed_event_count", 0) for p in protocol_coverage_pages),
            "scanned_log_count": sum(p.get("scanned_log_count", 0) for p in protocol_coverage_pages),
            "log_limit_per_page": max((p.get("log_limit", 0) for p in protocol_coverage_pages), default=0),
            "truncated": any(p.get("truncated", False) for p in protocol_coverage_pages),
            "scanned_block_start": min(starts) if starts else None,
            "scanned_block_end": max(ends) if ends else None,
            "coverage_note": next((p.get("coverage_note") for p in protocol_coverage_pages if p.get("coverage_note")), ""),
        }
    if protocol_events:
        coverage["protocol_events"] = protocol_events
    return items, coverage


def summarise(items: list, address: str) -> dict:
    dated = sorted([t for t in items if t.get("timestamp")], key=lambda t: t["timestamp"])
    volumes = defaultdict(lambda: {"incoming": Decimal(0), "outgoing": Decimal(0), "in_count": 0, "out_count": 0, "contract": None})
    cps = {}
    for t in items:
        d = t.get("direction")
        if d not in ("in", "out"):
            continue
        v = volumes[t["asset"]]
        v["contract"] = t.get("contract")
        v["incoming" if d == "in" else "outgoing"] += _d(t.get("amount"))
        v["in_count" if d == "in" else "out_count"] += 1
        cp = t.get("from_address") if d == "in" else t.get("to_address")
        if not cp or cp in ("coinbase",):
            continue
        c = cps.setdefault(cp, {"address": cp, "in_count": 0, "out_count": 0, "assets": defaultdict(lambda: {"in": Decimal(0), "out": Decimal(0)}),
                                "first_seen": t.get("timestamp"), "last_seen": t.get("timestamp"), "tx_hashes": []})
        c["in_count" if d == "in" else "out_count"] += 1
        c["assets"][t["asset"]]["in" if d == "in" else "out"] += _d(t.get("amount"))
        ts = t.get("timestamp")
        if ts:
            c["first_seen"] = min(filter(None, [c["first_seen"], ts]))
            c["last_seen"] = max(filter(None, [c["last_seen"], ts]))
        if len(c["tx_hashes"]) < 5:
            c["tx_hashes"].append(t["tx_hash"])
    cp_list = sorted(cps.values(), key=lambda c: -(c["in_count"] + c["out_count"]))
    for c in cp_list:
        c["assets"] = {a: {"in": str(v["in"]), "out": str(v["out"])} for a, v in c["assets"].items()}
        c["interactions"] = c["in_count"] + c["out_count"]
    return {
        "transfers_in_sample": len(items),
        "transaction_count_in_sample": len({t["tx_hash"] for t in items}),
        "first_seen_in_sample": dated[0]["timestamp"] if dated else None,
        "last_seen_in_sample": dated[-1]["timestamp"] if dated else None,
        "volumes": [{"asset": a, "contract": v["contract"], "incoming": str(v["incoming"]), "outgoing": str(v["outgoing"]),
                     "in_count": v["in_count"], "out_count": v["out_count"]} for a, v in volumes.items()],
        "counterparties": cp_list,
    }


async def build_profile(network: str, address: str, pages: int = 2, tenant_id: str = "default") -> dict:
    adapter = get_adapter(network)
    a = adapter.validate(address)
    result = {"network": network, "network_name": adapter.name, "address": a, "generated_at": now_iso(),
              "family": adapter.family, "sources": adapter.sources}
    try:
        result["balance"] = await adapter.balance(a)
    except ChainError as exc:
        result["balance"] = {"error": str(exc), "code": exc.code}
    items, coverage = await collect_history(adapter, a, pages)
    vault_events = coverage.pop("vault_events", [])
    protocol_events = coverage.pop("protocol_events", [])
    summary = summarise(items, a)
    coverage["transfers"] = len(items)
    result.update(summary)
    result["coverage"] = coverage
    result["transfers"] = items[:300]
    with connect() as db:
        own_labels = labels_for(db, network, [a], tenant_id).get(a, [])
        vault_cp_addrs = {
            address for event in vault_events
            for address in (event.get("vault_contract"), event.get("sender"), event.get("owner"), event.get("receiver"))
            if isinstance(address, str) and address.lower() != a.lower()
        }
        protocol_cp_addrs = {
            address for event in protocol_events
            for address in (event.get("contract_address"), *(event.get("participants") or []))
            if isinstance(address, str) and address.lower() != a.lower()
        }
        cp_addrs = sorted({c["address"] for c in summary["counterparties"]} | vault_cp_addrs | protocol_cp_addrs)[:500]
        cp_labels = labels_for(db, network, cp_addrs, tenant_id)
        dataset = sanctions.dataset_available(db)
        screen = sanctions.screen_address(db, network, a)
        screen["dataset_available"] = dataset
        if not dataset:
            screen["classification"] = "Insufficient data"
            screen["note"] = "No sanctions dataset has been ingested yet. Run the OFAC update first."
        cp_screens = {cp: sanctions.screen_address(db, network, cp) for cp in cp_addrs[:500]}
        incident_matches = incidents.accepted_for_address(db, network, a)
        incident_matches += incidents.accepted_for_addresses(db, network, cp_addrs, limit=50)
        incident_matches = list({item["id"]: item for item in incident_matches}.values())
    direct = [{"address": cp, "classification": s["classification"], "entities": [m["entity_name"] for m in s["confirmed"] + s["potential"]]}
              for cp, s in cp_screens.items() if s["classification"] in ("Confirmed sanctions address match", "Potential match")]
    historical = [{"address": cp} for cp, s in cp_screens.items() if s["classification"] == "Historical exposure"]
    high_risk = [{"address": cp, "labels": [l["label"] for l in ls]} for cp, ls in cp_labels.items()
                 if any(l.get("category") in HIGH_RISK and l.get("category") != "sanctioned" for l in ls)]
    for event in vault_events + protocol_events:
        participants = [event.get("vault_contract"), event.get("sender"), event.get("owner"), event.get("receiver"),
                        event.get("contract_address"), *(event.get("participants") or [])]
        event["participant_screening"] = {
            address: {
                "classification": cp_screens.get(address, {}).get("classification", "Not screened"),
                "labels": cp_labels.get(address, []),
            }
            for address in participants if isinstance(address, str)
        }
    result["protocol_counterparties"] = [
        {"address": address, "classification": cp_screens.get(address, {}).get("classification", "Not screened"),
         "labels": cp_labels.get(address, [])}
        for address in sorted(protocol_cp_addrs)
    ]
    result["vault_counterparties"] = [
        {"address": address, "classification": cp_screens.get(address, {}).get("classification", "Not screened"),
         "labels": cp_labels.get(address, [])}
        for address in sorted(vault_cp_addrs)
    ]
    for c in result["counterparties"]:
        c["labels"] = cp_labels.get(c["address"], [])
        c["sanctions"] = cp_screens.get(c["address"], {}).get("classification")
    exposure = {"direct_sanctioned": direct, "direct_high_risk": high_risk, "historical_sanctioned": historical,
                "indirect": "Run a fund-flow trace (2+ hops) to measure indirect exposure.",
                "classification": ("Direct exposure" if direct else "Historical exposure" if historical else
                                   "No direct exposure found in sample" if items else "Insufficient data")}
    beh = behaviour.analyse(items, a, adapter.family)
    helper = assistant.analyse(items, a, network, cp_labels, coverage, beh)
    result.update({
        "labels": own_labels, "sanctions": screen, "exposure": exposure, "behaviour": beh, "assistant": helper,
        "vault_events": vault_events,
        "protocol_events": protocol_events,
        "incident_matches": incident_matches,
        "risk": risk.wallet_risk(sanctions=screen, exposure=exposure, behaviour=beh, labels=own_labels, counterparty_labels=cp_labels,
                                 coverage={"transfers": len(items), "complete_history": coverage.get("complete_history")},
                                 counterparties=summary["counterparties"], last_seen=summary["last_seen_in_sample"]),
        "data_freshness": {"retrieved_at": result["generated_at"], "cache_seconds": 60},
        "limitations": [coverage["coverage_note"],
                        "Counts, volumes, first/last seen describe the retrieved sample, not necessarily the full history."
                        if not coverage.get("complete_history") else "Full history retrieved from the source.",
                        "Fund movement does not establish ownership or control of a wallet."],
    })
    return result
