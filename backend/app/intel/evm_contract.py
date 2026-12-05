"""Read-only EVM contract identity and proxy evidence.

This module reports observable bytecode and standardized proxy storage slots.
It does not certify source code, ownership, safety, or maliciousness.
"""
import hashlib
import re

from app.chains.base import NotSupported
from app.chains.registry import get_adapter

EIP1967_IMPLEMENTATION_SLOT = "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc"
EIP1967_ADMIN_SLOT = "0xb53127684a568b3173ae13b9f8a6016e243e63b6e8ee1178d6a717850b5d6103"
EIP1967_BEACON_SLOT = "0xa3f0ad74e5423aebfd80d3ef4346578335a9a72aeaee59ff6cb3582b35133d50"
CLONE_PATTERN = re.compile(
    r"^363d3d373d3d3d363d73([0-9a-f]{40})5af43d82803e903d91602b57fd5bf3$",
    re.IGNORECASE,
)


def _slot_address(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", value):
        return None
    address = value[-40:].lower()
    return None if address == "0" * 40 else "0x" + address


def _uint(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", value):
        return None
    return int(value, 16)


def _safe_abi_string(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", value):
        return None
    try:
        from app.chains.evm import _abi_string
        return _abi_string(value)
    except (ValueError, UnicodeError):
        return None


async def _optional_call(adapter, to, data):
    try:
        return await adapter.rpc("eth_call", [{"to": to, "data": data}, "latest"])
    except Exception:
        return None


async def inspect_contract(network: str, address: str) -> dict:
    adapter = get_adapter(network)
    if getattr(adapter, "family", None) != "EVM" or not hasattr(adapter, "rpc"):
        raise NotSupported("Contract intelligence is available only for EVM networks")
    contract = adapter.validate(address).lower()
    code = await adapter.rpc("eth_getCode", [contract, "latest"])
    if not isinstance(code, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", code):
        raise ValueError("Provider returned malformed contract bytecode")
    bytecode = bytes.fromhex(code[2:])
    if not bytecode:
        return {
            "network": network, "address": contract, "is_contract": False,
            "code_bytes": 0, "code_sha256": None, "proxy": {"detected": False, "kind": None},
            "metadata": {"name": None, "symbol": None, "decimals": None, "total_supply_raw": None},
            "limitations": ["No runtime bytecode was returned at the latest block; this address is not identified as a deployed contract."],
            **adapter.provenance(adapter.rpc_url),
        }

    impl_slot = await adapter.rpc("eth_getStorageAt", [contract, EIP1967_IMPLEMENTATION_SLOT, "latest"])
    admin_slot = await adapter.rpc("eth_getStorageAt", [contract, EIP1967_ADMIN_SLOT, "latest"])
    beacon_slot = await adapter.rpc("eth_getStorageAt", [contract, EIP1967_BEACON_SLOT, "latest"])
    implementation = _slot_address(impl_slot)
    admin = _slot_address(admin_slot)
    beacon = _slot_address(beacon_slot)
    proxy_kind = None
    if implementation:
        proxy_kind = "EIP-1967 implementation slot"
    elif beacon:
        proxy_kind = "EIP-1967 beacon slot"
    clone = CLONE_PATTERN.fullmatch(code[2:].lower())
    if clone and not implementation and not beacon:
        implementation = "0x" + clone.group(1).lower()
        proxy_kind = "EIP-1167 minimal proxy"

    implementation_code_bytes = None
    implementation_code_sha256 = None
    if implementation:
        impl_code = await adapter.rpc("eth_getCode", [implementation, "latest"])
        if isinstance(impl_code, str) and re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", impl_code):
            impl_bytes = bytes.fromhex(impl_code[2:])
            implementation_code_bytes = len(impl_bytes)
            implementation_code_sha256 = hashlib.sha256(impl_bytes).hexdigest() if impl_bytes else None

    if beacon and not implementation:
        result = await _optional_call(adapter, beacon, "0x5c60da1b")
        if isinstance(result, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", result):
            beacon_impl = _slot_address(result)
            if beacon_impl:
                implementation = beacon_impl
                impl_code = await adapter.rpc("eth_getCode", [implementation, "latest"])
                if isinstance(impl_code, str) and re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", impl_code):
                    impl_bytes = bytes.fromhex(impl_code[2:])
                    implementation_code_bytes = len(impl_bytes)
                    implementation_code_sha256 = hashlib.sha256(impl_bytes).hexdigest() if impl_bytes else None

    name_raw = await _optional_call(adapter, contract, "0x06fdde03")
    symbol_raw = await _optional_call(adapter, contract, "0x95d89b41")
    decimals_raw = await _optional_call(adapter, contract, "0x313ce567")
    supply_raw = await _optional_call(adapter, contract, "0x18160ddd")
    name = _safe_abi_string(name_raw)
    symbol = _safe_abi_string(symbol_raw)
    decimals = _uint(decimals_raw)
    if decimals is not None and decimals > 255:
        decimals = None
    total_supply = _uint(supply_raw)

    return {
        "network": network, "address": contract, "is_contract": True,
        "code_bytes": len(bytecode), "code_sha256": hashlib.sha256(bytecode).hexdigest(),
        "proxy": {
            "detected": bool(proxy_kind), "kind": proxy_kind,
            "implementation": implementation, "admin": admin, "beacon": beacon,
            "implementation_code_bytes": implementation_code_bytes,
            "implementation_code_sha256": implementation_code_sha256,
            "slot_reads": {
                "implementation": "available" if isinstance(impl_slot, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", impl_slot) else "unavailable",
                "admin": "available" if isinstance(admin_slot, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", admin_slot) else "unavailable",
                "beacon": "available" if isinstance(beacon_slot, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", beacon_slot) else "unavailable",
            },
        },
        "metadata": {"name": name, "symbol": symbol, "decimals": decimals,
                     "total_supply_raw": str(total_supply) if total_supply is not None else None},
        "metadata_note": "Metadata and proxy values are optional provider call/storage responses, not independent verification.",
        "limitations": [
            "Bytecode hashes are SHA-256 fingerprints for comparison, not source-code verification or a security audit.",
            "Proxy detection checks EIP-1967 implementation/admin/beacon slots and the canonical EIP-1167 minimal-proxy runtime pattern; other proxy designs may be missed.",
            "Token metadata calls are untrusted contract responses. Symbols and names can be spoofed; total supply is raw units and is not a valuation.",
            "A proxy implementation can change over time. This result reflects latest-state RPC reads, not historical state at a transaction block.",
        ],
        **adapter.provenance(adapter.rpc_url),
    }
