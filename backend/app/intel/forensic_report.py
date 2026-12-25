"""Forensic evidence report for one wallet (roadmap S3.8, S3.14, S7.18.03, S8.6, S9.6).

Built only from the records one bounded trace returned:

  inverse exposure   every retrieved path from a flagged address to the wallet (source of funds) and from the wallet to
                     a flagged address (use of funds), with the transactions of each leg. The amount is an upper bound:
                     the smallest leg, in one asset, counting only transfers whose times allow that order.
  circular flows     money that leaves the wallet and comes back through one or more other addresses, same asset, in a possible
                     time order (S6.14.12). Loops through labelled services are marked, because they are often ordinary.
  narrative          dated sentences, each naming the transaction it rests on. No sentence without a transaction.
  behaviour          how similar other expanded wallets behave, with every component shown. Not proof of common control.
  block anchors      height, hash and time of the blocks holding the cited transactions, read from the provider.

Nothing here changes a risk score.
"""
from __future__ import annotations

import asyncio
import math
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from app.chains.base import ChainError, now_iso
from app.chains.registry import get_adapter
from app.intel.asset_registry import issuer_asset_records
from app.intel.burn_addresses import is_nobody
from app.intel.labels import norm
from app.intel.risk import SERVICE_CATEGORIES
from app.report_signing import recompute_content_hash

METHODOLOGY = "forensic-report-1 (2026-12-22)"
MAX_PATHS = 40
MAX_SEARCH_STEPS = 5000
MAX_TX_PER_LEG = 10
MAX_NARRATIVE = 25
MAX_LOOPS = 20
LARGEST_PER_ASSET = 3
MAX_UNLISTED_TOKENS = 2
MAX_ANCHORS = 5
ANCHOR_TIMEOUT_SECONDS = 10
BLOCK_LOOKUP_BUDGET_SECONDS = 12
MIN_BEHAVIOUR_TRANSFERS = 5
WEIGHTS = {"shared_counterparties": 40, "active_hours": 25, "common_first_funder": 20, "asset_mix": 15}


def _amount(value) -> Decimal | None:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return amount if amount.is_finite() and amount > 0 else None


def _time(value) -> datetime | None:
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _asset(edge: dict) -> tuple[str, str]:
    # Two tokens can share a symbol, so a contract is part of the identity.
    return str(edge.get("asset") or "?"), str(edge.get("contract") or "")


def _text(amount: Decimal) -> str:
    # Text, not floats: a JSON reader that rewrites 40.0 as 40 would otherwise break the content hash.
    return format(amount.normalize(), "f")


def usable_edges(trace: dict) -> list[dict]:
    """Settled transfers with a transaction. Suspected spam, failed and pending records are not evidence of movement."""
    return [e for e in trace.get("edges") or []
            if e.get("tx_hash") and e.get("from") and e.get("to") and e["from"] != e["to"] and not e.get("flags")
            and str(e.get("status") or "").lower() not in ("failed", "reverted", "pending", "unconfirmed")]


def simple_paths(edges: list[dict], start: str, goals: set[str], max_hops: int) -> tuple[list[list[str]], bool]:
    """Directed paths start -> goal without repeated addresses, shortest first. The flag says a limit was reached."""
    following = defaultdict(set)
    for e in edges:
        following[e["from"]].add(e["to"])
    found, frontier, steps = [], [[start]], 0
    for _ in range(max_hops):
        extended = []
        for path in frontier:
            for nxt in sorted(following[path[-1]]):
                steps += 1
                if steps > MAX_SEARCH_STEPS:
                    return found, True
                if nxt in path:
                    continue
                if nxt in goals:
                    if len(found) >= MAX_PATHS:
                        return found, True
                    found.append(path + [nxt])
                extended.append(path + [nxt])
        frontier = extended
    return found, False


