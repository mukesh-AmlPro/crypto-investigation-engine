"""Offline structural checks for declared chain adapter capabilities.

These checks inspect adapter classes only. They make no provider requests and do
not establish live data coverage, test execution status, or advanced capability
support.
"""
from functools import lru_cache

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
    """Return declaration-to-method contract rows without network requests."""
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
        contract_status = (
            "UNVERIFIED" if method_name is None
            else "PASS" if implemented
            else "FAIL"
        )
        rows.append({
            "capability": capability,
            "method": method_name,
            "status": contract_status,
            "implementation": f"{method.__module__}.{method.__qualname__}" if callable_method else None,
            "evidence_kind": "adapter_contract",
        })
    unknown = [cap for cap in capabilities if cap not in CAPABILITY_METHODS]
    mapped_failure = any(row["status"] == "FAIL" for row in rows)
    if getattr(adapter, "id", None) != network or mapped_failure:
        adapter_status = "FAIL"
    elif unknown:
        adapter_status = "PARTIAL"
    else:
        adapter_status = "PASS"
    return {
        "network": network,
        "adapter_id": getattr(adapter, "id", None),
        "family": getattr(adapter, "family", None),
        "default_enabled": network not in DEFAULT_DISABLED_NETWORKS,
        "declared_capabilities": capabilities,
        "capability_contracts": rows,
        "status": adapter_status,
        "unknown_capabilities": unknown,
    }


def build_matrix(networks=None) -> dict:
    """Check every registered network, including default-disabled adapters."""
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
    failures = [row["network"] for row in rows if row["status"] == "FAIL"]
    if duplicate_networks:
        failures.extend(duplicate_networks)
    if len(rows) != 40 or duplicate_networks or failures:
        matrix_status = "FAIL"
    elif any(row["status"] != "PASS" for row in rows):
        matrix_status = "PARTIAL"
    else:
        matrix_status = "PASS"
    return {
        "schema_version": 1,
        "evidence_kind": "offline_adapter_declaration_contracts",
        "scope": "For every registered network, mapped declarations are checked against callable adapter methods; unmapped declarations remain UNVERIFIED. Non-validation mapped methods must override the generic ChainAdapter stub.",
        "limitations": [
            "PASS is adapter contract evidence only, not a live-provider or end-to-end capability result.",
            "Only declared capabilities are listed; undeclared or advanced UI capabilities remain unverified here.",
            "Live balance/history/transaction evidence is recorded separately by network_matrix.py.",
        ],
        "registered_network_count": len(rows),
        "expected_registered_network_count": 40,
        "duplicate_networks": duplicate_networks,
        "status": matrix_status,
        "failed_networks": sorted(set(failures)),
        "networks": rows,
    }


@lru_cache(maxsize=1)
def public_contract_matrix() -> dict:
    """Project structural contract findings into a bounded, secret-free API schema."""
    matrix = build_matrix()
    public_rows = []
    for row in matrix["networks"]:
        contracts = [
            {
                "capability": contract["capability"],
                "status": contract["status"],
                "evidence_kind": "adapter_contract",
            }
            for contract in row.get("capability_contracts", [])
        ]
        public_rows.append({
            "network": row["network"],
            "default_enabled": bool(row.get("default_enabled")),
            "declared_capabilities": list(row.get("declared_capabilities") or []),
            "adapter_contract_status": row.get("status", "FAIL"),
            "capability_contracts": contracts,
        })
    return {
        "schema_version": 1,
        "evidence_kind": "adapter_contract",
        "verification": "runtime_structural_inspection",
        "registered_network_count": matrix["registered_network_count"],
        "status": matrix["status"],
        "limitations": [
            "This endpoint inspects adapter declarations and callable overrides; it does not return CI test results.",
            "Contract status does not prove a provider is configured, reachable, complete, or accurate.",
            "Live health is reported separately and may be stale; advanced capabilities are not verified here.",
        ],
        "networks": public_rows,
    }
