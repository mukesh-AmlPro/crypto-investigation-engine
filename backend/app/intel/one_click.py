"""One bounded run that collects what AMLPro can say about one wallet (roadmap S3.14). It joins existing readers; nothing is scored anew.

The wallet page's profile and a trace in both directions (2 hops, at most 10 wallets) are read at the same time. The answer is sorted into parts:
first funding, sources and uses, main paths, bridge transfers, risk evidence. Each part says whether it was read, read partly, or failed and why.
Transfers show movement between addresses, never who owns them.
"""
import asyncio
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.chains.base import ChainError, SourceUnavailable, now_iso
from app.chains.registry import UnknownNetwork, get_adapter
from app.chains.validation import InvalidAddress
from app.entitlements import finish, reserve
from app.intel import forensic_report, profile
from app.intel.trace import trace

router = APIRouter(prefix="/intel", tags=["Investigation intelligence"])
HOPS, WALLETS, SECONDS = 2, 10, 150
MAX_ROWS, MAX_MAIN = 10, 8
READ, PARTIAL, FAILED = "read", "partly read", "not read"
LIMITS = (
    "The run is bounded: the newest pages of each history, 2 hops and at most 10 wallets. What lies outside is unknown.",
    "Money that moves between two addresses does not show who owns or controls them. A first funder is a lead, not an owner.",
    "Amounts along a path are upper bounds: the smallest step, in one asset, in a possible time order. Mixed money is not separated.",
    "Bridge transfers are found by labels on known bridge addresses. The other side of a bridge is not followed here.")


def _part(state: str, reason: str | None = None, **data) -> dict:
    return {"state": state, "reason": reason, **data}


def _side(counterparties: list[dict], way: str) -> list[dict]:
    """The counterparties with the most transfers in one direction; amounts stay per asset."""
    rows = [{"address": c["address"], "transfers": c[f"{way}_count"], "assets": [{"asset": str(a)[:80], "amount": str(v[way])} for a, v in (c.get("assets") or {}).items() if Decimal(str(v[way] or 0))][:5],
             "first_seen": c.get("first_seen"), "last_seen": c.get("last_seen"), "sanctions": c.get("sanctions"),
             "labels": [{k: x.get(k) for k in ("label", "category", "classification", "source")} for x in c.get("labels") or []][:5]} for c in counterparties if c.get(f"{way}_count")]
    return sorted(rows, key=lambda r: (-r["transfers"], r["address"]))


def main_paths(traced: dict, edges: list[dict]) -> dict:
    """Two-step movements through the wallet's own neighbours, in and out, with an amount that the times allow."""
    seed, out = traced["seed"], {}
    near = lambda rows: list(dict.fromkeys(e["to"] for e in rows if e["from"] == seed))
    for side, rows in (("out", edges), ("in", [{**e, "from": e["to"], "to": e["from"]} for e in edges])):
        ends = {e["to"] for e in rows if e["from"] in near(rows)} - {seed}
        paths, cut = forensic_report.simple_paths(rows, seed, ends, HOPS)
        found = [forensic_report.path_evidence(edges, p if side == "out" else p[::-1]) for p in paths if len(p) == HOPS + 1]
        found = [f for f in found if f["status"] == "AMOUNT_BOUND"]
        found.sort(key=lambda f: (-sum(leg["transfer_count"] for leg in f["legs"]), f["path"]))
        out[side] = {"paths": found[:MAX_MAIN], "found": len(found), "search_cut": cut}
    return out


def bridge_transfers(traced: dict, edges: list[dict]) -> list[dict]:
    known = {n["address"]: next((x for x in n.get("labels") or [] if x.get("category") == "bridge"), None) for n in traced.get("nodes") or []}
    rows = []
    for e in edges:
        side = "to" if known.get(e["to"]) else "from" if known.get(e["from"]) else None
        if side:
            label = known[e[side]]
            rows.append({**{k: e.get(k) for k in ("tx_hash", "from", "to", "amount", "asset", "timestamp", "hop")}, "direction": "into the bridge" if side == "to" else "out of the bridge",
                         "bridge": label.get("label"), "source": label.get("source")})
    return sorted(rows, key=lambda r: str(r["timestamp"] or ""), reverse=True)


