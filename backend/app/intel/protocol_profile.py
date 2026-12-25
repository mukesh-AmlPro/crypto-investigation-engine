"""The existing checks of one protocol on one card, and what two protocols share (roadmap S5.8.04, S5.8.02). Read only.

Nothing new is measured here: dependencies, control events, price feeds, stated rules, labels, sanctions and reviewed incident reports are read by
their own modules. There is no score. Each part that could not be read is listed as a gap.
"""
import asyncio

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.chains.base import ChainError, now_iso
from app.db import connect
from app.intel import dependencies, governance, incidents, invariants, oracle_check
from app.intel.contract_control import CONTROL_EVENTS, EVENTS, _latest, _logs, _windows, decode_control
from app.intel.governance import ADDRESS, NET, plain
from app.intel.liquidity import _Reader

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
WINDOWS, MAX_FEEDS, MAX_EVENTS, MAX_ROLES = 5, 6, 30, 5
ITSELF = [{"relation": "itself", "of": None, "of_name": None}]
NOTES = (
    "Facts and gaps only. AMLPro gives no score here, and a short list of facts does not mean a low risk.",
    "Incidents are reports that AMLPro's reviewers accepted for one of these addresses. Attacks that nobody reported here are not known from this card.")
SHARED_NOTE = ("Something that both protocols depend on can carry a problem from one to the other. That is a possible path, not a sign that a problem exists. "
               "Common tokens and feeds are shared by very many protocols. Dependencies that were not found or not read can also be shared.")


async def _changes(adapter, address: str, beacon: str | None) -> dict:
    """Ownership, upgrade, pause and role events of the newest blocks."""
    node, emitters, rows, start, bad = _Reader(adapter), {address} | ({beacon} if beacon else set()), [], None, 0
    latest = await _latest(adapter)
    for first, last in _windows(0, latest, WINDOWS):
        try:
            logs = await _logs(node, sorted(emitters), [list(EVENTS) + list(CONTROL_EVENTS)], first, last)
        except (ChainError, ValueError):
            break
        found = [decode_control(log, emitters, first, last) for log in logs]
        bad += found.count(None)
        rows += [f for f in found if f]
        start = first
    rows.sort(key=lambda e: (e["block"], e["log_index"]), reverse=True)
    return {"events": rows[:MAX_EVENTS], "omitted": max(0, len(rows) - MAX_EVENTS), "unreadable": bad, "from_block": start, "to_block": latest}


async def _feeds(adapter, network: str, addresses: list[str]) -> list[dict]:
    number = max(0, await _latest(adapter) - oracle_check.BEHIND)
    header = await governance._header(adapter, number)

    async def one(a):
        try:
            if header is None:
                raise ValueError
            f = await oracle_check._feed(adapter, network, a, hex(number), header["time"])
            return {k: f[k] for k in ("address", "description", "price", "updated_at", "age_seconds", "longest_past_gap_seconds")} | {
                "older_than_usual": None if None in (f["age_seconds"], f["longest_past_gap_seconds"]) else f["age_seconds"] > f["longest_past_gap_seconds"]}
        except (ChainError, ValueError):
            return {"address": a, "description": None, "price": None, "updated_at": None, "age_seconds": None, "longest_past_gap_seconds": None, "older_than_usual": None}
    return await asyncio.gather(*(one(a) for a in addresses))


def _roles(graph: dict) -> dict[str, list[dict]]:
    """What each address is to which contract. Control of a token that the protocol uses is not control of the protocol, so the contract is named."""
    out, names = {}, {n["address"]: n.get("detail") for n in graph["nodes"]}
    for e in graph["edges"]:
        out.setdefault(e["to"], []).append({"relation": e["relation"], "of": e["from"], "of_name": names[e["from"]]})
    return {a: roles[:MAX_ROLES] for a, roles in out.items()}


