"""Scam network and profit-sharing analysis (master prompt section 23).

Input: several victim wallets on one network. AMLPro traces forward from each
victim and reports:
* common destination wallets reached from two or more victims, with the path
  and transactions from every victim (evidence for "multiple victims, one
  destination");
* the role each common destination plays in the observed flow (first-hop
  collector vs. later hop), described as a position in the flow, never as an
  identity;
* repeated payout splits from those destinations to downstream wallets
  (possible operator/collaborator profit sharing), using the assistant's rule.
Similar behaviour or shared destinations do NOT prove common ownership; every
result says so and lists the evidence it rests on.
"""
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import get_current_user
from app.entitlements import reserve as reserve_search, finish as finish_search
from app.chains.base import ChainError
from app.chains.registry import ORDER, UnknownNetwork, get_adapter
from app.chains.validation import InvalidAddress
from app.intel import assistant
from app.intel.trace import trace as run_trace

router = APIRouter(prefix="/intel/scam-network", tags=["Scam network analysis"])
METHODOLOGY = "scam-network-0.1"
DISCLAIMER = ("Shared destinations and similar payout patterns show where funds went. They do not prove that wallets "
              "belong to the same person or group. Exchange and service addresses are often shared by unrelated users.")


class ScamNetworkIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    victims: list[str] = Field(min_length=2, max_length=10)
    max_hops: int = Field(default=2, ge=1, le=3)
    max_addresses_per_victim: int = Field(default=20, ge=5, le=40)
    date_from: str | None = Field(default=None, max_length=40)
    date_to: str | None = Field(default=None, max_length=40)
    asset: str | None = Field(default=None, max_length=80)


def _path_edges(trace: dict, path: list[str]) -> list[dict]:
    """The transfers along a path (first matching edge for each step)."""
    out = []
    for a, b in zip(path, path[1:]):
        e = next((e for e in trace["edges"] if e["from"] == a and e["to"] == b), None)
        if e:
            out.append({"from": a, "to": b, "tx_hash": e["tx_hash"], "asset": e["asset"], "amount": e["amount"],
                        "timestamp": e["timestamp"]})
    return out


def _infrastructure_graph(common: list[dict], victims: list[str]) -> dict:
    """Project only the evidenced paths to shared destinations (S10.11.01)."""
    destinations = {c["address"]: c for c in common}
    nodes, edges = {}, {}
    for destination in common:
        for victim, path in destination["evidence"].items():
            for transfer in path:
                a, b = transfer["from"], transfer["to"]
                for address in (a, b):
                    if address in nodes:
                        continue
                    node = {"address": address, "role": "intermediary"}
                    if address in victims:
                        node["role"] = "victim"
                    elif address in destinations:
                        node.update(role="common_destination", confidence=destinations[address]["confidence"])
                    nodes[address] = node
                key = (a, b, transfer["tx_hash"], transfer["asset"], transfer["amount"], transfer["timestamp"])
                edge = edges.setdefault(key, {**transfer, "victims": []})
                if victim not in edge["victims"]:
                    edge["victims"].append(victim)
    return {"nodes": list(nodes.values()), "edges": list(edges.values())}


def _parents(trace: dict) -> dict:
    parent = {}
    for e in sorted(trace["edges"], key=lambda e: e.get("hop") or 0):
        parent.setdefault(e["to"], e["from"])
    return parent


def _path(parent: dict, seed: str, address: str) -> list[str]:
    path, cur, guard = [address], address, 0
    while cur != seed and cur in parent and guard < 10:
        cur = parent[cur]
        path.append(cur)
        guard += 1
    return list(reversed(path)) if cur == seed else []