def _in_order(legs: list[list[dict]]) -> list[list[dict]]:
    """Keep the transfers that can belong to one movement in time. Undated transfers stay and are reported."""
    kept, earliest = [], None
    for leg in legs:
        rows = [e for e in leg if earliest is None or _time(e.get("timestamp")) is None or _time(e["timestamp"]) >= earliest]
        kept.append(rows)
        if rows and all(_time(e.get("timestamp")) for e in rows):
            earliest = min(_time(e["timestamp"]) for e in rows)
    latest = None
    for i in range(len(kept) - 1, -1, -1):
        kept[i] = [e for e in kept[i] if latest is None or _time(e.get("timestamp")) is None or _time(e["timestamp"]) <= latest]
        if kept[i] and all(_time(e.get("timestamp")) for e in kept[i]):
            latest = max(_time(e["timestamp"]) for e in kept[i])
    return kept


def path_evidence(edges: list[dict], path: list[str]) -> dict:
    """One path, its transactions, and per asset the most value that could have moved along it."""
    by_pair = defaultdict(list)
    for e in edges:
        by_pair[(e["from"], e["to"])].append(e)
    legs = [by_pair[pair] for pair in zip(path, path[1:])]
    assets = set.intersection(*({_asset(e) for e in leg} for leg in legs)) if legs else set()
    amounts, used, undated, contradicted = [], [[] for _ in legs], False, False
    for asset in sorted(assets):
        ordered = _in_order([[e for e in leg if _asset(e) == asset and _amount(e.get("amount"))] for leg in legs])
        if not all(ordered):
            contradicted = True
            continue
        undated = undated or any(not _time(e.get("timestamp")) for leg in ordered for e in leg)
        amounts.append({"asset": asset[0], "contract": asset[1] or None,
                        "at_most": _text(min(sum(_amount(e["amount"]) for e in leg) for leg in ordered))})
        for i, leg in enumerate(ordered):
            used[i].extend(leg)
    status = ("AMOUNT_BOUND" if amounts else "TIME_ORDER_CONTRADICTED" if contradicted else "ASSET_CHANGED")
    shown = used if amounts else legs
    return {
        "path": path, "hops": len(path) - 1, "status": status, "amounts": amounts, "time_order_unverified": undated,
        "legs": [{"from": a, "to": b, "transfer_count": len(leg), "transfers": [
            {k: e.get(k) for k in ("tx_hash", "amount", "asset", "contract", "timestamp", "block", "source", "retrieved_at")}
            for e in sorted(leg, key=lambda e: str(e.get("timestamp") or ""))[:MAX_TX_PER_LEG]]}
            for (a, b), leg in zip(zip(path, path[1:]), shown)],
    }


def exposure_paths(trace: dict, edges: list[dict]) -> dict:
    """Source-of-funds and use-of-funds paths between the seed and every flagged address."""
    seed, hops = trace["seed"], int(trace.get("max_hops") or 1)
    flagged = {x["address"]: x for x in trace.get("exposures") or []}
    reverse = [{**e, "from": e["to"], "to": e["from"]} for e in edges]
    incoming, cut_in = simple_paths(reverse, seed, set(flagged), hops)
    outgoing, cut_out = simple_paths(edges, seed, set(flagged), hops)
    out = {}
    for side, paths, own in (("source_of_funds", [p[::-1] for p in incoming], "to"), ("use_of_funds", outgoing, "from")):
        totals = defaultdict(Decimal)
        for e in edges:
            if e[own] == seed and _amount(e.get("amount")):
                totals[_asset(e)] += _amount(e["amount"])
        grouped = defaultdict(list)
        for path in paths:
            grouped[path[0] if side == "source_of_funds" else path[-1]].append(path_evidence(edges, path))
        rows = []
        for address, evidence in grouped.items():
            bound = defaultdict(Decimal)
            for item in evidence:
                for a in item["amounts"]:
                    bound[(a["asset"], a["contract"] or "")] += Decimal(a["at_most"])
            # Several paths can carry the same coins, so the sum is capped at what the wallet moved in the sample.
            amounts = [{"asset": k[0], "contract": k[1] or None, "at_most": _text(min(v, totals[k])),
                        "sampled_total": _text(totals[k]),
                        "at_most_pct": _text(round(100 * min(v, totals[k]) / totals[k], 2))}
                       for k, v in sorted(bound.items()) if totals[k]]
            info = flagged[address]
            rows.append({"address": address, "sanctions": info.get("sanctions"), "labels": info.get("labels") or [],
                         "exposure": info.get("exposure"), "nearest_hop": min(p["hops"] for p in evidence),
                         "amounts": amounts, "paths": evidence})
        rows.sort(key=lambda r: (r["nearest_hop"], r["address"]))
        out[side] = rows
    return {**out, "paths_truncated": cut_in or cut_out,
            "note": "Amounts are upper bounds within the retrieved sample, per asset. Shared or mixed funds are not "
                    "separated, so a bound is not the amount proven to come from or reach a flagged address."}


