"""Versioned, source-attributed chain asset and bridge metadata.

This registry records chain-specific identifiers. It does not infer that same-symbol
assets or bridge deployments on different chains are interchangeable or connected.
"""
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.chains.evm_config import EVM_CONFIG
from app.chains.registry import ALL_NETWORKS
from app.intel.evm_bridge import DISPATCH_ID_TOPIC, PROCESS_ID_TOPIC

router = APIRouter(prefix="/assets", tags=["Asset registry"])
_ASSETS_PATH = Path(__file__).with_name("asset_registry.json")
_BRIDGES_PATH = Path(__file__).with_name("label_packs") / "official_bridges.json"
_EVM_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")
_TRON_ADDRESS = re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$")
_BASE58_MINT = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
_HYPERLANE_DOC = "https://docs.hyperlane.xyz/docs/protocol/core/mailbox"
_HYPERLANE_REVIEWED = "2026-12-13"  # its own date: a newer asset list is no new review of this page
_ASSET_UNCERTAINTY = (
    "Issuer documentation names this chain-specific identifier; it does not establish current contract state, "
    "holder identity, transaction attribution, reserves, or equivalence with identifiers on other networks."
)
_BRIDGE_UNCERTAINTY = (
    "The cited registry documents a deployment label only. It does not prove that a transaction used this bridge, "
    "that another deployment is its counterparty, or that any particular value moved cross-chain."
)
_MESSAGE_UNCERTAINTY = (
    "Event signatures are not proof of a genuine protocol message because arbitrary contracts can emit matching topics. "
    "Correlate only with source-listed mailbox deployments and independent transaction evidence."
)