def assemble(network: str, address: str, about: dict | Exception, traced: dict | Exception) -> dict:
    gaps, why = [], lambda exc: str(exc)[:200] or "the time limit was reached"
    parts = {}
    if isinstance(about, Exception):
        lost = _part(FAILED, why(about))
        parts.update(funding=lost, sources_and_uses=lost)
        gaps.append(f"The wallet's own history was not read: {why(about)}. First funding, sources and uses are unknown.")
    else:
        coverage = about.get("coverage") or {}
        state = READ if coverage.get("complete_history") else PARTIAL if coverage.get("pages_fetched") else FAILED
        reason = coverage.get("history_error") or (None if state == READ else "Only the newest part of the history was read." if state == PARTIAL else "The history source gave nothing.")
        funder = about.get("first_funder")
        parts["funding"] = _part(state, reason, first_funder=funder)
        cps = about.get("counterparties") or []
        incoming, outgoing = _side(cps, "in"), _side(cps, "out")
        parts["sources_and_uses"] = _part(state, reason, sources=incoming[:MAX_ROWS], uses=outgoing[:MAX_ROWS], sources_total=len(incoming), uses_total=len(outgoing),
                                          exchanges=(about.get("exchange_endpoints") or [])[:MAX_ROWS], first_seen=about.get("first_seen_in_sample"), last_seen=about.get("last_seen_in_sample"))
        if state != READ:
            gaps.append(f"The wallet's own history was {state}: {reason}")
        if state != FAILED and not funder:
            gaps.append("No first funder: no incoming transfer with a time and a sender was read.")
        if (about.get("balance") or {}).get("error"):
            gaps.append(f"The balance was not read: {str(about['balance']['error'])[:200]}")
    if isinstance(traced, Exception) or (traced.get("data_coverage") or {}).get("status") == "ERROR":
        reason = why(traced) if isinstance(traced, Exception) else "no history could be read from the provider"
        lost = _part(FAILED, reason)
        parts.update(paths=lost, bridges=lost)
        gaps.append(f"The trace was not read: {reason}. Paths, bridge transfers and indirect exposure are unknown.")
        exposure = graph = None
    else:
        edges, summary, coverage = forensic_report.usable_edges(traced), traced.get("summary") or {}, traced.get("data_coverage") or {}
        failed = coverage.get("failed_histories") or 0
        state = PARTIAL if summary.get("truncated") or failed or coverage.get("status") != "COMPLETE" else READ
        reason = "; ".join(filter(None, ("the trace reached a limit" if summary.get("truncated") else None, f"{failed} wallet histories failed" if failed else None,
                                         None if coverage.get("status") == "COMPLETE" or summary.get("truncated") or failed else "not every history was read to its start"))) or None
        exposure = forensic_report.exposure_paths(traced, edges)
        parts["paths"] = _part(state, reason, **main_paths(traced, edges), addresses=summary.get("addresses"), transfers=len(edges))
        hops = bridge_transfers(traced, edges)
        parts["bridges"] = _part(state, reason, transfers=hops[:MAX_ROWS * 2], total=len(hops))
        if reason:
            gaps.append(f"The trace was partly read: {reason}.")
        graph = {k: traced.get(k) for k in ("nodes", "edges")}
    risk, screen = ({}, {}) if isinstance(about, Exception) else (about.get("risk") or {}, about.get("sanctions") or {})
    loaded = None if isinstance(about, Exception) else bool(screen.get("dataset_available"))
    if loaded is False:
        gaps.append("No sanctions list is loaded, so nothing was checked against one.")
    state = FAILED if isinstance(about, Exception) and exposure is None else PARTIAL if isinstance(about, Exception) or exposure is None or not loaded or parts["funding"]["state"] != READ or parts["paths"]["state"] != READ else READ
    parts["risk"] = _part(state, None if state == READ else "see what is missing", band=risk.get("band"), score=risk.get("score"), factors=(risk.get("factors") or [])[:MAX_ROWS],
                          sanctions=screen.get("classification") if loaded else "not checked", labels=[] if isinstance(about, Exception) else (about.get("labels") or [])[:MAX_ROWS],
                          flagged_sources=(exposure or {}).get("source_of_funds"), flagged_uses=(exposure or {}).get("use_of_funds"))
    return {"network": network, "address": address, "generated_at": now_iso(), "bounds": {"hops": HOPS, "wallets": WALLETS, "seconds": SECONDS}, "parts": parts, "gaps": gaps, "limits": list(LIMITS), "graph": graph}


async def investigate(network: str, address: str, tenant_id: str = "default") -> dict:
    a = get_adapter(network).validate(address)

    async def bounded(work):
        try:
            return await asyncio.wait_for(work, SECONDS)
        except asyncio.TimeoutError:
            return SourceUnavailable("the time limit was reached")
        except ChainError as exc:
            return exc
    about, traced = await asyncio.gather(bounded(profile.build_profile(network, a, tenant_id=tenant_id)), bounded(
        trace(network, a, direction="both", max_hops=HOPS, max_addresses=WALLETS, tenant_id=tenant_id)))
    if isinstance(about, Exception) and isinstance(traced, Exception):
        raise SourceUnavailable(f"Nothing could be read about this wallet, so everything is unknown. {about}")
    return assemble(network, a, about, traced)


class InvestigateIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(min_length=2, max_length=130)


async def metered(user, work):
    """One wallet search, given back when nothing came out."""
    reservation = reserve(user, "wallet_searches")
    try:
        result = await work()
    except BaseException as exc:
        finish(reservation, False)
        if isinstance(exc, UnknownNetwork):
            raise HTTPException(status_code=404, detail="Unsupported network")
        if isinstance(exc, (InvalidAddress, ValueError)):
            raise HTTPException(status_code=422, detail=str(exc))
        if isinstance(exc, ChainError):
            raise HTTPException(status_code=503, detail=str(exc))
        raise
    finish(reservation, True)
    return result


@router.post("/investigate")
async def one_click(payload: InvestigateIn, user=Depends(get_current_user)):
    return await metered(user, lambda: investigate(payload.network, payload.address.strip(), user.get("tenant_id", "default")))