async def one(network: str, address: str, tenant_id: str, adapter=None) -> dict:
    graph = await dependencies.graph(network, address, tenant_id, 2, adapter)
    adapter, address = adapter or governance.smart_account._adapter(network), graph["address"]
    nodes, roles, gaps = {n["address"]: n for n in graph["nodes"]}, _roles(graph), []
    direct = [e for e in graph["edges"] if e["from"] == address]
    controls = [{"address": e["to"], "how": e["how"], "type": nodes[e["to"]]["type"], "detail": nodes[e["to"]].get("detail")} for e in direct if e["relation"] == "control"]
    feeds = [a for a, n in nodes.items() if n["type"] == "price feed" and a != address]
    beacon = next((e["to"] for e in direct if "proxy beacon slot" in e["how"]), None)
    changes, prices, rules = await asyncio.gather(_changes(adapter, address, beacon), _feeds(adapter, network, feeds[:MAX_FEEDS]), invariants.check(network, address, adapter), return_exceptions=True)
    for part, name in ((changes, "Control changes"), (prices, "Price feeds"), (rules, "Stated rules")):
        if isinstance(part, BaseException):
            if not isinstance(part, (ChainError, ValueError)):
                raise part
            gaps.append(f"{name}: could not be read ({plain(str(part), 120)}).")
    changes, prices, rules = (None if isinstance(p, BaseException) else p for p in (changes, prices, rules))
    if changes and changes["from_block"] is None:
        gaps.append("Control changes: no block could be read, so recent changes are unknown.")
        changes = None
    elif changes:
        gaps.append(f"Control changes before block {changes['from_block']} were not read.")
        if changes["unreadable"]:
            gaps.append(f"{changes['unreadable']} control event(s) could not be read.")
    if nodes[address].get("not_read"):
        gaps.append(f"The contract itself was not read completely: {nodes[address]['not_read']}.")
    if not controls:
        gaps.append("No admin or owner was found with the getters that AMLPro knows. The contract can still have one.")
    if unknown := sum(n["type"] == "unknown" for n in nodes.values()):
        gaps.append(f"{unknown} of {len(nodes)} addresses could not be identified.")
    if len(feeds) > MAX_FEEDS:
        gaps.append(f"{len(feeds) - MAX_FEEDS} more price feeds were found and not read.")
    if rules is not None and not rules["rules"]:
        gaps.append("No stated rule fits this contract, so none was checked.")
    if not graph["sanctions_checked"]:
        gaps.append("No sanctions list is loaded, so nothing was checked against one.")
    with connect() as db:
        reports = incidents.accepted_for_addresses(db, network, list(nodes))
    return {"address": address, "type": nodes[address]["type"], "detail": nodes[address].get("detail"), "proxy": nodes[address].get("proxy"),
            "labels": (nodes[address].get("facts") or {}).get("labels", []), "controls": controls, "changes": changes, "feeds": prices, "rules": rules and rules["rules"],
            "warnings": [{"address": a, "roles": roles.get(a, ITSELF), "reasons": n["facts"]["warning"]} for a, n in nodes.items() if (n.get("facts") or {}).get("warning")],
            "sanctions_checked": graph["sanctions_checked"], "incidents": [{**r, "roles": roles.get(r["address"].lower(), ITSELF)} for r in reports],
            "addresses_found": len(nodes) - 1, "gaps": gaps, "_nodes": nodes, "_roles": roles}


async def profile(network: str, address: str, other: str | None = None, tenant_id: str = "default", adapter=None) -> dict:
    if other and other.lower() == address.lower():
        raise ValueError("Enter two different contracts")
    sides = await asyncio.gather(*(one(network, a, tenant_id, adapter) for a in (address, other) if a))
    shared = None
    if other:
        left, right = sides
        order = list(dependencies.DISTANCE)
        shared = [{"address": a, "type": n["type"] if n["type"] != "unknown" else right["_nodes"][a]["type"], "detail": n.get("detail") or right["_nodes"][a].get("detail"),
                   "roles": [side["_roles"].get(a, ITSELF) for side in sides], "warning": (n.get("facts") or {}).get("warning", [])}
                  for a, n in left["_nodes"].items() if a in right["_nodes"]]
        shared.sort(key=lambda s: min(order.index(r["relation"]) if r["relation"] in order else -1 for roles in s["roles"] for r in roles))
    return {"network": network, "protocols": [{k: v for k, v in s.items() if not k.startswith("_")} for s in sides], "shared": shared,
            "notes": list(NOTES) + ([SHARED_NOTE] if other else []), "source": "public network nodes and AMLPro's stored labels, lists and reviewed reports", "retrieved_at": now_iso()}


@router.get("/{network}/protocol/{address}")
async def protocol_profile(network: str = NET, address: str = ADDRESS, other: str | None = Query(None, pattern=r"^0x[0-9a-fA-F]{40}$"), user=Depends(get_current_user)):
    return await governance._metered(user, lambda: profile(network, address, other, user.get("tenant_id", "default")))