async def analyse(req: ScamNetworkIn, tenant_id: str = "default") -> dict:
    if req.network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    adapter = get_adapter(req.network)
    victims, invalid = [], []
    for v in req.victims:
        try:
            norm = adapter.validate(v.strip())
            if norm not in victims:
                victims.append(norm)
        except (InvalidAddress, ValueError) as exc:
            invalid.append({"address": v, "reason": str(exc)})
    if invalid:
        raise HTTPException(status_code=422, detail={"code": "invalid_addresses", "message": "Some victim addresses are not valid "
                                                     f"{adapter.name} addresses.", "invalid": invalid})
    if len(victims) < 2:
        raise HTTPException(status_code=422, detail="Enter at least two different victim wallets")

    traces, errors = {}, []
    for v in victims:
        try:
            traces[v] = await run_trace(req.network, v, direction="forward", max_hops=req.max_hops,
                                        max_addresses=req.max_addresses_per_victim, asset=req.asset,
                                        date_from=req.date_from, date_to=req.date_to, tenant_id=tenant_id)
        except ChainError as exc:
            errors.append({"victim": v, "error": str(exc)})

    reached = defaultdict(dict)   # address -> victim -> path
    node_info = {}
    for v, t in traces.items():
        parent = _parents(t)
        for n in t["nodes"]:
            a = n["address"]
            if a in victims or n.get("role") == "mint_or_burn":  # everybody's tokens are burned to the same address
                continue
            path = _path(parent, v, a)
            if path:
                reached[a][v] = path
                node_info.setdefault(a, n)

    common = []
    for a, by_victim in reached.items():
        if len(by_victim) < 2:
            continue
        n = node_info[a]
        hops = sorted({len(p) - 1 for p in by_victim.values()})
        labels = n.get("labels", [])
        service = [l for l in labels if l.get("category") in ("exchange", "bridge", "defi", "custodian", "merchant")]
        position = ("first-hop collector (received directly from several victims)" if hops[0] == 1
                    else f"downstream wallet (reached at hop {hops[0]}+)")
        confidence = "Low" if service else ("Medium" if hops[0] == 1 and len(by_victim) >= 3 else "Low")
        common.append({
            "address": a, "victims_reaching": len(by_victim), "victims": sorted(by_victim), "position_in_flow": position,
            "hops": hops, "labels": [{"label": l.get("label"), "category": l.get("category"),
                                      "classification": l.get("classification")} for l in labels],
            "sanctions": n.get("sanctions"), "flagged": n.get("flagged", False),
            "evidence": {v: _path_edges(traces[v], p) for v, p in by_victim.items()},
            "confidence": confidence,
            "confidence_basis": ("Labelled service address: many unrelated users send funds here." if service else
                                 "Number of victims reaching the address and how directly they reach it."),
            "alternative_explanations": (["This is a labelled service (exchange, bridge, DeFi) used by many people."] if service else
                                         ["A shared service address that is not labelled yet.",
                                          "Coincidental use of the same intermediary."]),
        })
    common.sort(key=lambda c: (-c["victims_reaching"], min(c["hops"])))

    # Profit sharing: repeated payout splits out of each common destination (first 5).
    payouts = []
    for c in common[:5]:
        try:
            page = await adapter.history(c["address"], 50)
        except ChainError as exc:
            payouts.append({"address": c["address"], "error": str(exc)})
            continue
        found = assistant.analyse(page.get("items", []), c["address"], req.network)
        rule = next((f for f in found["findings"] if f["id"] == "repeated_payout_ratio"), None)
        if rule:
            recipients = defaultdict(int)
            for ev in rule["evidence"]:
                recipients[ev["larger_to"]] += 1
                recipients[ev["smaller_to"]] += 1
            payouts.append({"address": c["address"], "splits": sorted({ev["split"] for ev in rule["evidence"]}),
                            "occurrences": len(rule["evidence"]), "recipients": dict(recipients),
                            "supporting_transactions": rule["supporting_transactions"],
                            "description": "Funds leaving this common destination were split two ways in a fixed "
                                           "proportion. The larger share is often kept by an operator and the "
                                           "smaller paid to a collaborator, but this is a pattern, not proof.",
                            "confidence": rule["confidence"]})

    gaps = []
    for v, t in traces.items():
        if t["summary"].get("truncated"):
            gaps.append(f"Trace from victim {v} hit the address limit; some destinations may be missing.")
        if t.get("errors"):
            gaps.append(f"{len(t['errors'])} wallet(s) in the trace from {v} could not be retrieved.")
    gaps += [f"Victim {e['victim']} could not be traced: {e['error']}" for e in errors]
    return {
        "methodology_version": METHODOLOGY, "network": req.network, "network_name": adapter.name, "victims": victims,
        "settings": {"max_hops": req.max_hops, "max_addresses_per_victim": req.max_addresses_per_victim,
                     "date_from": req.date_from, "date_to": req.date_to, "asset": req.asset},
        "common_destinations": common, "profit_sharing": payouts,
        "infrastructure_graph": _infrastructure_graph(common, victims),
        "per_victim": {v: {"addresses": t["summary"]["addresses"], "transfers": t["summary"]["transfers"],
                           "truncated": t["summary"]["truncated"], "exposures": len(t["exposures"])} for v, t in traces.items()},
        "data_gaps": gaps, "disclaimer": DISCLAIMER,
        "summary": (f"{len(common)} wallet(s) received funds from two or more of the {len(victims)} victims"
                    + (f"; {sum(1 for p in payouts if 'splits' in p)} show repeated payout splits." if common else ".")),
    }


@router.post("")
async def scam_network(payload: ScamNetworkIn, user=Depends(get_current_user)):
    if payload.network not in ORDER:
        raise HTTPException(status_code=404, detail="Unsupported network")
    adapter = get_adapter(payload.network)
    victims, invalid = [], []
    for raw in payload.victims:
        try:
            normalized = adapter.validate(raw.strip())
            if normalized not in victims:
                victims.append(normalized)
        except (InvalidAddress, ValueError) as exc:
            invalid.append({"address": raw, "reason": str(exc)})
    if invalid:
        raise HTTPException(status_code=422, detail={"code": "invalid_addresses",
                            "message": f"Some victim addresses are not valid {adapter.name} addresses.", "invalid": invalid})
    if len(victims) < 2:
        raise HTTPException(status_code=422, detail="Enter at least two different victim wallets")
    reservations = []
    try:
        for _ in victims:
            reservations.append(reserve_search(user, "wallet_searches"))
    except BaseException:
        for reservation in reservations:
            finish_search(reservation, False)
        raise
    try:
        result = await analyse(payload, user.get("tenant_id", "default"))
    except BaseException:
        for reservation in reservations:
            finish_search(reservation, False)
        raise
    successful_victims = set(result["per_victim"])
    for victim, reservation in zip(victims, reservations):
        finish_search(reservation, victim in successful_victims)
    audit.record_standalone("scam_network.analysed", actor=user, target_type="network", target_id=payload.network,
                            details={"victims": result["victims"], "common_destinations": len(result["common_destinations"])})
    return result