def circular_flows(trace: dict, edges: list[dict]) -> dict:
    """Loops seed -> ... -> seed. Only loops where one asset can have travelled the whole way in time order are listed."""
    seed, hops = trace["seed"], int(trace.get("max_hops") or 1)
    senders = {e["from"] for e in edges if e["to"] == seed}
    paths, cut = simple_paths(edges, seed, senders, hops)
    services = {n["address"] for n in trace.get("nodes") or []
                if any(label.get("category") in SERVICE_CATEGORIES for label in n.get("labels") or [])}
    sent = defaultdict(Decimal)
    for e in edges:
        if e["from"] == seed and _amount(e.get("amount")):
            sent[_asset(e)] += _amount(e["amount"])
    loops, rejected = [], 0
    for path in paths:
        item = path_evidence(edges, path + [seed])
        if item["status"] != "AMOUNT_BOUND":
            rejected += 1
            continue
        for a in item["amounts"]:
            total = sent[(a["asset"], a["contract"] or "")]
            a["at_most_pct"] = _text(round(100 * Decimal(a["at_most"]) / total, 2)) if total else None
        loops.append({**item, "through_service": sorted(set(path[1:]) & services)})
    # Unlabelled loops first: a trip through an exchange is usually ordinary use.
    loops.sort(key=lambda x: (bool(x["through_service"]), x["hops"], x["path"]))
    return {"loops": loops[:MAX_LOOPS], "found": len(loops), "rejected": rejected, "search_truncated": cut,
            "note": "A loop is a lead, not proof of layering. Refunds, loans and trading can return funds too. Amounts are upper "
                    "bounds, and different loops can share the same coins."}


def _cosine(a: Counter, b: Counter) -> float:
    norm = math.sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
    return sum(a[k] * b[k] for k in a) / norm if norm else 0.0


def _behaviour(edges: list[dict], address: str) -> dict:
    rows = [e for e in edges if address in (e["from"], e["to"])]
    dated = sorted((e for e in rows if _time(e.get("timestamp"))), key=lambda e: _time(e["timestamp"]))
    funder = next((e["from"] for e in dated if e["to"] == address and not is_nobody(e["from"])), None)
    met = {e["to"] if e["from"] == address else e["from"] for e in rows}
    return {"count": len(rows), "counterparties": {a for a in met if not is_nobody(a)},  # strangers all "share" the zero address
            "hours": Counter(_time(e["timestamp"]).astimezone(timezone.utc).hour for e in dated),
            "assets": Counter(_asset(e) for e in rows), "first_funder": funder}


