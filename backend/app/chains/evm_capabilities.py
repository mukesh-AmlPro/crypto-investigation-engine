"""Advanced EVM provider capability probes (Phase B A09).

Records, per configured EVM network, which read-only capabilities the configured RPC providers actually serve:
contract code, storage, address-scoped logs, eth_call, gas estimation, historical (archive) state, and the debug
call/transaction tracers. Every probe is read-only, bounded, and validates the response shape and size; nothing is
signed or sent. A probe result never changes a network's LIVE/PARTIAL status, and "not supported" or "no archive
state" is reported as such rather than hidden.

Result values:
  ok                    the provider answered with a well-formed result
  malformed response    an answer arrived but its shape is wrong for the method
  oversized response    an answer arrived but exceeds the size bound for the probe
  not supported         the provider refused the method (disabled namespace, unknown method or tracer)
  no archive state      the provider cannot serve state at an older block (pruned node)
  needs key             the provider requires credentials
  rate limited          the provider rate-limited the probe
  unavailable           no answer (transport error, outage); nothing is claimed
  not tested (...)      a prerequisite (block reference, sample transaction) was missing
"""
import json

from app.chains.base import ChainError, NotConfigured, NotSupported, RateLimited, now_iso

METHODOLOGY = "evm-capabilities-0.1"
ARCHIVE_DEPTH = 100_000          # blocks behind the tip used for the historical-state probe
MAX_RESULT_BYTES = 2_000_000     # tracer results larger than this are reported, not parsed further
UNSUPPORTED = ("method not found", "method is not available", "unsupported method", "does not exist",
               "not supported", "tracing is disabled", "debug namespace", "trace api is disabled",
               "unknown tracer", "tracer not found", "method not allowed", "not whitelisted")
NO_ARCHIVE = ("missing trie node", "header not found", "state not available", "historical state",
              "state is not available", "pruned", "not archive", "unknown block", "state histories haven't been fully indexed")
CAPABILITIES = ("contract_code", "storage_read", "address_logs", "eth_call", "gas_estimate", "archive_state",
                "debug_trace_call", "debug_trace_transaction")
TRACE_OPTIONS = {"tracer": "callTracer", "tracerConfig": {"onlyTopCall": True}}


def is_hex(value, exact_bytes: int | None = None, quantity: bool = False) -> bool:
    if not isinstance(value, str) or not value.startswith("0x"):
        return False
    digits = value[2:]
    if quantity:
        return 0 < len(digits) <= 64 and all(c in "0123456789abcdefABCDEF" for c in digits)
    if len(digits) % 2 or not all(c in "0123456789abcdefABCDEF" for c in digits):
        return False
    return exact_bytes is None or len(digits) == exact_bytes * 2


def is_call_frame(value) -> bool:
    return isinstance(value, dict) and isinstance(value.get("type"), str) and "from" in value


def classify_error(exc: Exception) -> str:
    message = str(exc).lower()
    if isinstance(exc, RateLimited):
        return "rate limited"
    if isinstance(exc, NotConfigured):
        return "needs key"
    if isinstance(exc, NotSupported) or any(marker in message for marker in UNSUPPORTED):
        return "not supported"
    return "unavailable"


def _size(value) -> int:
    try:
        return len(json.dumps(value, separators=(",", ":")))
    except (TypeError, ValueError):
        return MAX_RESULT_BYTES + 1


async def probe(adapter, method: str, params: list, valid, *, archive: bool = False) -> str:
    try:
        result = await adapter.rpc(method, params, cache=False)
    except ChainError as exc:
        if archive and any(marker in str(exc).lower() for marker in NO_ARCHIVE):
            return "no archive state"
        return classify_error(exc)
    except Exception:  # noqa: BLE001 - a probe must never break the matrix
        return "unavailable"
    if _size(result) > MAX_RESULT_BYTES:
        return "oversized response"
    return "ok" if valid(result) else "malformed response"


async def evm_capabilities(adapter, sample: str) -> dict:
    """Run every capability probe against one adapter. ``sample`` is a known contract or account address."""
    checks: dict[str, str] = {}
    try:
        tip = await adapter.rpc("eth_blockNumber", [], cache=False)
        tip_number = int(tip, 16) if is_hex(tip, quantity=True) else None
    except Exception:  # noqa: BLE001
        tip_number = None
    if tip_number is None:
        checks = {name: "not tested (no block reference)" for name in CAPABILITIES}
        return _result(adapter, checks, None)
    tag = hex(tip_number)
    call = {"to": sample, "data": "0x"}
    checks["contract_code"] = await probe(adapter, "eth_getCode", [sample, tag], is_hex)
    checks["storage_read"] = await probe(adapter, "eth_getStorageAt", [sample, "0x0", tag], lambda r: is_hex(r, 32))
    checks["address_logs"] = await probe(adapter, "eth_getLogs",
                                         [{"fromBlock": tag, "toBlock": tag, "address": sample}],
                                         lambda r: isinstance(r, list))
    checks["eth_call"] = await probe(adapter, "eth_call", [call, tag], is_hex)
    checks["gas_estimate"] = await probe(adapter, "eth_estimateGas", [{**call, "from": sample}, tag],
                                         lambda r: is_hex(r, quantity=True))
    old = hex(max(tip_number - ARCHIVE_DEPTH, 1))
    checks["archive_state"] = await probe(adapter, "eth_getBalance", [sample, old],
                                          lambda r: is_hex(r, quantity=True), archive=True)
    checks["debug_trace_call"] = await probe(adapter, "debug_traceCall", [{**call, "from": sample}, tag, TRACE_OPTIONS],
                                             is_call_frame)
    try:
        block = await adapter.rpc("eth_getBlockByNumber", [tag, False], cache=False)
        txs = block.get("transactions") if isinstance(block, dict) else None
        tx_hash = txs[0] if isinstance(txs, list) and txs and is_hex(txs[0], 32) else None
    except Exception:  # noqa: BLE001
        tx_hash = None
    checks["debug_trace_transaction"] = (
        await probe(adapter, "debug_traceTransaction", [tx_hash, TRACE_OPTIONS], is_call_frame) if tx_hash
        else "not tested (no transaction in the latest block)")
    return _result(adapter, checks, tip_number)


def _result(adapter, checks: dict, tip: int | None) -> dict:
    provenance = adapter.rpc_provenance() if callable(getattr(adapter, "rpc_provenance", None)) else {}
    return {"network": adapter.id, "methodology": METHODOLOGY, "checked_at": now_iso(), "latest_block": tip,
            "archive_depth_blocks": ARCHIVE_DEPTH, "checks": checks,
            "rpc_endpoints": provenance.get("rpc_endpoints"), "rpc_fallbacks": provenance.get("rpc_fallbacks"),
            "note": ("Results describe the configured providers at check time, after endpoint failover. They do not "
                     "change the network's status and say nothing about providers that were not reached.")}
