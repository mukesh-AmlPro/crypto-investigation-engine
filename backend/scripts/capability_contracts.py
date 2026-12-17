"""Generate machine-readable, offline adapter capability contract evidence.

This validates declarations against callable adapter implementations only. It
does not claim live-provider availability or functional coverage for every
capability.
"""
import argparse
import json
from pathlib import Path

from app.chains.base import ChainAdapter
from app.chains.registry import ALL_NETWORKS, DEFAULT_DISABLED, get_adapter

CAPABILITY_METHODS = {
    "validate": "validate",
    "balance": "balance",
    "history": "history",
    "transaction": "transaction",
    "block": "block",
}
DEFAULT_DISABLED_NETWORKS = {
    value.strip().lower() for value in DEFAULT_DISABLED.split(",") if value.strip()
}


def inspect_adapter(network: str, adapter) -> dict:
    """Return declaration contract rows without performing network requests."""
    capabilities = list(getattr(adapter, "capabilities", ()) or ())
    rows = []
    for capability in capabilities:
        method_name = CAPABILITY_METHODS.get(capability)
        method = getattr(type(adapter), method_name, None) if method_name else None
        callable_method = callable(method)
        base_method = getattr(ChainAdapter, method_name, None) if method_name else None
        implemented = callable_method and (
            capability == "validate" or method is not base_method
        )
        status = "PASS" if implemented else "FAIL"
        rows.append({
            "capability": capability,
            "method": method_name,
            "status": status,
            "implementation": f"{method.__module__}.{method.__qualname__}" if callable_method else None,
            "evidence_kind": "adapter_contract",
        })
    unknown = [cap for cap in capabilities if cap not in CAPABILITY_METHODS]
    return {
        "network": network,
        "adapter_id": getattr(adapter, "id", None),
        "family": getattr(adapter, "family", None),
        "default_enabled": network not in DEFAULT_DISABLED_NETWORKS,
        "declared_capabilities": capabilities,
        "capability_contracts": rows,
        "status": "PASS" if (
            getattr(adapter, "id", None) == network
            and not unknown
            and all(row["status"] == "PASS" for row in rows)
        ) else "FAIL",
        "unknown_capabilities": unknown,
    }


def build_matrix(networks=None) -> dict:
    """Check every registry network, including default-disabled adapters."""
    selected = list(ALL_NETWORKS if networks is None else networks)
    rows = []
    for network in selected:
        try:
            adapter = get_adapter(network, include_disabled=True)
            rows.append(inspect_adapter(network, adapter))
        except Exception as exc:
            rows.append({
                "network": network,
                "default_enabled": network not in DEFAULT_DISABLED_NETWORKS,
                "declared_capabilities": [],
                "capability_contracts": [],
                "status": "FAIL",
                "error_type": type(exc).__name__,
            })
    names = [row["network"] for row in rows]
    duplicate_networks = sorted({name for name in names if names.count(name) > 1})
    failures = [row["network"] for row in rows if row["status"] != "PASS"]
    if duplicate_networks:
        failures.extend(duplicate_networks)
    return {
        "schema_version": 1,
        "evidence_kind": "offline_adapter_declaration_contracts",
        "scope": "For every registered network, declared capabilities map to a callable adapter method; non-validation methods must override the generic ChainAdapter stub.",
        "limitations": [
            "PASS is adapter contract evidence only, not a live-provider or end-to-end capability result.",
            "Only declared capabilities are listed; undeclared or advanced UI capabilities remain unverified here.",
            "Live balance/history/transaction evidence is recorded separately by network_matrix.py.",
        ],
        "registered_network_count": len(rows),
        "expected_registered_network_count": 40,
        "duplicate_networks": duplicate_networks,
        "status": "PASS" if len(rows) == 40 and not failures else "FAIL",
        "failed_networks": sorted(set(failures)),
        "networks": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    matrix = build_matrix()
    args.output.write_text(json.dumps(matrix, indent=2) + "\n", encoding="utf-8")
    print(
        f"ADAPTER CONTRACT MATRIX {matrix['status']}: "
        f"{matrix['registered_network_count']} registered networks; "
        f"{len(matrix['failed_networks'])} failed"
    )
    return 0 if matrix["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
