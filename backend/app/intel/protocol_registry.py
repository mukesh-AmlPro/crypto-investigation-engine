"""Read-only, versioned protocol registry with explicit source coverage and review freshness.

Source-confirmed means a pinned publisher source lists the deployment. It does not
mean the address is live or that its deployed bytecode was independently verified.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Query

from app.chains.registry import UnknownNetwork, get_adapter
from app.chains.validation import InvalidAddress
from app.intel.labels import norm

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
REGISTRY_PATH = Path(__file__).with_name("protocol_registry.json")
SOURCE_PACK_PATH = Path(__file__).with_name("label_packs") / "official_defi.json"
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
_CONFIDENCE = {"source_confirmed", "source_reported", "unverified"}
_LICENSES = {"MIT", "Apache-2.0", "BSD-3-Clause", "ISC"}
_REQUIRED = (
    "network", "address", "protocol", "type", "deployment_source", "source_url",
    "source_commit", "source_license", "verification_method", "last_reviewed",
    "confidence", "confidence_basis", "limitations",
)


class RegistryValidationError(ValueError):
    """Raised when protocol registry metadata is malformed or unsupported."""


def _canonical_identity(network: str, address: str) -> tuple[str, str]:
    """Use the same chain-aware canonical form as the existing label store."""
    try:
        adapter = get_adapter(network, include_disabled=True)
        validated_address = adapter.validate(address)
    except UnknownNetwork as exc:
        raise RegistryValidationError("network is not registered") from exc
    except InvalidAddress as exc:
        raise RegistryValidationError("address is invalid for its network") from exc
    return network, norm(network, validated_address)


def validate_registry_document(document: dict, *, as_of: date | None = None) -> dict:
    """Validate all source/provenance fields and annotate entries against their review age."""
    if not isinstance(document, dict):
        raise RegistryValidationError("Registry root must be an object")
    if type(document.get("schema_version")) is not int or document["schema_version"] != 1:
        raise RegistryValidationError("Unsupported registry schema_version")
    if not isinstance(document.get("registry_version"), str) or not _VERSION.fullmatch(document["registry_version"]):
        raise RegistryValidationError("registry_version must use numeric MAJOR.MINOR.PATCH form")
    stale_after_days = document.get("stale_after_days")
    if type(stale_after_days) is not int or not 1 <= stale_after_days <= 3650:
        raise RegistryValidationError("stale_after_days must be an integer from 1 through 3650")
    if document.get("coverage") != "CURATED_INITIAL_SUBSET":
        raise RegistryValidationError("coverage must explicitly identify the curated subset")
    entries = document.get("entries")
    if not isinstance(entries, list) or not entries:
        raise RegistryValidationError("entries must be a non-empty array")

    today = as_of or datetime.now(timezone.utc).date()
    seen: set[tuple[str, str]] = set()
    reviewed_entries = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise RegistryValidationError(f"entries[{index}] must be an object")
        for key in _REQUIRED:
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                raise RegistryValidationError(f"entries[{index}].{key} must be a non-empty string")
        if entry["confidence"] not in _CONFIDENCE:
            raise RegistryValidationError(f"entries[{index}].confidence is unsupported")
        if entry["source_license"] not in _LICENSES:
            raise RegistryValidationError(f"entries[{index}].source_license is not an allowed SPDX identifier")
        if not _COMMIT.fullmatch(entry["source_commit"]):
            raise RegistryValidationError(f"entries[{index}].source_commit must be a full 40-character commit")
        parsed_url = urlparse(entry["source_url"])
        if parsed_url.scheme != "https" or not parsed_url.netloc or entry["source_commit"] not in parsed_url.path:
            raise RegistryValidationError(f"entries[{index}].source_url must be HTTPS and pinned to source_commit")
        if not _DATE.fullmatch(entry["last_reviewed"]):
            raise RegistryValidationError(f"entries[{index}].last_reviewed must be an ISO calendar date")
        try:
            last_reviewed = date.fromisoformat(entry["last_reviewed"])
        except ValueError as exc:
            raise RegistryValidationError(f"entries[{index}].last_reviewed is not a real date") from exc
        if last_reviewed > today:
            raise RegistryValidationError(f"entries[{index}].last_reviewed cannot be in the future")
        try:
            identity = _canonical_identity(entry["network"], entry["address"])
        except RegistryValidationError as exc:
            raise RegistryValidationError(f"entries[{index}].{exc}") from exc
        if identity in seen:
            raise RegistryValidationError(f"entries[{index}] duplicates a network/address identity")
        seen.add(identity)

        item = dict(entry)
        item["address"] = identity[1]
        age_days = (today - last_reviewed).days
        item["review_age_days"] = age_days
        item["review_state"] = "stale" if age_days > stale_after_days else "current"
        reviewed_entries.append(item)

    return {
        "schema_version": document["schema_version"],
        "registry_version": document["registry_version"],
        "coverage": document["coverage"],
        "stale_after_days": stale_after_days,
        "entries": reviewed_entries,
        "stale_entry_count": sum(entry["review_state"] == "stale" for entry in reviewed_entries),
    }


def load_registry() -> dict:
    """Load and validate the committed registry; does not call a provider or database."""
    try:
        document = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryValidationError("Protocol registry file is unavailable or malformed") from exc
    return validate_registry_document(document)


def coverage_summary(registry: dict) -> dict:
    """Compare reviewed registry identities with the existing source label pack."""
    try:
        pack = json.loads(SOURCE_PACK_PATH.read_text(encoding="utf-8"))
        source_entries = pack["entries"]
        if not isinstance(source_entries, list):
            raise TypeError("entries is not an array")
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise RegistryValidationError("Existing DeFi source pack is malformed") from exc
    registered = {_canonical_identity(entry["network"], entry["address"]) for entry in registry["entries"]}
    pack_identities = set()
    unparseable_records = 0
    for row in source_entries:
        if not isinstance(row, dict) or not isinstance(row.get("network"), str) or not isinstance(row.get("address"), str):
            unparseable_records += 1
            continue
        try:
            pack_identities.add(_canonical_identity(row["network"], row["address"]))
        except RegistryValidationError:
            unparseable_records += 1
    not_registered = len(pack_identities - registered) + unparseable_records
    return {
        "source_pack": pack.get("pack", "unknown"),
        "source_pack_version": pack.get("version"),
        "source_pack_record_count": len(source_entries),
        "curated_registry_record_count": len(registry["entries"]),
        "source_pack_unparseable_record_count": unparseable_records,
        "source_pack_records_not_in_curated_registry": not_registered,
    }


@router.get("/protocol-registry")
def get_protocol_registry(network: str | None = Query(default=None, pattern=r"^[a-z0-9-]{2,40}$")):
    """Return source-backed protocol records and an explicit coverage/freshness summary."""
    try:
        registry = load_registry()
        coverage = coverage_summary(registry)
    except RegistryValidationError as exc:
        # Do not return malformed or stale-as-current data as a successful registry.
        raise HTTPException(status_code=503, detail="Protocol registry metadata is unavailable") from exc

    entries = registry["entries"]
    if network is not None:
        try:
            get_adapter(network, include_disabled=True)
        except UnknownNetwork as exc:
            raise HTTPException(status_code=422, detail="Unsupported network") from exc
        entries = [entry for entry in entries if entry["network"] == network]

    return {
        **{key: value for key, value in registry.items() if key != "entries"},
        "network_filter": network,
        "entries": entries,
        "coverage_summary": coverage,
    }
