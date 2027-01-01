"""Independent provider disagreement (roadmap S2.16.01).

Where AMLPro has more than one independent history source for a network (for example public Blockscout and an
Etherscan-compatible API, or Blockscout PRO with a free key), this reads the newest page of an address's history from
each source and compares them over the time window both pages cover:

  common          transfers both sources report with the same amount
  only_in_<a|b>   transfers one source reports and the other does not (within the shared window)
  amount_mismatch the same transaction, kind, asset contract and direction with different amounts

Status: AGREE, DISAGREE, SINGLE_SOURCE (only one source is available: nothing independent to compare),
UNAVAILABLE (a source failed) or NOT_SUPPORTED (no alternative sources for this network family). Reading two pages
costs two provider requests; the route uses one wallet search from the caller's quota. Disagreement is reported,
not resolved: neither source is presumed right.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.auth import get_current_user
from app.chains.base import ChainError
from app.chains.registry import ORDER, get_adapter
from app.entitlements import finish as finish_search, reserve as reserve_search

router = APIRouter(prefix="/intel/provider-agreement", tags=["Data quality"])


def _key(t: dict) -> tuple:
    return (str(t.get("tx_hash") or "").lower(), t.get("kind") or "native", str(t.get("contract") or "").lower(),
            t.get("direction"))


def _amount(v):
    try:
        return Decimal(str(v)).normalize() if v not in (None, "") else None
    except InvalidOperation:
        return None


def _ts(v):
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")) if v else None
    except ValueError:
        return None


def compare_pages(a: list[dict], b: list[dict]) -> dict:
    """Compare two newest-first pages over the window both cover (from the later of the two oldest timestamps)."""
    oldest = [min((s for s in (_ts(t.get("timestamp")) for t in page) if s), default=None) for page in (a, b)]
    floor = max((o for o in oldest if o), default=None)
    within = lambda page: [t for t in page if floor is None or (_ts(t.get("timestamp")) or floor) >= floor]
    # One transaction can have several legs with the same key (two token transfers to different addresses), so the
    # amounts of a key are compared as a sorted list, not the last leg only (seen on production 2027-01-01).
    def legs(page):
        out: dict[tuple, list] = {}
        for t in within(page):
            if t.get("tx_hash"):
                out.setdefault(_key(t), []).append(t.get("amount"))
        return out
    ia, ib = legs(a), legs(b)
    common, mismatch, unknown = [], [], []
    for k in ia.keys() & ib.keys():
        xa, xb = [_amount(v) for v in ia[k]], [_amount(v) for v in ib[k]]
        if None in xa or None in xb:  # a source without the token's decimals gives no amount: not comparable, not a difference
            unknown.append({"tx_hash": k[0], "kind": k[1], "contract": k[2] or None, "direction": k[3], "amount_a": ia[k], "amount_b": ib[k]})
        elif sorted(xa) == sorted(xb):
            common.append(k[0])
        else:
            mismatch.append({"tx_hash": k[0], "kind": k[1], "contract": k[2] or None, "direction": k[3],
                             "amount_a": ", ".join(str(v) for v in ia[k]), "amount_b": ", ".join(str(v) for v in ib[k])})
    only_a = sorted({k[0] for k in ia.keys() - ib.keys()})
    only_b = sorted({k[0] for k in ib.keys() - ia.keys()})
    return {"window_from": floor.isoformat() if floor else None, "compared_a": len(ia), "compared_b": len(ib),
            "common": len(common), "only_in_a": only_a[:50], "only_in_b": only_b[:50], "amount_mismatch": mismatch[:50],
            "amount_not_comparable": unknown[:50],
            "status": "AGREE" if not (only_a or only_b or mismatch) else "DISAGREE"}


async def compare(network: str, address: str, limit: int = 25) -> dict:
    adapter = get_adapter(network)
    address = adapter.validate(address)
    candidates = getattr(adapter, "history_candidates", None)
    if not callable(candidates):
        return {"network": network, "address": address, "status": "NOT_SUPPORTED", "sources": [],
                "note": "This network has no alternative history sources configured in AMLPro."}
    sources = []
    seen_hosts = set()
    for kind, url in candidates():
        host = url.split("/")[2] if "//" in url else url
        if host in seen_hosts:
            continue
        seen_hosts.add(host)
        sources.append((kind, url, host))
    if len(sources) < 2:
        return {"network": network, "address": address, "status": "SINGLE_SOURCE",
                "sources": [{"kind": k, "host": h} for k, _, h in sources],
                "note": "Only one independent history source is available for this network, so there is nothing to "
                        "compare. A free Blockscout PRO or Etherscan key adds a second source."}
    # Read the sources in order until two answer: a public host behind bot protection (HTTP 403) is then reported and
    # passed over for the next independent source instead of ending the comparison (seen on production 2027-01-01).
    pages, errors = [], []
    for kind, url, host in sources:
        if len(pages) == 2:
            break
        try:
            fetch = adapter._blockscout_history if kind == "blockscout" else adapter._etherscan_history
            page = await fetch(address, limit, None, url)
            pages.append({"kind": kind, "host": host, "items": [t for t in page.get("items", []) if not t.get("flags")]})
        except ChainError as exc:
            errors.append({"kind": kind, "host": host, "error": " ".join(str(exc).split())[:200]})
    if len(pages) < 2:
        return {"network": network, "address": address, "status": "UNAVAILABLE",
                "sources": [{"kind": p["kind"], "host": p["host"], "transfers": len(p["items"])} for p in pages] + errors,
                "note": "Fewer than two sources answered, so the pages could not be compared."}
    result = compare_pages(pages[0]["items"], pages[1]["items"])
    return {"network": network, "address": address, **result,
            "source_a": {"kind": pages[0]["kind"], "host": pages[0]["host"], "transfers": len(pages[0]["items"])},
            "source_b": {"kind": pages[1]["kind"], "host": pages[1]["host"], "transfers": len(pages[1]["items"])},
            "sources_not_used": errors,
            "note": "Newest page from each source, compared over the time both cover; spam-flagged rows are excluded. "
                    "A difference is reported, not resolved: neither source is presumed right."}


@router.get("/{network}/{address}")
async def provider_agreement(network: str = Path(..., pattern=r"^[a-z0-9-]{2,40}$"),
                             address: str = Path(..., min_length=2, max_length=130),
                             limit: int = Query(default=25, ge=5, le=50), user=Depends(get_current_user)):
    if network not in ORDER:
        raise HTTPException(status_code=404, detail="Unknown network")
    reservation = reserve_search(user, "wallet_searches")
    try:
        result = await compare(network, address, limit)
    except Exception:
        finish_search(reservation, False)
        raise
    finish_search(reservation, result.get("status") in ("AGREE", "DISAGREE"))
    return result
