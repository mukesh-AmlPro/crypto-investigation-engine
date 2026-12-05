"""Optional EVM execution tracing through a provider's Geth-compatible callTracer.

This is best-effort provider capability, not a consensus-level guarantee. It
returns bounded call metadata and value movements without exposing calldata.
"""
import re
from decimal import Decimal

from app.chains.base import NotSupported, SourceUnavailable, now_iso, scaled
from app.chains.evm import EVM_CONFIG, EVMChain

TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
MAX_DEPTH = 8
MAX_CALLS = 200


def _hex_int(value, field: str) -> int:
    if value in (None, ""):
        return 0
    try:
        return int(value, 16) if isinstance(value, str) and value.startswith("0x") else int(value)
    except (TypeError, ValueError) as exc:
        raise SourceUnavailable(f"Provider returned malformed {field} in execution trace") from exc


def _native_amount(value) -> str:
    return scaled(_hex_int(value, "call value"), 18) or "0"


def _method_id(input_data) -> str | None:
    if not isinstance(input_data, str) or not input_data.startswith("0x") or len(input_data) < 10:
        return None
    return input_data[:10].lower()


def normalize_call_trace(trace: dict, network: str, tx_hash: str, source: str,
                         max_depth: int = MAX_DEPTH, max_calls: int = MAX_CALLS) -> dict:
    """Flatten a callTracer tree with strict depth/node caps and no raw calldata."""
    if not isinstance(trace, dict):
        raise SourceUnavailable("Provider returned an invalid execution trace")
    calls: list[dict] = []
    internal_transfers: list[dict] = []
    truncated = False

    def visit(node: dict, parent_index: int | None, depth: int) -> None:
        nonlocal truncated
        if len(calls) >= max_calls:
            truncated = True
            return
        if depth > max_depth:
            truncated = True
            return
        if not isinstance(node, dict):
            return

        value = _native_amount(node.get("value"))
        index = len(calls)
        children = node.get("calls") if isinstance(node.get("calls"), list) else []
        item = {
            "index": index,
            "parent_index": parent_index,
            "depth": depth,
            "type": str(node.get("type") or "CALL").upper()[:24],
            "from": node.get("from"),
            "to": node.get("to"),
            "value_native": value,
            "gas": _hex_int(node.get("gas"), "gas"),
            "gas_used": _hex_int(node.get("gasUsed"), "gas used"),
            "method_id": _method_id(node.get("input")),
            "error": str(node.get("error"))[:160] if node.get("error") else None,
            "revert_reason": str(node.get("revertReason"))[:240] if node.get("revertReason") else None,
            "has_children": bool(children),
        }
        calls.append(item)
        if depth > 0 and Decimal(value) > 0 and item["from"] and item["to"]:
            internal_transfers.append({
                "call_index": index,
                "from_address": item["from"],
                "to_address": item["to"],
                "amount": value,
                "asset": "native",
                "type": item["type"],
                "method_id": item["method_id"],
            })

        for child in children:
            if len(calls) >= max_calls or depth >= max_depth:
                if children:
                    truncated = True
                break
            visit(child, index, depth + 1)

    visit(trace, None, 0)
    return {
        "network": network,
        "tx_hash": tx_hash,
        "available": True,
        "trace_type": "geth_callTracer",
        "calls": calls,
        "call_count": len(calls),
        "internal_transfers": internal_transfers,
        "internal_transfer_count": len(internal_transfers),
        # Frame gasUsed values are ranked individually; do not sum them because
        # callTracer frame values can include nested child execution.
        "gas_profile": [
            {
                "index": item["index"],
                "parent_index": item["parent_index"],
                "depth": item["depth"],
                "type": item["type"],
                "to": item["to"],
                "method_id": item["method_id"],
                "gas_used": item["gas_used"],
                "gas_limit": item["gas"],
                "error": item["error"],
            }
            for item in sorted(calls, key=lambda row: row["gas_used"], reverse=True)[:10]
        ],
        "gas_profile_note": "Top frames ranked by provider-reported gasUsed. Parent and child values may overlap; do not sum frame values. Receipt-level transaction gas is reported separately when available.",
        "truncated": truncated,
        "limits": {"max_depth": max_depth, "max_calls": max_calls},
        "source": source,
        "retrieved_at": now_iso(),
        "limitations": [
            "Trace availability and completeness depend on the configured RPC provider.",
            "Only native-value movements represented in the callTracer tree are listed here.",
            "Token movements remain receipt-log evidence and are not duplicated in internal_transfers.",
            "A call trace is execution evidence, not proof of beneficial ownership or wrongdoing.",
        ],
    }


