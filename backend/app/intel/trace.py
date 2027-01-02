"""Generic multi-hop fund-flow tracing on any supported network.

Address-level tracing over normalised transfer histories: forward (outgoing),
backward (incoming) or bidirectional, with hop, amount, asset, date and
counterparty filters, path finding, and direct/indirect exposure to
sanctioned or labelled addresses. Movement between addresses does not
establish ownership; for UTXO chains this is an address-level (not
outpoint-exact) view.
"""
import asyncio
from collections import deque
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import time

from app.chains import replaced
from app.chains.base import ChainError, RateLimited, RepeatedRows, now_iso, read_lists, same_movement
from app.chains.registry import get_adapter
from app import address_index
from app.db import connect
from app.intel import completeness, history_window, received_check, sanctions
from app.intel.burn_addresses import is_burn
from app.intel.forensic_report import _time
from app.intel.labels import labels_for, norm
from app.intel.path_confidence import shared_funds
from app.intel.poisoning import is_noise
from app.intel.risk import HIGH_RISK_CATEGORIES
from app.intel.trace_start import MAX_WALLETS, AssetFilter


def _d(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, TypeError):
        return None


def _out_of_order(direction: str, edge: dict, bound: dict | None) -> bool:
    """Is this transfer certainly on the wrong side of the bound: earlier than it when following money forward, later when going back?
    Block times can run backwards by minutes, so a block order that says otherwise is believed."""
    a, b = (edge, bound) if direction == "forward" else (bound, edge)
    if not a or not b:
        return False
    first, second = _time(a["timestamp"]), _time(b["timestamp"])
    if not first or not second or first >= second:
        return False
    return not (isinstance(a["block"], int) and isinstance(b["block"], int) and a["block"] >= b["block"])


# The checksum test is pure Python and the same addresses repeat across thousands of transfers.
_identity = lru_cache(maxsize=20000)(norm)


def _one_identity(network: str, item: dict) -> dict:
    """Explorers return EVM addresses in checksum case while AMLPro stores them in lower case. Without one form, a
    wallet appears as two nodes, paths break and exposure through it is missed."""
    return {**item, **{k: _identity(network, item[k]) for k in ("from_address", "to_address") if isinstance(item.get(k), str)}}


def _movement_identity(item: dict) -> tuple:
    """One movement as both of its address histories show it. Equal ones of a transaction are counted, because the two histories can come
    from sources of which only one names the position."""
    return same_movement(item)[:-1]


MAX_HISTORY_PAGES_PER_ADDRESS = 5
MAX_HISTORY_PAGES_PER_TRACE = 60
HISTORY_PAGE_SIZE = 50
TRACE_TIME_BUDGET_SECONDS = 45
ADDRESS_TIME_BUDGET_SECONDS = 20  # one slow wallet must not use up the time of all the others
PARALLEL_HISTORIES = 3