def behaviour_deviation(seed: str, edges: list[dict]) -> dict:
    """Compare transfer frequencies across two chronological samples of this wallet."""
    rows = [(stamp, e) for e in edges if seed in (e["from"], e["to"])
            and e.get("asset") and (stamp := _time(e.get("timestamp")))]
    rows.sort(key=lambda row: row[0])
    # Keep simultaneous transfers together, choosing the closest valid split to halfway.
    minimum = MIN_BEHAVIOUR_TRANSFERS
    split = min((i for i in range(minimum, len(rows) - minimum + 1) if rows[i-1][0] < rows[i][0]),
                key=lambda i: abs(2 * i - len(rows)), default=None)
    result = {"eligible_transfers": len(rows), "minimum_per_window": minimum}
    if split is None:
        return {**result, "status": "INSUFFICIENT_DATA", "score": None}

    def distance(category):
        earlier = Counter(category(e) for _, e in rows[:split])
        later = Counter(category(e) for _, e in rows[split:])
        # Total variation distance, expressed in percentage points.
        return 50 * sum(abs(earlier[k] / split - later[k] / (len(rows) - split))
                        for k in sorted(earlier.keys() | later.keys()))

    parts = {
        "counterparties": distance(lambda e: e["to"] if e["from"] == seed else e["from"]),
        "asset_mix": distance(_asset),
        "direction": distance(lambda e: e["from"] == seed),
    }
    return {**result, "status": "COMPARED", "earlier": split, "later": len(rows) - split,
            "later_starts_at": rows[split][0].astimezone(timezone.utc).isoformat(),
            "score": round(sum(parts.values()) / len(parts)),
            "components": {k: round(v) for k, v in parts.items()},
            "note": "Average change in transfer shares between earlier and later samples of this wallet. "
                    "Higher means more change. Uncalibrated review lead only. Does not affect risk scores."}


def behaviour_similarity(trace: dict, edges: list[dict]) -> dict:
    """Compare the seed with the other wallets whose own history was read."""
    seed = trace["seed"]
    base = _behaviour(edges, seed)
    result = {"weights": WEIGHTS, "minimum_transfers": MIN_BEHAVIOUR_TRANSFERS, "seed_transfers": base["count"], "wallets": [],
              "note": "Similar behaviour is a lead for review. Customers of one exchange can look alike; it does not "
                      "establish common control."}
    if base["count"] < MIN_BEHAVIOUR_TRANSFERS:
        return {**result, "status": "INSUFFICIENT_DATA"}
    for node in trace.get("nodes") or []:
        address = node["address"]
        if address == seed or not node.get("expanded"):
            continue
        other = _behaviour(edges, address)
        if other["count"] < MIN_BEHAVIOUR_TRANSFERS:
            continue
        mine, theirs = base["counterparties"] - {address}, other["counterparties"] - {seed}
        shared = sorted(mine & theirs)
        funder = base["first_funder"] if base["first_funder"] and base["first_funder"] == other["first_funder"] else None
        parts = {"shared_counterparties": len(shared) / len(mine | theirs) if mine | theirs else 0.0,
                 "active_hours": _cosine(base["hours"], other["hours"]),
                 "common_first_funder": 1.0 if funder else 0.0, "asset_mix": _cosine(base["assets"], other["assets"])}
        result["wallets"].append({
            "address": address, "score": round(sum(WEIGHTS[k] * v for k, v in parts.items())), "transfers": other["count"],
            "components": {k: f"{WEIGHTS[k] * v:.1f}" for k, v in parts.items()},
            "shared_counterparty_addresses": shared[:10], "common_first_funder_in_sample": funder})
    result["wallets"].sort(key=lambda w: (-w["score"], w["address"]))
    result["wallets"] = result["wallets"][:20]
    return {**result, "status": "COMPARED" if result["wallets"] else "INSUFFICIENT_DATA"}


def _listed_contracts(network: str) -> set[str]:
    return {norm(network, r["identifier"]) for r in issuer_asset_records() if r["network"] == network}


