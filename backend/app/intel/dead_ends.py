"""Why a fund trace stops at each endpoint (roadmap S3.15.02).

Every address where a trace ends gets one reason, so an investigator can tell a real end (funds reached a service
or are still sitting there) from an artificial one (hop limit, budget, missing history). Reasons, in order:
risk endpoint, mint or burn address, mixer, bridge (continue on the destination chain), service such as an exchange (request records
from the service), trading pool or vault by its code, history unavailable, hop limit, trace budget, funds not moved on within the history read
(partial or complete history said separately). This explains the trace; it never says where funds finally are.
"""
SERVICE = {"exchange", "custodian", "defi", "merchant", "gambling"}
ACTION = {
    "risk_endpoint": "Sanctioned or high-risk address: record it as exposure; do not treat it as the end of the funds.",
    "mint_or_burn": "Tokens were created, destroyed or unwrapped here. No person holds this address, so there is no wallet to follow.",
    "mixer": "Funds entered a mixer. AMLPro does not trace through mixers; look for outputs by timing and amount only with care.",
    "bridge": "Funds were bridged. Continue on the destination chain with the bridge's message or deposit identifier.",
    "service": "Funds reached a service. Its internal ledger is off chain: send a preservation or information request.",
    "trading_pool": "This contract pools the money of many people (read from its code). Open the same transaction to see what came out, and trace from the wallet that received it.",
    "history_unavailable": "AMLPro could not read this address's history. Retry later or check another source.",
    "hop_limit": "The trace stopped at its hop limit. Trace again from this address to go further.",
    "budget": "The trace ran out of its address or page budget before reaching this address. Trace again from here.",
    "not_moved_complete": "No onward transfer in the full history read: the funds may still be held here.",
    "not_moved_partial": "No onward transfer in the part of the history read; more history may exist.",
}


def classify(trace: dict) -> dict:
    nodes = {n["address"]: n for n in trace.get("nodes") or []}
    forward = trace.get("direction") != "backward"
    onward = {e["from"] if forward else e["to"] for e in trace.get("edges") or []}
    errors = {e.get("address") for e in trace.get("errors") or []}
    pages = {p["address"]: p for p in (trace.get("data_coverage") or {}).get("per_address") or []}
    max_hops = trace.get("max_hops") or 0
    out = []
    for a, n in nodes.items():
        if a == trace.get("seed") or a in onward:
            continue
        cats = {str(l.get("category")) for l in n.get("labels") or []}
        if n.get("flagged"):
            code = "risk_endpoint"
        elif n.get("role") == "mint_or_burn":
            code = "mint_or_burn"
        elif "mixer" in cats:
            code = "mixer"
        elif "bridge" in cats:
            code = "bridge"
        elif cats & SERVICE:
            code = "service"
        elif (n.get("code") or {}).get("shared_funds"):
            code = "trading_pool"
        elif a in errors:
            code = "history_unavailable"
        elif not n.get("expanded"):
            code = "hop_limit" if n.get("hop", 0) >= max_hops else "budget"
        else:
            p = pages.get(a) or {}
            full = p.get("complete_history") is True and not p.get("next_page_available") and not p.get("truncation_reasons")
            code = "not_moved_complete" if full else "not_moved_partial"
        out.append({"address": a, "hop": n.get("hop"), "reason": code, "next_step": ACTION[code],
                    "labels": [l.get("label") for l in n.get("labels") or []][:3]})
    counts: dict[str, int] = {}
    for x in out:
        counts[x["reason"]] = counts.get(x["reason"], 0) + 1
    artificial = sum(counts.get(k, 0) for k in ("hop_limit", "budget", "history_unavailable", "not_moved_partial"))
    return {"endpoints": sorted(out, key=lambda x: (x["hop"] or 0, x["address"])), "counts": counts,
            "artificial_endpoints": artificial,
            "note": "Explains where and why the trace stopped. It does not show where the funds finally are."}


def path_evidence(trace: dict, max_edges_per_hop: int = 5) -> None:
    """S3.15.04: attach to each exposure the transfers along its path, hop by hop (tx hash, amount, asset, time), so the
    reader can open every step. Edges are those the trace observed between the two addresses in either direction;
    more than one transfer per hop is listed (up to max_edges_per_hop) because the trace does not decide which one
    carried the funds."""
    edges = trace.get("edges") or []
    by_pair: dict[tuple, list] = {}
    for e in edges:
        by_pair.setdefault((e.get("from"), e.get("to")), []).append(e)
    for x in trace.get("exposures") or []:
        path, steps = x.get("path") or [], []
        for a, b in zip(path, path[1:]):
            found = by_pair.get((a, b), []) + by_pair.get((b, a), [])
            found = sorted(found, key=lambda e: str(e.get("timestamp") or ""))
            steps.append({"from": a, "to": b, "transfers": [{k: e.get(k) for k in ("tx_hash", "amount", "asset", "timestamp", "direction")}
                                                            for e in found[:max_edges_per_hop]], "more": max(0, len(found) - max_edges_per_hop)})
        x["path_evidence"] = steps