async def _collect_history_pages(adapter, address, *, page_budget, deadline, address_seconds=None, start=None):
    """Fetch a bounded cursor chain and report honest coverage/provenance. start: a cursor for an older beginning (history_window)."""
    out_of_time = "trace_time_budget_exhausted"
    if address_seconds and time.monotonic() + address_seconds < deadline:
        deadline, out_of_time = time.monotonic() + address_seconds, "address_time_budget_exhausted"
    cursor = start
    requested_cursors = set()
    pages, items, errors, truncation_reasons = [], [], [], []
    requests = 0
    complete_history = None
    repeats, duplicates_removed = RepeatedRows(), 0
    non_object_records = 0
    reads, fees = [], []

    while len(pages) < MAX_HISTORY_PAGES_PER_ADDRESS:
        if page_budget["remaining"] <= 0:
            truncation_reasons.append("trace_page_budget_exhausted")
            break
        if time.monotonic() >= deadline:
            truncation_reasons.append(out_of_time)
            break
        if cursor is not None:
            if cursor in requested_cursors:
                truncation_reasons.append("repeated_cursor")
                break
            requested_cursors.add(cursor)

        page_budget["remaining"] -= 1
        requests += 1
        request_task = None
        try:
            remaining = max(0.001, deadline - time.monotonic())
            request_task = asyncio.create_task(adapter.history(address, HISTORY_PAGE_SIZE, cursor))
            page = await asyncio.wait_for(request_task, timeout=remaining)
        except asyncio.TimeoutError:
            # wait_for raises the same TimeoutError as an adapter. Its own
            # timeout cancels the task; a provider timeout completes it with an
            # exception. Use that distinction instead of a clock-edge comparison
            # that can vary with event-loop scheduling across operating systems.
            provider_timed_out = bool(request_task and request_task.done() and not request_task.cancelled())
            budget_expired = not provider_timed_out
            code = "provider_timeout" if provider_timed_out else out_of_time
            message = ("Provider history request timed out" if provider_timed_out
                       else "Trace time budget expired while fetching provider history" if out_of_time.startswith("trace")
                       else "The provider took too long for this wallet, so the trace went on without the rest of its history")
            errors.append({"error": message, "code": code, "status_code": 504,
                           "page": len(pages) + 1})
            truncation_reasons.append(out_of_time if budget_expired else "provider_error")
            break
        except ChainError as exc:
            errors.append({"error": str(exc), "code": exc.code, "status_code": exc.status_code,
                           "page": len(pages) + 1})
            # Say why pagination stopped; a rate limit is retryable, other errors may not be.
            truncation_reasons.append("provider_rate_limited" if isinstance(exc, RateLimited) else "provider_error")
            break
        if not isinstance(page, dict) or not isinstance(page.get("items"), list):
            errors.append({"error": "Provider returned an invalid history page", "code": "invalid_history_page",
                           "status_code": 502, "page": len(pages) + 1})
            break

        page_items = page["items"]
        next_cursor = page.get("next_cursor")
        pages.append({
            "page": len(pages) + 1,
            "source": page.get("source") or adapter.source_name(),
            "source_url": page.get("source_url"),
            "retrieved_at": page.get("retrieved_at"),
            "returned_transfers": len(page_items),
            "complete_history": page.get("complete_history"),
            "next_page_available": bool(next_cursor),
            "coverage_note": page.get("coverage_note") or adapter.history_note or None,
            "scanned_range": page.get("scanned_range"),
            "transactions": page.get("transactions_in_page"),
            "provider_cap": page.get("provider_cap"),
            "provider_requests": page.get("provider_requests"),
            "provider_endpoints": page.get("provider_endpoints"),
            "replaced_blocks": page.get("replaced_blocks"),
            "methods": page.get("methods"),
        })
        reads.append(page.get("read_from"))
        fees += page.get("fees_paid") or []
        # Offset-paged providers shift when new transactions arrive, so a transfer can reappear on a later page. Repeats are dropped and
        # counted, so the overlap is visible; two equal transfers of one transaction are kept (RepeatedRows).
        rows = [item for item in page_items if isinstance(item, dict)]
        non_object_records += len(page_items) - len(rows)
        fresh = repeats.page(rows)
        duplicates_removed += len(rows) - len(fresh)
        items += fresh
        complete_history = page.get("complete_history")
        if page.get("history_coverage") == "bounded":
            truncation_reasons.append("provider_record_limit")

        if next_cursor in (None, ""):
            cursor = None
            break
        if not isinstance(next_cursor, str):
            truncation_reasons.append("invalid_cursor")
            break
        if next_cursor in requested_cursors or next_cursor == cursor:
            truncation_reasons.append("repeated_cursor")
            break
        cursor = next_cursor
    else:
        if cursor is not None:
            truncation_reasons.append("per_address_page_cap_exhausted")

    next_page_available = bool(cursor) or bool(
        truncation_reasons and truncation_reasons[-1] in {
            "repeated_cursor", "invalid_cursor", "per_address_page_cap_exhausted",
            "trace_page_budget_exhausted",
        }
    )
    last = pages[-1] if pages else {}
    items, moved, note = await replaced.settle_pages(adapter, items, pages, last.get("coverage_note") or adapter.history_note or None,
                                                     min(replaced.SECONDS, deadline - time.monotonic()))
    return {
        "items": items,
        "replaced_blocks": moved,
        "pages": pages,
        "requests": requests,
        "errors": errors,
        "truncation_reasons": truncation_reasons,
        "duplicates_removed": duplicates_removed,
        "non_object_records": non_object_records,
        "raw_records_returned": sum(page["returned_transfers"] for page in pages),
        "complete_history": complete_history,
        "read_from": reads,
        "fees_paid": fees,
        "next_page_available": next_page_available,
        "source": last.get("source") or adapter.source_name(),
        "source_url": last.get("source_url"),
        "retrieved_at": last.get("retrieved_at"),
        "coverage_note": note,
    }