def narrative(trace: dict, edges: list[dict], exposure: dict) -> list[dict]:
    """Dated facts: exposure legs first, then the largest transfers in and out per asset, in time order."""
    seed, chosen, network = trace["seed"], {}, trace["network"]
    listed = _listed_contracts(network)

    def add(e, reason):
        key = (e["tx_hash"], e["from"], e["to"], _asset(e), str(e.get("amount")))
        if len(chosen) < MAX_NARRATIVE and key not in chosen:
            chosen[key] = (e, reason)

    for side in ("source_of_funds", "use_of_funds"):
        for row in exposure[side]:
            for path in row["paths"]:
                for leg in path["legs"]:
                    for t in leg["transfers"][:2]:
                        add({**t, "from": leg["from"], "to": leg["to"]}, "exposure path")
    # Anyone can send a token to a wallet. Tokens it only ever received are mostly spam, so they are not the story.
    sent = {_asset(e) for e in edges if e["from"] == seed}
    for own, reason in (("to", "largest received"), ("from", "largest sent")):
        by_asset = defaultdict(list)
        for e in edges:
            if e[own] == seed and _amount(e.get("amount")) and not (own == "to" and e.get("contract") and _asset(e) not in sent):
                by_asset[_asset(e)].append(e)
        # A token contract can record transfers "from" any wallet, so unlisted tokens come last and get one line each.
        known = sorted(a for a in by_asset if not a[1] or norm(network, a[1]) in listed)
        unlisted = sorted((a for a in by_asset if a not in known), key=lambda a: (-len(by_asset[a]), a))
        for asset in known[:5] + unlisted[:MAX_UNLISTED_TOKENS]:
            rows = sorted(by_asset[asset], key=lambda e: (-_amount(e["amount"]), str(e.get("timestamp") or ""), e["tx_hash"]))
            for e in rows[:LARGEST_PER_ASSET if asset in known else 1]:
                add(e, reason)
    rows = sorted(chosen.values(), key=lambda x: (_time(x[0].get("timestamp")) is None,
                                                  _time(x[0].get("timestamp")) or datetime.now(timezone.utc)))
    return [{"step": i, "text": f"{e.get('timestamp') or 'Time unavailable'}: {e['from']} sent "
                                f"{e.get('amount') if e.get('amount') is not None else 'an unknown amount of'} "
                                f"{e.get('asset') or 'unknown asset'} to {e['to']}.",
             "tx_hash": e["tx_hash"], "timestamp": e.get("timestamp"), "block": e.get("block"), "source": e.get("source"),
             "unlisted_token": bool(e.get("contract")) and norm(network, str(e["contract"])) not in listed,
             "selected_because": reason} for i, (e, reason) in enumerate(rows, 1)]


async def block_anchors(network: str, steps: list[dict]) -> dict:
    """Read the header of the blocks holding the cited transactions, at most MAX_ANCHORS of them."""
    adapter, anchors, failed = get_adapter(network), [], []
    wanted: dict[int, list[dict]] = {}
    ranked = sorted(steps, key=lambda s: s["selected_because"] != "exposure path")
    # Some history sources (TRON tokens) give no block number. Ask for the transaction itself while anchors are free.
    deadline = time.monotonic() + BLOCK_LOOKUP_BUDGET_SECONDS
    lookups = max(0, MAX_ANCHORS - len({s["block"] for s in steps if str(s.get("block") or "").isdigit()}))
    for tx_hash in list(dict.fromkeys(s["tx_hash"] for s in ranked if not str(s.get("block") or "").isdigit()))[:lookups]:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            block = (await asyncio.wait_for(adapter.transaction(tx_hash), min(ANCHOR_TIMEOUT_SECONDS, remaining))).get("block")
        except asyncio.TimeoutError:
            break  # a slow provider will be slow for the next one too
        except (ChainError, ValueError, KeyError, TypeError, AttributeError):
            continue
        for step in steps:
            if step["tx_hash"] == tx_hash and str(block or "").isdigit():
                step["block"] = int(block)
    for step in ranked:
        if str(step.get("block") or "").isdigit():
            wanted.setdefault(int(step["block"]), []).append(step)

    async def read(height, cited):
        try:
            block = await asyncio.wait_for(adapter.block(height), ANCHOR_TIMEOUT_SECONDS)
        except (ChainError, asyncio.TimeoutError, ValueError) as exc:
            failed.append({"height": height, "reason": getattr(exc, "code", None) or type(exc).__name__})
            return
        times = [_time(s["timestamp"]) for s in cited if _time(s.get("timestamp"))]
        observed = _time(block.get("timestamp"))
        anchors.append({k: block.get(k) for k in ("height", "block_hash", "previous_hash", "timestamp", "source", "retrieved_at")}
                       | {"tx_hashes": sorted({s["tx_hash"] for s in cited}),
                          "time_matches_transfer": all(t == observed for t in times) if times and observed else None})

    await asyncio.gather(*(read(h, wanted[h]) for h in list(wanted)[:MAX_ANCHORS]))
    anchors.sort(key=lambda a: a["height"])
    return {"anchors": anchors, "failed": failed, "blocks_cited": len(wanted), "blocks_not_read": max(0, len(wanted) - MAX_ANCHORS),
            "transactions_without_block": len({s["tx_hash"] for s in steps if not str(s.get("block") or "").isdigit()}),
            "note": "The provider reported these block hashes when the report was made. Compare them with your own node; "
                    "a changed hash at the same height means the block was replaced."}


