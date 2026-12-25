"""Stablecoin issuer freeze status (read-only).

Tether (USDT) and Circle (USDC) can block an address in their token contracts. The status is public
on-chain state, so it is read straight from the contracts with a read-only call:

* Ethereum USDT: isBlackListed(address)  (TetherToken)
* Ethereum USDC: isBlacklisted(address)  (FiatTokenV2)
* TRON USDT:     isBlackListed(address)  via the node's triggerconstantcontract

Nothing is signed or broadcast. A failed read is reported as unknown, never as "not frozen".
"""
from __future__ import annotations

import re

from app.chains.abi import keccak256
from app.chains.base import ChainError
from app.chains.registry import get_adapter
from app.chains.validation import b58decode

EVM_ADDR = re.compile(r"^0x[0-9a-fA-F]{40}$")
TRON_ADDR = re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$")

from app.intel.asset_registry import issuer_asset_records

# Each contract was asked on its network on 2026-12-25 and answered this function with a yes or no. Circle's contracts share one function.
_FREEZE_METHODS = {
    ("ethereum", "USDT"): "isBlackListed(address)", ("tron", "USDT"): "isBlackListed(address)",
    ("avalanche-c", "USDT"): "isBlocked(address)", ("celo", "USDT"): "isBlocked(address)",
    **{(network, "USDC"): "isBlacklisted(address)" for network in ("ethereum", "arbitrum-one", "avalanche-c", "optimism", "polygon", "celo", "ink", "sonic", "unichain", "worldchain", "zksync-era")},
    **{(network, "EURC"): "isBlacklisted(address)" for network in ("ethereum", "avalanche-c", "ink", "worldchain")},
}
_ASSETS_BY_NETWORK_AND_SYMBOL = {
    (asset["network"], asset["symbol"]): asset for asset in issuer_asset_records()
}
CONTRACTS = {}
for (_network, _symbol), _method in _FREEZE_METHODS.items():
    _asset = _ASSETS_BY_NETWORK_AND_SYMBOL.get((_network, _symbol))
    if _asset:
        CONTRACTS.setdefault(_network, []).append({
            "token": _symbol,
            "issuer": _asset["issuer"],
            "contract": _asset["identifier"],
            "function": _method,
        })

NOTE = ("Issuer freeze status is read from the token contract. A frozen address cannot send that token; "
        "incoming transfers can still arrive and become stuck. Only the issuer can remove a freeze.")


NOT_HERE = "Issuer freeze status can be read on: " + ", ".join(sorted(CONTRACTS)) + "."


def supported(network: str) -> bool:
    return network in CONTRACTS


def selector(signature: str) -> str:
    return keccak256(signature.encode())[:4].hex()


def word_for_evm(address: str) -> str:
    return address.lower()[2:].rjust(64, "0")


def word_for_tron(address: str) -> str:
    raw = b58decode(address)
    if len(raw) != 25 or raw[0] != 0x41:
        raise ValueError("Not a TRON base58 address")
    return raw[1:21].hex().rjust(64, "0")


def parse_bool(word: str | None) -> bool | None:
    """ABI bool: a 32-byte word that is 0 or 1. Anything else is treated as unknown."""
    if not isinstance(word, str):
        return None
    w = word[2:] if word.startswith("0x") else word
    if len(w) != 64 or not re.fullmatch(r"[0-9a-fA-F]{64}", w):
        return None
    value = int(w, 16)
    return {0: False, 1: True}.get(value)


async def _read_evm(adapter, item: dict, address: str) -> bool | None:
    data = "0x" + selector(item["function"]) + word_for_evm(address)
    out = await adapter.rpc("eth_call", [{"to": item["contract"], "data": data}, "latest"], cache=False)
    return parse_bool(out)


async def _read_tron(adapter, item: dict, address: str) -> bool | None:
    body = {"owner_address": address, "contract_address": item["contract"], "function_selector": item["function"],
            "parameter": word_for_tron(address), "visible": True}
    out = await adapter.request("POST", f"{adapter.base_url}/wallet/triggerconstantcontract", json=body, cache=False)
    if not isinstance(out, dict) or not (out.get("result") or {}).get("result"):
        return None
    results = out.get("constant_result") or []
    return parse_bool(results[0]) if results else None


async def freeze_status(network: str, address: str, adapter=None) -> dict:
    if not supported(network):
        raise ValueError(NOT_HERE)
    address = (address or "").strip()
    if network == "tron":
        if not TRON_ADDR.fullmatch(address):
            raise ValueError("Enter a TRON address (starts with T)")
        word_for_tron(address)
    elif not EVM_ADDR.fullmatch(address):
        raise ValueError("Enter a 0x-prefixed 20-byte address")
    else:
        address = address.lower()
    adapter = adapter or get_adapter(network)
    reader = _read_tron if network == "tron" else _read_evm
    checks = []
    for item in CONTRACTS[network]:
        row = {"token": item["token"], "issuer": item["issuer"], "contract": item["contract"],
               "method": item["function"], "frozen": None}
        try:
            row["frozen"] = await reader(adapter, item, address)
            if row["frozen"] is None:
                row["error"] = "The node returned an unexpected result"
        except (ChainError, ValueError) as exc:
            row["error"] = str(exc)[:200] or "Read failed"
        checks.append(row)
    frozen = [c["token"] for c in checks if c["frozen"] is True]
    unknown = [c["token"] for c in checks if c["frozen"] is None]
    if frozen:
        summary = "Frozen by the issuer: " + ", ".join(frozen)
    elif unknown:
        summary = "Could not read: " + ", ".join(unknown)
    else:
        summary = "Not frozen by " + ", ".join(f"{c['issuer']} ({c['token']})" for c in checks)
    return {"network": network, "address": address, "frozen": bool(frozen), "frozen_tokens": frozen,
            "unknown_tokens": unknown, "summary": summary, "checks": checks, "note": NOTE,
            "source": adapter.source_name() if hasattr(adapter, "source_name") else network}