async def trace(network: str, seed: str, *, direction: str = "forward", max_hops: int = 2, max_addresses: int = 25,
                asset: str | None = None, min_amount: str | None = None, date_from: str | None = None,
                date_to: str | None = None, exclude: list[str] | None = None, target: str | None = None,
                tenant_id: str = "default", hypotheses: bool = False, through_services: bool = False, kept: dict | None = None) -> dict:
    """hypotheses: also work out how much of the traced money can have reached each destination (S3.13.01).
    kept: histories of an earlier part of the same trace; they are used instead of being read again, and the new ones are added (T07-03).
    through_services: follow money through labelled exchanges, mixers, bridges and other shared wallets too. They pool the money of many people,
    so what leaves them is not the traced money; a one-way trace ends there unless this is asked for (S3.15.02)."""
    if direction not in ("forward", "backward", "both"):
        raise ValueError("direction must be forward, backward or both")
    max_hops = max(1, min(max_hops, 5))
    max_addresses = max(1, min(max_addresses, 60))
    adapter = get_adapter(network)
    seed = norm(network, adapter.validate(seed))
    wanted_asset = AssetFilter(network, getattr(adapter, "symbol", ""), asset)
    kept = {} if kept is None else kept
    target = norm(network, adapter.validate(target)) if target else None
    minimum = _d(min_amount) if min_amount else None
    if date_to and len(date_to) == 10:  # a bare date means the whole day
        date_to += "T23:59:59Z"
    excluded = {norm(network, e.strip()) for e in (exclude or []) if e.strip()}

    nodes = {seed: {"address": seed, "hop": 0, "role": "seed", "expanded": False}}
    edges, seen_edges, errors = [], set(), []
    history_pages, received_reads, histories = [], [], {}
    reconciliation = {
        "provider_records_returned": 0,
        "non_object_records_skipped": 0,
        "overlapping_page_duplicates_removed": 0,
        "replaced_block_records": 0,
        "failed_transaction_records": 0,
        "suspected_spam_records": 0,
        "malformed_direction_records": 0,
        "direction_filtered_records": 0,
        "asset_filtered_records": 0,
        "amount_filtered_records": 0,
        "date_filtered_records": 0,
        "endpoint_filtered_records": 0,
        "time_order_records": 0,
        "target_side_records": 0,
        "cross_history_duplicates_suppressed": 0,
        "movement_records_included": 0,
        "included_records_missing_transaction_hash": 0,
    }
    parent = {seed: None}
    queue = deque([(seed, 0)])
    # Money cannot leave a wallet before it arrives (S3.1). In a one-way trace each wallet gets a bound: the first known arrival (backward: the
    # last known departure). None means no bound, because one of the transfers that reached it has no time. Transfers beyond it are held
    # back, and come in again when another way to the same wallet moves the bound.
    bounds, held = {seed: None}, {}

    def include(edge: dict, sender: str, other: str) -> None:
        waiting = deque([(edge, sender, other)])
        while waiting:
            edge, sender, other = waiting.popleft()
            edges.append(edge)
            reconciliation["movement_records_included"] += 1
            if not edge["tx_hash"]:
                reconciliation["included_records_missing_transaction_hash"] += 1
            if other not in nodes:
                reached = nodes[sender]["hop"] + 1
                nodes[other] = {"address": other, "hop": reached, "role": "counterparty", "expanded": False}
                parent[other] = sender
                if is_burn(network, other):
                    nodes[other]["role"] = "mint_or_burn"  # an end, never a way to the next wallet
                elif reached < max_hops:
                    queue.append((other, reached))
            if direction == "both" or (other in bounds and bounds[other] is None):
                continue
            timed = edge if _time(edge["timestamp"]) else None
            if other not in bounds or timed is None or _out_of_order(direction, timed, bounds[other]):
                bounds[other] = timed
                still = []
                for kept in held.pop(other, []):
                    (still if _out_of_order(direction, kept[0], timed) else waiting).append(kept)
                if still:
                    held[other] = still
    expanded = opened_now = 0
    truncated = False
    page_budget = {"remaining": MAX_HISTORY_PAGES_PER_TRACE}
    deadline = time.monotonic() + TRACE_TIME_BUDGET_SECONDS
    reading: dict[str, asyncio.Task] = {}
    window = await history_window.start(adapter, date_to)

    pooled: dict[str, bool] = {}

    def is_end(a: str, hop: int) -> bool:
        if direction == "both" or through_services or hop == 0:
            return False
        if a not in pooled:
            with connect() as db:
                pooled[a] = bool(shared_funds({"labels": labels_for(db, network, [a], tenant_id).get(a, []), "code": address_index.short(network, a)}))
        return pooled[a]

    def read_ahead(first: str) -> None:
        """Read the next wallets of the queue at the same time. They are used in queue order, so the result is the same as one by one."""
        ahead = [a for a, h in queue if h < max_hops and not is_end(a, h)][: max(0, min(PARALLEL_HISTORIES - 1, max_addresses - opened_now))]
        for a in [first, *(x for x in ahead if x != first)]:
            if a not in kept and a not in reading and (a == first or page_budget["remaining"] >= MAX_HISTORY_PAGES_PER_ADDRESS * (
                    1 + sum(not t.done() for t in reading.values()))):
                reading[a] = asyncio.create_task(_collect_history_pages(
                    adapter, a, page_budget=page_budget, deadline=deadline, address_seconds=ADDRESS_TIME_BUDGET_SECONDS if max_hops > 1 else None, start=window["cursor"]))

    def describe(address: str, collected: dict, page_meta: dict) -> None:
        for error in collected["errors"]:
            errors.append({"address": address, **error})
        if collected["errors"]:
            nodes[address]["error"] = collected["errors"][-1]["error"]
        coverage_status = (
            "ERROR" if collected["errors"] and not collected["pages"]
            else "PARTIAL" if collected["errors"] or collected["truncation_reasons"]
                 or collected["next_page_available"] or collected["complete_history"] is False
            else "COMPLETE" if collected["complete_history"] is True
            else "UNKNOWN"
        )
        nodes[address]["history_complete"] = collected["complete_history"]
        nodes[address]["history_coverage"] = coverage_status
        nodes[address]["source"] = page_meta["source"]
        nodes[address]["source_url"] = page_meta["source_url"]
        nodes[address]["retrieved_at"] = page_meta["retrieved_at"]
        nodes[address]["returned_transfers"] = page_meta["returned_transfers"]
        nodes[address]["history_page_count"] = page_meta["page_count"]
        # Known only where the source lists whole transactions; lets a second source's count show what was not read (S3.21).
        # Bitcoin-type networks: all transactions of the address. EVM networks: those it sent, which a node counts too (the nonce).
        counted = [p["transactions"] for p in collected["pages"]]
        nodes[address]["transactions_read"] = sum(counted) if counted and None not in counted else None
        nodes[address]["next_page_available"] = page_meta["next_page_available"]
        nodes[address]["history_truncation_reasons"] = page_meta["truncation_reasons"]
        nodes[address]["coverage_note"] = page_meta["coverage_note"]
        if len(received_reads) < received_check.MAX_WALLETS and (read := received_check.digest(address, collected, history_window.end_of(date_to) if window["cursor"] else None)):
            received_reads.append(read)

    def take(address: str, hop: int, collected: dict, target_side: bool = False) -> None:
        """Use one wallet's history. target_side: the history of the target, in which only the transfers from wallets already reached count."""
        if hypotheses and not target_side:
            histories[address] = collected
        page_meta = {
            "address": address,
            "source": collected["source"],
            "source_url": collected["source_url"],
            "retrieved_at": collected["retrieved_at"],
            "returned_transfers": len(collected["items"]),
            "raw_records_returned": collected["raw_records_returned"],
            "non_object_records": collected["non_object_records"],
            "complete_history": collected["complete_history"],
            "next_page_available": collected["next_page_available"],
            "coverage_note": collected["coverage_note"],
            "page_count": len(collected["pages"]),
            "requests": collected["requests"],
            "truncation_reasons": collected["truncation_reasons"],
            "duplicates_removed": collected["duplicates_removed"],
            "replaced_blocks": collected["replaced_blocks"],
            "lists": read_lists(collected["pages"], collected["items"]),
            "pages": collected["pages"],
        }
        if not target_side:
            history_pages.append(page_meta)
        reconciliation["provider_records_returned"] += collected["raw_records_returned"]
        reconciliation["non_object_records_skipped"] += collected["non_object_records"]
        reconciliation["overlapping_page_duplicates_removed"] += collected["duplicates_removed"]
        reconciliation["replaced_block_records"] += collected["replaced_blocks"]["across_pages"]
        if target_side:
            target_history.update(page_meta, errors=collected["errors"])
        else:
            describe(address, collected, page_meta)
        # Preserve repeated same-page movements when the provider supplies separate rows,
        # while suppressing the same movement fetched again through another address.
        movement_occurrences = {}
        wanted = {"forward": "out", "backward": "in"}.get(direction)
        if target_side:
            wanted = "in" if wanted == "out" else "out"
        for t in collected["items"]:
            t = _one_identity(network, t)
            d = t.get("direction")
            if d == "failed":
                reconciliation["failed_transaction_records"] += 1
                continue
            if d not in ("in", "out"):
                reconciliation["malformed_direction_records"] += 1
                continue
            if wanted and d != wanted:
                reconciliation["direction_filtered_records"] += 1
                continue
            # Fake tokens and zero-value rows are written into a wallet's history by strangers. Following them fills a trace with
            # wallets that never dealt with the seed, so they are counted and left out, unless this very asset was asked for.
            if is_noise(t) and not wanted_asset.by_contract:
                reconciliation["suspected_spam_records"] += 1
                continue
            if not wanted_asset.keeps(t, network):
                reconciliation["asset_filtered_records"] += 1
                continue
            amount = _d(t.get("amount"))
            if minimum is not None and (amount is None or amount < minimum):
                reconciliation["amount_filtered_records"] += 1
                continue
            ts = t.get("timestamp") or ""
            if date_from and ts and ts < date_from or date_to and ts and ts > date_to:
                reconciliation["date_filtered_records"] += 1
                continue
            other = t.get("to_address") if d == "out" else t.get("from_address")
            if not other or other == "coinbase" or other in excluded:
                reconciliation["endpoint_filtered_records"] += 1
                continue
            sender, receiver, step = (other, address, nodes.get(other, {}).get("hop", max_hops) + 1) if target_side else (address, other, hop + 1)
            if target_side and (step > max_hops or is_burn(network, other) or is_end(other, step - 1)):
                reconciliation["target_side_records"] += 1
                continue
            movement_identity = _movement_identity(t)
            occurrence = movement_occurrences.get(movement_identity, 0)
            movement_occurrences[movement_identity] = occurrence + 1
            key = (*movement_identity, occurrence)
            if key in seen_edges:
                reconciliation["cross_history_duplicates_suppressed"] += 1
                continue
            seen_edges.add(key)
            edge = {"from": t.get("from_address"), "to": t.get("to_address"), "tx_hash": t.get("tx_hash"), "asset": t.get("asset"),
                          "contract": t.get("contract"), "amount": t.get("amount"), "timestamp": t.get("timestamp"), "hop": step,
                          "direction": "forward" if (d == "out") != target_side else "backward",
                          "block": t.get("block"), "status": t.get("status"), "kind": t.get("kind"),
                          **{k: t[k] for k in ("flags", replaced.FIELD) if t.get(k)},
                          **{k: t[k] for k in ("token_id", "token_standard", "position", "block_hash", "raw_amount", "decimals") if t.get(k) is not None},
                          "source": page_meta["source"], "source_url": page_meta["source_url"],
                          "retrieved_at": page_meta["retrieved_at"]}
            if direction != "both" and _out_of_order(direction, edge, bounds.get(sender)):
                held.setdefault(sender, []).append((edge, sender, receiver))
            else:
                include(edge, sender, receiver)

    target_history: dict = {}
    target_read = asyncio.create_task(_collect_history_pages(
        adapter, target, page_budget={"remaining": MAX_HISTORY_PAGES_PER_ADDRESS}, deadline=deadline, address_seconds=ADDRESS_TIME_BUDGET_SECONDS,
        start=window["cursor"])) if target and target != seed and direction != "both" else None

    while queue:
        address, hop = queue.popleft()
        if hop >= max_hops:
            continue
        if is_end(address, hop):
            nodes[address]["stopped_at_service"] = True
            continue
        if address not in kept and (opened_now >= max_addresses or expanded >= MAX_WALLETS):
            truncated = True
            continue  # wallets that an earlier part of this trace opened can come later in the queue
        expanded += 1
        opened_now += address not in kept
        nodes[address]["expanded"] = True
        read_ahead(address)
        try:
            collected = kept[address] if address in kept else await reading.pop(address)
            if address == seed:
                wanted_asset.settle(collected["items"], network)
        except BaseException:
            for task in [*reading.values(), *([target_read] if target_read else [])]:
                task.cancel()
            raise
        kept[address] = collected
        take(address, hop, collected)
    # A target that was not found from the start side, or whose payments can sit on unread pages of a busy sender, is also read from its own side.
    if target_read:
        take(target, max_hops, await target_read, target_side=True)
    reconciliation["time_order_records"] = sum(len(rows) for rows in held.values())
    reconciled = sum(value for key, value in reconciliation.items()
                     if key not in {"provider_records_returned", "included_records_missing_transaction_hash"})
    reconciliation["reconciled_records"] = reconciled
    reconciliation["unaccounted_records"] = reconciliation["provider_records_returned"] - reconciled
    reconciliation["complete"] = reconciliation["unaccounted_records"] == 0
    reconciliation["note"] = (
        "Counts reconcile records returned by fetched pages only. They do not establish complete chain history; "
        "provider gaps, pagination limits, and errors remain in data_coverage. Included rows represent observed "
        "movements, not unique funds or proven continuity across hops."
    )

    # Enrich with labels and sanctions; classify exposure.
    with connect() as db:
        labels = labels_for(db, network, list(nodes), tenant_id)
        dataset = sanctions.dataset_available(db)
        screens = {a: sanctions.screen_address(db, network, a) for a in nodes}
    exposures = []
    for a, n in nodes.items():
        n["labels"] = labels.get(a, [])
        if code := address_index.short(network, a):
            n["code"] = code
        s = screens[a]["classification"]
        n["sanctions"] = s
        risky = s in ("Confirmed sanctions address match", "Potential match") or any(
            HIGH_RISK_CATEGORIES.get(l.get("category"), 0) >= 60 for l in n["labels"])
        n["flagged"] = risky
        if risky and a != seed:
            kind = "Direct exposure" if n["hop"] == 1 else "Indirect exposure"
            exposures.append({"address": a, "hop": n["hop"], "exposure": kind, "sanctions": s,
                              "labels": [l["label"] for l in n["labels"]], "path": _path(parent, a)})
        elif s == "Historical exposure" and a != seed:
            exposures.append({"address": a, "hop": n["hop"], "exposure": "Historical exposure", "sanctions": s,
                              "labels": [], "path": _path(parent, a)})
    complete_pages = sum(1 for p in history_pages if p["complete_history"] is True
                         and not p["next_page_available"] and not p["truncation_reasons"]
                         and not any(e["address"] == p["address"] for e in errors))
    partial_pages = sum(1 for p in history_pages if p["complete_history"] is False
                        or p["next_page_available"] or p["truncation_reasons"]
                        or any(e["address"] == p["address"] for e in errors))
    unknown_pages = sum(1 for p in history_pages if p["complete_history"] is None
                        and not p["next_page_available"] and not p["truncation_reasons"]
                        and not any(e["address"] == p["address"] for e in errors))
    source_records = {}
    for p in history_pages:
        for page in p["pages"]:
            key = (page["source"], page["source_url"])
            source_records[key] = {"source": page["source"], "source_url": page["source_url"]}
    successful_requests = sum(p["page_count"] for p in history_pages)
    coverage = {
        "status": "ERROR" if errors and successful_requests == 0 else
                  "PARTIAL" if errors or truncated or partial_pages or unknown_pages else "COMPLETE",
        "history_requests": sum(p["requests"] for p in history_pages) + target_history.get("requests", 0),
        "successful_history_requests": successful_requests,
        "complete_histories": complete_pages,
        "partial_histories": partial_pages,
        "unknown_histories": unknown_pages,
        "failed_histories": len(errors),
        "addresses_with_more_history": sum(1 for p in history_pages if p["next_page_available"]),
        "unique_sources": list(source_records.values()),
        "per_address": history_pages,
        "page_budget_remaining": page_budget["remaining"],
        "note": "Coverage describes the provider-indexed history fetched within the trace budgets; it does not imply full-chain coverage."
    }
    result = {
        "network": network, "seed": seed, "direction": direction, "max_hops": max_hops, "generated_at": now_iso(),
        "filters": {"asset": asset, "asset_contracts": wanted_asset.describe(), "min_amount": min_amount, "date_from": date_from, "date_to": date_to, "excluded": sorted(excluded), "through_services": through_services},
        "nodes": list(nodes.values()), "edges": edges, "exposures": exposures,
        "target": target, "target_history": target_history or None,
        "summary": {"addresses": len(nodes), "transfers": len(edges), "expanded": expanded, "truncated": truncated,
                    "flagged_addresses": sum(1 for n in nodes.values() if n["flagged"]), "sanctions_dataset": dataset,
                    "coverage_status": coverage["status"], "history_requests": coverage["history_requests"],
                    "failed_histories": coverage["failed_histories"]},
        "errors": errors, "source": adapter.source_name(), "data_coverage": coverage,
        "received_reads": received_reads,  # what the history of each opened wallet had, for the check against a node (S3.21)
        "record_reconciliation": reconciliation,
        "limitations": [
            "Address-level tracing follows provider cursors for up to 5 pages per address and 60 pages per trace.",
            "Provider retention, pruning, indexing gaps and unsupported history sources can still make coverage partial or unknown.",
            *([window["note"]] if window["note"] else []),
            "Edges show value movement only; they do not establish ownership or control.",
            *([f"{reconciliation['suspected_spam_records']} suspected spam record(s) (fake token, zero value or dust) were left "
               "out. They are listed on the wallet page; name an asset to include its records."] if reconciliation["suspected_spam_records"] else []),
            *([f"The trace ends at {len(ended)} shared service(s), such as an exchange, a mixer, a bridge or a trading pool. They hold the money of many people, "
               "so what leaves them is not followed. Choose \"Follow through services\" to do it anyway."] if (ended := [n for n in nodes.values() if n.get("stopped_at_service")]) else []),
            *([f"{reconciliation['time_order_records']} transfer(s) were left out because they "
               + ("left a wallet before the first known arrival of the traced money" if direction == "forward" else
                  "reached a wallet after the last known payment that is traced back")
               + ". An arrival on a page that was not read would change this."] if reconciliation["time_order_records"] else []),
            "Potential and unverified relationships require analyst review. Truncated traces may miss paths.",
        ],
    }
    from app.intel import path_search
    path_search.apply(result, {target: _path(parent, target)} if target and target in nodes else {}, max_hops)
    result["completeness"] = completeness.check(result, adapter.family)
    from app.intel.destinations import summarise
    result["destinations"] = summarise(result)
    from app.intel.dead_ends import classify, path_evidence
    result["dead_ends"] = classify(result)
    path_evidence(result)
    from app.intel.path_confidence import annotate
    annotate(result)
    if hypotheses:
        from app.intel.flow_hypotheses import build
        result["fund_flow"] = await asyncio.to_thread(build, result, histories, adapter.family)
    return result


def _path(parent: dict, address: str | None) -> list[str] | None:
    if address is None or address not in parent:
        return None
    path = []
    while address is not None:
        path.append(address)
        address = parent[address]
    return list(reversed(path))