async def build(trace: dict) -> dict:
    edges = usable_edges(trace)
    exposure = exposure_paths(trace, edges)
    steps = narrative(trace, edges, exposure)
    summary, coverage = trace.get("summary") or {}, trace.get("data_coverage") or {}
    found = sum(len(exposure[s]) for s in ("source_of_funds", "use_of_funds"))
    screened = bool(summary.get("sanctions_dataset"))
    seed_node = next((n for n in trace.get("nodes") or [] if n["address"] == trace["seed"]), {})
    seed_screening = {"flagged": bool(seed_node.get("flagged")), "sanctions": seed_node.get("sanctions") or "Unknown",
                      "labels": [{k: label.get(k) for k in ("label", "category", "classification", "source")}
                                 for label in seed_node.get("labels") or []][:20]}
    if found:
        conclusion = f"{found} flagged source or destination link(s) found in the retrieved records. Review each path."
    elif not screened:
        conclusion = "Sanctions screening could not run because no list is loaded. Exposure is unknown."
    else:
        conclusion = "No flagged source or destination was found in the retrieved records. This does not show the wallet is safe."
    if not steps:
        conclusion += " No usable transfer of this wallet was retrieved, so its movements were not assessed."
    if seed_screening["flagged"]:
        reason = (seed_screening["sanctions"] if seed_screening["sanctions"] in ("Confirmed sanctions address match", "Potential match")
                  else "high-risk label on record")
        conclusion = f"This wallet itself is flagged: {reason}. " + conclusion
    report = {
        "title": "AMLPro forensic evidence report", "report_id": str(uuid.uuid4()), "methodology": METHODOLOGY,
        "generated_at": now_iso(), "network": trace["network"], "seed": trace["seed"], "max_hops": trace.get("max_hops"),
        "conclusion": conclusion, "seed_screening": seed_screening, "sanctions_dataset_loaded": screened,
        "coverage": {"status": coverage.get("status"), "truncated": summary.get("truncated"), "addresses": summary.get("addresses"),
                     "transfers_retrieved": summary.get("transfers"), "transfers_used": len(edges),
                     "failed_histories": coverage.get("failed_histories"), "sources": coverage.get("unique_sources") or []},
        "inverse_exposure": exposure, "circular_flows": circular_flows(trace, edges), "narrative": steps, "behaviour_similarity": behaviour_similarity(trace, edges),
        "behaviour_deviation": behaviour_deviation(trace["seed"], edges),
        "block_anchors": await block_anchors(trace["network"], steps),
        "limitations": ["Findings cover the records retrieved within the trace limits, not the full chain.",
                        "Transfers show movement between addresses. They do not establish ownership, control or intent.",
                        "The narrative leaves out tokens this wallet only received, because most are unsolicited.",
                        "On UTXO networks the view is by address, not by exact coin."],
    }
    # The shared hash, so the public /verify-report checker accepts this report.
    report["content_sha256"] = recompute_content_hash(report)
    return report
