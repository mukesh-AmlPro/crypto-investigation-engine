"""Tenant-scoped source category divergence reporting for address labels.

This module compares only stored, approved labels. Divergence is a review cue,
not a claim that the sources are mutually exclusive or that either source is wrong.
It never changes screening or risk scores and performs no provider calls.
"""
from urllib.parse import urldefrag

from fastapi import APIRouter, Depends, HTTPException, Path

from app.auth import get_current_user
from app.chains.registry import UnknownNetwork, get_adapter
from app.chains.validation import InvalidAddress
from app.db import connect
from app.intel.labels import CATEGORIES, CLASSIFICATIONS, labels_for, safe_source_url

router = APIRouter(prefix="/labels", tags=["Address intelligence"])
NETWORK = Path(..., pattern=r"^[a-z0-9-]{2,40}$")
ADDRESS = Path(..., min_length=2, max_length=130)

INTERPRETATION = (
    "Different source categories may describe coexisting roles and are not proof that a label is false. "
    "This report does not change any screening result or risk score."
)


def compare_source_categories(records: list[dict]) -> dict:
    """Group approved source records by cited URL and report comparable category sets.

    Rows without both a publisher name and a safe HTTP(S) source URL are retained
    only in the unverified metadata count; they cannot establish corroboration or
    disagreement between sources.
    """
    groups: dict[str, dict] = {}
    unverified_metadata = 0
    for row in records:
        if row.get("review_status") not in (None, "", "approved"):
            continue
        if row.get("classification") == "USER-ADDED NOTE":
            continue
        source = str(row.get("source") or "").strip()
        source_url = safe_source_url(row.get("source_url"))
        category = str(row.get("category") or "").strip()
        if not source or not source_url or category not in CATEGORIES:
            unverified_metadata += 1
            continue
        identity = urldefrag(source_url)[0]
        group = groups.setdefault(identity, {
            "source_url": identity, "sources": set(), "categories": set(),
            "classifications": set(), "confidence": set(),
            "publication_dates": set(), "last_reviewed": set(),
        })
        group["sources"].add(source)
        group["categories"].add(category)
        for field in ("classification", "confidence", "publication_date", "last_reviewed"):
            value = row.get(field)
            if value not in (None, ""):
                key = {"classification": "classifications", "publication_date": "publication_dates"}.get(field, field)
                group[key].add(str(value))

    source_reports = []
    for identity, group in sorted(groups.items()):
        source_reports.append({
            "source_url": identity,
            "sources": sorted(group["sources"]),
            "categories": sorted(group["categories"]),
            "classifications": sorted(group["classifications"]),
            "confidence": sorted(group["confidence"]),
            "publication_dates": sorted(group["publication_dates"]),
            "last_reviewed": sorted(group["last_reviewed"]),
        })

    category_sets = {tuple(report["categories"]) for report in source_reports}
    if not source_reports:
        state = "SOURCE_METADATA_INSUFFICIENT" if unverified_metadata else "NO_LABELS"
    elif len(source_reports) == 1:
        state = "SINGLE_SOURCE"
    elif len(category_sets) == 1:
        state = "CORROBORATING_CATEGORIES"
    else:
        state = "CATEGORY_DIVERGENCE_REVIEW"

    return {
        "state": state,
        "category_divergence": state == "CATEGORY_DIVERGENCE_REVIEW",
        "source_count": len(source_reports),
        "unverified_source_metadata_count": unverified_metadata,
        "source_reports": source_reports,
        "interpretation": INTERPRETATION,
    }


@router.get("/source-divergence/{network}/{address}")
def source_divergence(network: str = NETWORK, address: str = ADDRESS,
                      user=Depends(get_current_user)):
    """Compare stored approved labels without network access or risk-score mutation."""
    try:
        adapter = get_adapter(network, include_disabled=True)
        validated_address = adapter.validate(address)
    except UnknownNetwork:
        raise HTTPException(status_code=404, detail="Unsupported network")
    except InvalidAddress as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    tenant_id = user.get("tenant_id", "default")
    with connect() as db:
        rows = labels_for(db, network, [validated_address], tenant_id).get(validated_address, [])
    return {
        "network": network,
        "address": validated_address,
        **compare_source_categories(rows),
    }
