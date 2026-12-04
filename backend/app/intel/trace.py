"""Generic multi-hop fund-flow tracing on any supported network.

Address-level tracing over normalised transfer histories: forward (outgoing),
backward (incoming) or bidirectional, with hop, amount, asset, date and
counterparty filters, path finding, and direct/indirect exposure to
sanctioned or labelled addresses. Movement between addresses does not
establish ownership; for UTXO chains this is an address-level (not
outpoint-exact) view.
"""
from collections import deque
from decimal import Decimal, InvalidOperation

from app.chains.base import ChainError, now_iso
from app.chains.registry import get_adapter
from app.db import connect
from app.intel import completeness, sanctions
from app.intel.labels import labels_for
from app.intel.risk import HIGH_RISK_CATEGORIES


def _d(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, TypeError):
        return None


async def trace(network: str, seed: str, *, direction: str = "forward", max_hops: int = 2, max_addresses: int = 25,
                asset: str | None = None, min_amount: str | None = None, date_from: str | None = None,
                date_to: str | None = None, exclude: list[str] | None = None, target: str | None = None,
                tenant_id: str = "default") -> dict:
    if direction not in ("forward", "backward", "both"):
        raise ValueError("direction must be forward, backward or both")
    max_hops = max(1, min(max_hops, 5))
    max_addresses = max(1, min(max_addresses, 60))
    adapter = get_adapter(network)
    seed = adapter.validate(seed)
    target = adapter.validate(target) if target else None
    minimum = _d(min_amount) if min_amount else None
    excluded = {e.strip() for e in (exclude or []) if e.strip()}

    nodes = {seed: {"address": seed, "hop": 0, "role": "seed", "expanded": False}}
    edges, seen_edges, errors = [], set(), []
    parent = {seed: None}
    queue = deque([(seed, 0)])
    expanded = 0
    truncated = False
    while queue:
        address, hop = queue.popleft()
        if hop >= max_hops:
            continue
        if expanded >= max_addresses:
            truncated = True
            break
        expanded += 1
        nodes[address]["expanded"] = True
        try:
            page = await adapter.history(address, 50)
        except ChainError as exc:
            errors.append({"address": address, "error": str(exc)})
            nodes[address]["error"] = str(exc)
            continue
        nodes[address]["history_complete"] = page.get("complete_history")
        for t in page["items"]:
            d = t.get("direction")
            if d not in ("in", "out"):
                continue
            if direction == "forward" and d != "out" or direction == "backward" and d != "in":
                continue
            if asset and t.get("asset") != asset and (t.get("contract") or "") != asset:
                continue
            amount = _d(t.get("amount"))
            if minimum is not None and (amount is None or amount < minimum):
                continue
            ts = t.get("timestamp") or ""
            if date_from and ts and ts < date_from or date_to and ts and ts > date_to:
                continue
            other = t.get("to_address") if d == "out" else t.get("from_address")
            if not other or other == "coinbase" or other in excluded:
                continue
            key = (t["tx_hash"], t.get("from_address"), t.get("to_address"), t.get("asset"))
            if key in seen_edges:
                continue
            seen_edges.add(key)
            edges.append({"from": t.get("from_address"), "to": t.get("to_address"), "tx_hash": t["tx_hash"], "asset": t.get("asset"),
                          "contract": t.get("contract"), "amount": t.get("amount"), "timestamp": t.get("timestamp"), "hop": hop + 1,
                          "direction": "forward" if d == "out" else "backward"})
            if other not in nodes:
                nodes[other] = {"address": other, "hop": hop + 1, "role": "counterparty", "expanded": False}
                parent[other] = address
                if hop + 1 < max_hops:
                    queue.append((other, hop + 1))
    if queue:
        truncated = True

    # Enrich with labels and sanctions; classify exposure.
    with connect() as db:
        labels = labels_for(db, network, list(nodes), tenant_id)
        dataset = sanctions.dataset_available(db)
        screens = {a: sanctions.screen_address(db, network, a) for a in nodes}
    exposures = []
    for a, n in nodes.items():
        n["labels"] = labels.get(a, [])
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
    path_to_target = _path(parent, target) if target and target in nodes else None
    result = {
        "network": network, "seed": seed, "direction": direction, "max_hops": max_hops, "generated_at": now_iso(),
        "filters": {"asset": asset, "min_amount": min_amount, "date_from": date_from, "date_to": date_to, "excluded": sorted(excluded)},
        "nodes": list(nodes.values()), "edges": edges, "exposures": exposures,
        "target": target, "path_to_target": path_to_target,
        "target_found": bool(path_to_target),
        "summary": {"addresses": len(nodes), "transfers": len(edges), "expanded": expanded, "truncated": truncated,
                    "flagged_addresses": sum(1 for n in nodes.values() if n["flagged"]), "sanctions_dataset": dataset},
        "errors": errors, "source": adapter.source_name(),
        "limitations": [
            "Address-level tracing over the most recent page of each address's history (up to 50 transfers per address).",
            "Edges show value movement only; they do not establish ownership or control.",
            "Potential and unverified relationships require analyst review. Truncated traces may miss paths.",
        ],
    }
    result["completeness"] = completeness.check(result, adapter.family)
    return result


def _path(parent: dict, address: str | None) -> list[str] | None:
    if address is None or address not in parent:
        return None
    path = []
    while address is not None:
        path.append(address)
        address = parent[address]
    return list(reversed(path))