def _review_date(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _https_source(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme == "https" and bool(parts.hostname) and not parts.username and not parts.password


def _chain_identifier(network: str) -> tuple[str, int | None]:
    if network in EVM_CONFIG:
        return f"eip155:{EVM_CONFIG[network][2]}", EVM_CONFIG[network][2]
    if network == "solana":
        return "solana:mainnet-beta", None
    if network == "tron":
        return "tron:mainnet", None
    raise ValueError(f"Registry network is not configured: {network}")


def _load_assets() -> dict:
    data = json.loads(_ASSETS_PATH.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("schema_version") != 1
            or not _review_date(data.get("registry_version")) or not isinstance(data.get("assets"), list)):
        raise ValueError("Unsupported asset registry schema")
    disclaimers = data.get("disclaimers")
    if not isinstance(disclaimers, list) or any(not isinstance(note, str) or not note.strip() for note in disclaimers):
        raise ValueError("Asset registry disclaimers are malformed")
    records, seen = [], set()
    for row in data["assets"]:
        if not isinstance(row, dict):
            raise ValueError("Asset registry row must be an object")
        if any(not isinstance(row.get(field), str) or not row[field].strip()
               for field in ("symbol", "name", "issuer", "network", "identifier", "standard")):
            raise ValueError("Asset registry row is missing required text metadata")
        network, identifier, standard = row["network"], row["identifier"], row["standard"]
        if network not in ALL_NETWORKS or not isinstance(identifier, str):
            raise ValueError("Asset registry contains an unsupported network or identifier")
        if not _https_source(row.get("source_url")) or not _review_date(row.get("last_reviewed")):
            raise ValueError("Asset registry source metadata is incomplete")
        chain_id, numeric_chain_id = _chain_identifier(network)
        if standard == "ERC-20":
            if network not in EVM_CONFIG or not _EVM_ADDRESS.fullmatch(identifier):
                raise ValueError("Invalid EVM token identifier")
            canonical_identifier = identifier.lower()
        elif standard == "TRC-20":
            if network != "tron" or not _TRON_ADDRESS.fullmatch(identifier):
                raise ValueError("Invalid TRON token identifier")
            canonical_identifier = identifier
        elif standard == "SPL token mint":
            if network != "solana" or not _BASE58_MINT.fullmatch(identifier):
                raise ValueError("Invalid Solana token mint")
            canonical_identifier = identifier
        else:
            raise ValueError("Unsupported registry identifier standard")

        asset_id = f"{chain_id}/{standard.casefold().replace('-', '').replace(' ', '-')}/{canonical_identifier}"
        key = (network, canonical_identifier.casefold())
        if key in seen:
            raise ValueError("Duplicate chain-specific asset identifier")
        seen.add(key)
        records.append({
            "asset_id": asset_id,
            "symbol": row["symbol"],
            "name": row["name"],
            "issuer": row["issuer"],
            "network": network,
            "chain_identifier": chain_id,
            "chain_id": numeric_chain_id,
            "identifier": identifier,
            "standard": standard,
            "representation": "issuer_listed",
            "source_url": row["source_url"],
            "last_reviewed": row["last_reviewed"],
            "uncertainty": _ASSET_UNCERTAINTY,
        })
    return data, records


def _load_bridges() -> tuple[str, list[dict]]:
    pack = json.loads(_BRIDGES_PATH.read_text(encoding="utf-8"))
    if not isinstance(pack, dict):
        raise ValueError("Official bridge source pack is malformed")
    version = pack.get("version")
    entries = pack.get("entries")
    if (not _review_date(version) or not isinstance(entries, list)
            or not isinstance(pack.get("pack"), str) or not pack["pack"].strip()):
        raise ValueError("Official bridge source pack is malformed")
    records = []
    for row in entries:
        if not isinstance(row, dict):
            raise ValueError("Official bridge source row must be an object")
        if any(not isinstance(row.get(field), str) or not row[field].strip()
               for field in ("network", "address", "label", "source")):
            raise ValueError("Official bridge source row is missing required text metadata")
        if row.get("entity") is not None and not isinstance(row.get("entity"), str):
            raise ValueError("Official bridge source row has invalid entity metadata")
        network, address = row["network"], row["address"]
        if network not in EVM_CONFIG or not isinstance(address, str) or not _EVM_ADDRESS.fullmatch(address):
            raise ValueError("Official bridge source pack contains an invalid chain identifier")
        if not _https_source(row.get("source_url")):
            raise ValueError("Official bridge source pack contains an unsafe or missing source URL")
        chain_id = EVM_CONFIG[network][2]
        records.append({
            "bridge_deployment_id": f"eip155:{chain_id}/address:{address.lower()}",
            "source_pack": pack["pack"],
            "network": network,
            "chain_identifier": f"eip155:{chain_id}",
            "chain_id": chain_id,
            "address": address,
            "label": row["label"],
            "entity": row.get("entity"),
            "source": row["source"],
            "source_url": row["source_url"],
            "last_reviewed": version,
            "uncertainty": _BRIDGE_UNCERTAINTY,
        })
    return version, records


def issuer_asset_records() -> list[dict]:
    """Return validated, chain-specific issuer-listed asset records for internal consumers."""
    return _load_assets()[1]


def asset_identity(network: str, contract: str | None, symbol: str | None) -> dict:
    """Which asset a transfer is. ``key`` is set only when two networks may be compared through it."""
    symbol = str(symbol or "")[:40]
    if not contract:
        return {"key": None, "identity": f"{symbol}: native coin of the network"}
    records = issuer_asset_records()
    for r in records:
        if r["network"] == network and r["identifier"].lower() == str(contract).lower():
            return {"key": (r["issuer"], r["symbol"]), "identity": f"{r['symbol']} issued by {r['issuer']} (issuer-listed contract)"}
    base = symbol.upper().split(".")[0]
    issuer = next((r["issuer"] for r in records if r["symbol"] == base), None)
    listed_here = any(r["symbol"] == base and r["network"] == network for r in records)
    if issuer and (listed_here or "." in symbol):
        return {"key": None, "identity": f"{symbol}: not a contract {issuer} lists on this network. "
                                         f"A different asset from issuer-listed {base} (bridged or copied)."}
    return {"key": None, "identity": f"{symbol}: no issuer listing recorded for this contract; identity unknown"}


def registry_snapshot() -> dict:
    asset_data, assets = _load_assets()
    bridge_version, bridges = _load_bridges()
    return {
        "schema_version": asset_data["schema_version"],
        "registry_version": asset_data["registry_version"],
        "asset_count": len(assets),
        "assets": assets,
        "bridge_registry_version": bridge_version,
        "bridge_count": len(bridges),
        "bridges": bridges,
        "bridge_protocols": [{
            "protocol": "Hyperlane",
            "message_identifier_type": "bytes32",
            "identifier_event_field": "indexed messageId",
            "events": [
                {"name": "DispatchId", "topic0": DISPATCH_ID_TOPIC},
                {"name": "ProcessId", "topic0": PROCESS_ID_TOPIC},
            ],
            "source_url": _HYPERLANE_DOC,
            "last_reviewed": _HYPERLANE_REVIEWED,
            "uncertainty": _MESSAGE_UNCERTAINTY,
        }],
        "disclaimers": asset_data.get("disclaimers", []),
    }


@router.get("/registry")
def get_asset_registry(user=Depends(get_current_user)):
    """Read the curated source registry for stablecoin assets and bridge metadata."""
    try:
        return registry_snapshot()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=503, detail="Asset registry metadata is unavailable") from exc