async def trace_evm_execution(network: str, tx_hash: str) -> dict:
    if network not in EVM_CONFIG:
        raise NotSupported("Execution call tracing is currently available only for EVM networks")
    if not isinstance(tx_hash, str) or not TX_HASH_RE.fullmatch(tx_hash):
        raise ValueError("Transaction hash must be a 32-byte 0x-prefixed EVM hash")

    adapter = EVMChain(network)
    try:
        trace = await adapter.rpc(
            "debug_traceTransaction",
            [tx_hash.lower(), {"tracer": "callTracer", "tracerConfig": {"onlyTopCall": False}}],
            cache=False,
        )
    except SourceUnavailable as exc:
        message = str(exc).lower()
        unsupported_markers = (
            "method not found", "method is not available", "unsupported method",
            "does not exist", "not supported", "tracing is disabled", "debug namespace",
            "trace api is disabled",
        )
        if any(marker in message for marker in unsupported_markers):
            raise NotSupported(
                f"{adapter.name} RPC provider does not expose debug_traceTransaction callTracer"
            ) from exc
        raise
    if trace is None:
        raise SourceUnavailable("RPC provider returned no execution trace")
    result = normalize_call_trace(trace, network, tx_hash.lower(), adapter.source_name())
    try:
        receipt = await adapter.rpc("eth_getTransactionReceipt", [tx_hash.lower()], cache=False)
    except SourceUnavailable:
        receipt = None
    if isinstance(receipt, dict) and receipt.get("gasUsed") is not None:
        gas_used = _hex_int(receipt.get("gasUsed"), "receipt gas used")
        result["receipt_gas_used"] = gas_used
        effective_price = receipt.get("effectiveGasPrice")
        if effective_price is not None:
            price_wei = _hex_int(effective_price, "effective gas price")
            result["effective_gas_price_wei"] = str(price_wei)
            result["transaction_fee_native"] = scaled(gas_used * price_wei, 18)
            result["fee_calculation"] = "receipt.gasUsed × receipt.effectiveGasPrice"
        else:
            result["transaction_fee_native"] = None
            result["fee_calculation"] = "Effective gas price not supplied by receipt"
    else:
        result["receipt_gas_used"] = None
        result["effective_gas_price_wei"] = None
        result["transaction_fee_native"] = None
        result["fee_calculation"] = "Transaction receipt gas fields unavailable"
    return result



async def trace_evm_call(adapter: EVMChain, call: dict, block_tag: str, tx_hash: str) -> dict:
    """Best-effort bounded debug_traceCall for a read-only simulation envelope."""
    try:
        trace = await adapter.rpc(
            "debug_traceCall",
            [call, block_tag, {"tracer": "callTracer", "tracerConfig": {"onlyTopCall": False}}],
            cache=False,
        )
    except SourceUnavailable as exc:
        message = str(exc).lower()
        unsupported_markers = (
            "method not found", "method is not available", "unsupported method",
            "does not exist", "not supported", "tracing is disabled", "debug namespace",
            "trace api is disabled",
        )
        if any(marker in message for marker in unsupported_markers):
            return {
                "available": False, "status": "unsupported",
                "reason": "Configured RPC provider does not expose debug_traceCall callTracer.",
            }
        return {
            "available": False, "status": "unavailable",
            "reason": "Configured RPC provider could not return a call trace.",
        }
    if not isinstance(trace, dict):
        return {
            "available": False, "status": "unavailable",
            "reason": "Configured RPC provider returned no valid call trace.",
        }
    try:
        result = normalize_call_trace(trace, adapter.id, tx_hash.lower(), adapter.source_name())
    except SourceUnavailable:
        return {
            "available": False, "status": "unavailable",
            "reason": "Configured RPC provider returned a malformed call trace.",
        }
    result["status"] = "available"
    return result
