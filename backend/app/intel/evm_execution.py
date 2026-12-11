"""Optional EVM execution forensics through a provider's Geth-compatible debug tracers (issue #137).

This is best-effort provider capability, not a consensus-level guarantee. It returns bounded call metadata,
value movements, per-call event logs, revert context and (where the provider supports prestateTracer diff
mode) native balance changes, without exposing calldata or storage values. Every capability is declared per
network; anything a provider cannot answer is reported as a typed not-supported state, never guessed.
Read-only simulation (Phase B A10, owner-approved 2026-12-10) evaluates a proposed call against current or a given
block's state with eth_call / eth_estimateGas / debug_traceCall. Nothing is signed or broadcast, and a simulated result
is always labelled as a prediction, never as executed history.
"""
import re
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.chains.base import ChainError, NotSupported, SourceUnavailable, now_iso, scaled
from app.chains.evm import EVM_CONFIG, EVMChain
from app.chains.registry import ORDER

TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
MAX_DEPTH = 8
MAX_CALLS = 200
MAX_LOGS = 500
MAX_ACCOUNTS = 200
MAX_STORAGE_SLOTS = 500
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ERROR_SELECTOR, PANIC_SELECTOR = "0x08c379a0", "0x4e487b71"
PANIC_CODES = {0x01: "assertion failed", 0x11: "arithmetic overflow or underflow", 0x12: "division or modulo by zero",
               0x21: "invalid enum value", 0x22: "invalid storage byte array", 0x31: "pop on empty array",
               0x32: "array index out of bounds", 0x41: "out of memory", 0x51: "call to an uninitialised function"}
UNSUPPORTED_MARKERS = ("method not found", "method is not available", "unsupported method", "does not exist",
                       "not supported", "tracing is disabled", "debug namespace", "trace api is disabled",
                       "unknown tracer", "tracer not found")

router = APIRouter(prefix="/intel/execution", tags=["Execution forensics"])


def _hex_int(value, field: str) -> int:
    if value in (None, ""):
        return 0
    try:
        return int(value, 16) if isinstance(value, str) and value.startswith("0x") else int(value)
    except (TypeError, ValueError) as exc:
        raise SourceUnavailable(f"Provider returned malformed {field} in execution trace") from exc

def _optional_hex_int(value, field: str) -> int | None:
    """Keep absent provider values unknown instead of presenting them as zero."""
    return None if value in (None, "") else _hex_int(value, field)


def _native_amount(value) -> str:
    return scaled(_hex_int(value, "call value"), 18) or "0"


def _method_id(input_data) -> str | None:
    if not isinstance(input_data, str) or not input_data.startswith("0x") or len(input_data) < 10:
        return None
    return input_data[:10].lower()


def decode_revert(output) -> str | None:
    """Decode the standard Solidity Error(string) and Panic(uint256) revert payloads; anything else is not guessed."""
    if not isinstance(output, str) or not output.startswith("0x") or len(output) < 10:
        return None
    selector, body = output[:10].lower(), output[10:]
    try:
        if selector == ERROR_SELECTOR and len(body) >= 128:
            length = int(body[64:128], 16)
            if length > 1024 or len(body) < 128 + length * 2:
                return None
            return bytes.fromhex(body[128:128 + length * 2]).decode("utf-8", errors="replace")[:240]
        if selector == PANIC_SELECTOR and len(body) >= 64:
            code = int(body[:64], 16)
            return f"Panic 0x{code:02x}: {PANIC_CODES.get(code, 'unknown panic code')}"
    except ValueError:
        return None
    return None


def _addr(value) -> str | None:
    return value.lower() if isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]{40}", value) else None


def normalize_call_trace(trace: dict, network: str, tx_hash: str, source: str,
                         max_depth: int = MAX_DEPTH, max_calls: int = MAX_CALLS, max_logs: int = MAX_LOGS) -> dict:
    """Flatten a callTracer tree with strict depth/node/log caps and no raw calldata.

    Frames that errored, and every frame below them, are marked reverted: their value movements and logs did
    not take effect on chain, so they are reported separately and never as effective transfers.
    """
    if not isinstance(trace, dict):
        raise SourceUnavailable("Provider returned an invalid execution trace")
    calls: list[dict] = []
    internal_transfers: list[dict] = []
    token_transfers: list[dict] = []
    logs_out: list[dict] = []
    truncated, malformed, logs_truncated, provider_sent_logs = False, 0, False, False

    def visit(node, parent_index: int | None, depth: int, parent_reverted: bool) -> None:
        nonlocal truncated, malformed, logs_truncated, provider_sent_logs
        if len(calls) >= max_calls or depth > max_depth:
            truncated = True
            return
        if not isinstance(node, dict):
            malformed += 1
            return

        value = _native_amount(node.get("value"))
        index = len(calls)
        raw_children = node.get("calls")
        if raw_children is not None and not isinstance(raw_children, list):
            malformed += 1
        children = raw_children if isinstance(raw_children, list) else []
        failed = bool(node.get("error"))
        reverted = parent_reverted or failed
        reason = str(node.get("revertReason"))[:240] if node.get("revertReason") else (decode_revert(node.get("output")) if failed else None)
        item = {
            "index": index,
            "parent_index": parent_index,
            "depth": depth,
            "type": str(node.get("type") or "CALL").upper()[:24],
            "from": node.get("from"),
            "to": node.get("to"),
            "value_native": value,
            "gas": _optional_hex_int(node.get("gas"), "gas"),
            "gas_used": _optional_hex_int(node.get("gasUsed"), "gas used"),
            "method_id": _method_id(node.get("input")),
            "error": str(node.get("error"))[:160] if failed else None,
            "revert_reason": reason,
            "reverted": reverted,
            "has_children": bool(children),
            "log_count": 0,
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
                "reverted": reverted,
            })
        raw_logs = node.get("logs")
        provider_sent_logs = provider_sent_logs or raw_logs is not None
        if raw_logs is not None and not isinstance(raw_logs, list):
            malformed += 1
        for log in raw_logs if isinstance(raw_logs, list) else []:
            if len(logs_out) >= max_logs:
                logs_truncated = True
                break
            if not isinstance(log, dict) or not isinstance(log.get("topics", []), list):
                malformed += 1
                continue
            topics = [str(t).lower() for t in log.get("topics") or []]
            entry = {"call_index": index, "address": _addr(log.get("address")), "topic0": topics[0] if topics else None,
                     "topic_count": len(topics), "reverted": reverted}
            logs_out.append(entry)
            item["log_count"] += 1
            if len(topics) == 3 and topics[0] == TRANSFER_TOPIC and entry["address"]:
                try:
                    raw = int(log.get("data") or "0x0", 16)
                except (TypeError, ValueError):
                    malformed += 1
                    continue
                token_transfers.append({"call_index": index, "contract": entry["address"],
                                        "from_address": "0x" + topics[1][-40:], "to_address": "0x" + topics[2][-40:],
                                        "raw_amount": str(raw), "standard": "ERC-20 Transfer event (decimals not applied)",
                                        "reverted": reverted})

        for child in children:
            if len(calls) >= max_calls or depth >= max_depth:
                truncated = True
                break
            visit(child, index, depth + 1, reverted)

    visit(trace, None, 0, False)
    root_failed = bool(calls and calls[0]["error"])
    effective_internal = [t for t in internal_transfers if not t["reverted"]]
    has_logs = provider_sent_logs
    return {
        "network": network,
        "tx_hash": tx_hash,
        "available": True,
        "trace_type": "geth_callTracer",
        "status": "reverted" if root_failed else "success",
        "revert_reason": calls[0]["revert_reason"] if root_failed else None,
        "calls": calls,
        "call_count": len(calls),
        "reverted_call_count": sum(c["reverted"] for c in calls),
        "internal_transfers": effective_internal,
        "internal_transfer_count": len(effective_internal),
        # Rank provider-reported frame values; nested parent and child gas may overlap.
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
            for item in sorted(
                (row for row in calls if row["gas_used"] is not None),
                key=lambda row: row["gas_used"],
                reverse=True,
            )[:10]
        ],
        "gas_profile_note": (
            "Top frames ranked by provider-reported gasUsed. Parent and child frame values may overlap; "
            "do not sum them. Receipt-level transaction gas is reported separately when available."
        ),
        "reverted_internal_transfers": [t for t in internal_transfers if t["reverted"]],
        "token_transfers": [t for t in token_transfers if not t["reverted"]],
        "logs": logs_out,
        "log_correlation": "per-call logs from the provider (withLog)" if has_logs else
                           "not provided by this provider: logs are only available from the transaction receipt",
        "truncated": truncated or logs_truncated,
        "malformed_nodes": malformed,
        "limits": {"max_depth": max_depth, "max_calls": max_calls, "max_logs": max_logs},
        "source": source,
        "retrieved_at": now_iso(),
        "limitations": [
            "Trace availability and completeness depend on the configured RPC provider.",
            "Value movements and logs inside reverted frames did not take effect; they are listed separately "
            "(reverted_internal_transfers) or flagged reverted, never as effective transfers.",
            "Token amounts from Transfer events are raw integers: token decimals are not applied here.",
            "A call trace is execution evidence of an executed transaction, not a simulation, and not proof of "
            "beneficial ownership or wrongdoing.",
        ],
    }


def _unsupported(exc: Exception, adapter: EVMChain, method: str) -> NotSupported | None:
    if any(marker in str(exc).lower() for marker in UNSUPPORTED_MARKERS):
        return NotSupported(f"{adapter.name} RPC provider does not expose {method}")
    return None


def _check(network: str, tx_hash: str) -> None:
    if network not in EVM_CONFIG:
        raise NotSupported("Execution forensics is currently available only for EVM networks")
    if not isinstance(tx_hash, str) or not TX_HASH_RE.fullmatch(tx_hash):
        raise ValueError("Transaction hash must be a 32-byte 0x-prefixed EVM hash")


async def trace_evm_execution(network: str, tx_hash: str) -> dict:
    _check(network, tx_hash)
    adapter = EVMChain(network)
    try:
        trace = await adapter.rpc(
            "debug_traceTransaction",
            [tx_hash.lower(), {"tracer": "callTracer", "tracerConfig": {"onlyTopCall": False, "withLog": True}}],
            cache=False,
        )
    except SourceUnavailable as exc:
        refusal = _unsupported(exc, adapter, "debug_traceTransaction callTracer")
        if refusal:
            raise refusal from exc
        raise
    if trace is None:
        raise SourceUnavailable("RPC provider returned no execution trace")
    result = normalize_call_trace(trace, network, tx_hash.lower(), adapter.source_name())
    try:
        receipt = await adapter.rpc("eth_getTransactionReceipt", [tx_hash.lower()], cache=False)
    except ChainError as exc:
        receipt = None
        result["receipt_error"] = exc.code
    result["receipt_gas_used"] = None
    result["effective_gas_price_wei"] = None
    result["transaction_fee_native"] = None
    result["fee_asset"] = adapter.symbol
    result["fee_calculation"] = "Transaction receipt gas fields unavailable"
    if isinstance(receipt, dict):
        if receipt.get("gasUsed") in (None, ""):
            result["fee_calculation"] = "Receipt gasUsed not supplied"
        else:
            try:
                gas_used = _hex_int(receipt.get("gasUsed"), "receipt gas used")
                result["receipt_gas_used"] = gas_used
                effective_price = receipt.get("effectiveGasPrice")
                if effective_price in (None, ""):
                    result["fee_calculation"] = "Effective gas price not supplied by receipt"
                else:
                    price_wei = _hex_int(effective_price, "effective gas price")
                    result["effective_gas_price_wei"] = str(price_wei)
                    result["transaction_fee_native"] = scaled(gas_used * price_wei, 18)
                    result["fee_calculation"] = "receipt.gasUsed × receipt.effectiveGasPrice"
            except SourceUnavailable:
                result["receipt_gas_used"] = None
                result["effective_gas_price_wei"] = None
                result["transaction_fee_native"] = None
                result["fee_calculation"] = "Receipt gas fields were malformed"
    return result


def _storage_word(value, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,64}", value):
        raise SourceUnavailable(f"Provider returned malformed {field} in execution trace")
    return "0x" + format(int(value, 16), "064x")


def normalize_state_diff(diff: dict, network: str, tx_hash: str, source: str, max_accounts: int = MAX_ACCOUNTS,
                        max_storage_slots: int = MAX_STORAGE_SLOTS) -> dict:
    """Return bounded native-balance and storage-slot changes from prestateTracer diffMode.

    Geth omits a slot from pre when it is newly inserted and from post when cleared. In either case the
    omitted side is the EVM zero word. Values are raw public chain state; this view does not decode ABI meaning.
    """
    if not isinstance(diff, dict) or not isinstance(diff.get("pre"), dict) or not isinstance(diff.get("post"), dict):
        raise SourceUnavailable("Provider returned an invalid state diff")
    pre, post = diff["pre"], diff["post"]
    changes, malformed = [], 0
    accounts = sorted(set(pre) | set(post))
    account_limit = max(0, int(max_accounts))
    slot_limit = max(0, int(max_storage_slots))
    emitted_slots = 0
    slots_truncated = False
    for account in accounts[:account_limit]:
        address = _addr(account)
        a, b = pre.get(account) or {}, post.get(account) or {}
        if not address or not isinstance(a, dict) or not isinstance(b, dict):
            malformed += 1
            continue
        try:
            before = _hex_int(a.get("balance"), "balance") if "balance" in a else None
            # diffMode lists only changed fields in "post"; an account missing from "post" was deleted (self-destruct).
            destroyed = account in pre and account not in post
            after = 0 if destroyed else _hex_int(b.get("balance"), "balance") if "balance" in b else before
        except SourceUnavailable:
            malformed += 1
            continue
        before_storage, after_storage = a.get("storage", {}), b.get("storage", {})
        before_storage = {} if before_storage is None else before_storage
        after_storage = {} if after_storage is None else after_storage
        if not isinstance(before_storage, dict) or not isinstance(after_storage, dict):
            malformed += 1
            before_storage = before_storage if isinstance(before_storage, dict) else {}
            after_storage = after_storage if isinstance(after_storage, dict) else {}
        slots = set(before_storage) | set(after_storage)
        slot_changes = []
        for slot in sorted(slots, key=lambda value: str(value)):
            if not isinstance(slot, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", slot):
                malformed += 1
                continue
            try:
                old = _storage_word(before_storage.get(slot, "0x0"), "pre-storage value")
                new = _storage_word(after_storage.get(slot, "0x0"), "post-storage value")
            except SourceUnavailable:
                malformed += 1
                continue
            if old == new:
                continue
            if emitted_slots >= slot_limit:
                slots_truncated = True
                break
            change_type = "inserted" if old == "0x" + "0" * 64 else (
                "cleared" if new == "0x" + "0" * 64 else "updated")
            slot_changes.append({"slot": slot.lower(), "before": old, "after": new, "change": change_type})
            emitted_slots += 1
        delta = None if before is None or after is None else after - before
        changes.append({"address": address, "balance_before": scaled(before, 18) if before is not None else None,
                        "balance_after": scaled(after, 18) if after is not None else None,
                        "native_delta": (("-" if delta < 0 else "") + (scaled(abs(delta), 18) or "0")) if delta is not None else None,
                        "storage_slots_changed": len(slots), "storage_changes": slot_changes,
                        "code_changed": "code" in b and b.get("code") != a.get("code"),
                        "created": account not in pre, "destroyed": destroyed})
    truncated = len(accounts) > account_limit or slots_truncated
    return {"network": network, "tx_hash": tx_hash, "available": True, "trace_type": "geth_prestateTracer_diff",
            "state": "canonical (executed transaction), not simulated",
            "accounts": changes, "account_count": len(changes), "truncated": truncated,
            "malformed_accounts": malformed, "limits": {"max_accounts": account_limit,
                                                          "max_storage_slots": slot_limit},
            "storage_changes_count": emitted_slots, "storage_changes_truncated": slots_truncated,
            "source": source, "retrieved_at": now_iso(),
            "limitations": ["Native balance deltas include gas paid by the sender and fees received by the block producer.",
                            "Storage slots are raw 32-byte values; AMLPro does not infer ABI meaning or contract intent.",
                            "Storage additions and clears are inferred from Geth prestateTracer diffMode omission semantics.",
                            "Results are capped across the response; truncation means additional account or slot changes were omitted.",
                            "Availability depends on the RPC provider exposing prestateTracer with diffMode."]}


async def state_diff(network: str, tx_hash: str) -> dict:
    _check(network, tx_hash)
    adapter = EVMChain(network)
    try:
        diff = await adapter.rpc("debug_traceTransaction",
                                 [tx_hash.lower(), {"tracer": "prestateTracer", "tracerConfig": {"diffMode": True}}], cache=False)
    except SourceUnavailable as exc:
        refusal = _unsupported(exc, adapter, "debug_traceTransaction prestateTracer (diffMode)")
        if refusal:
            raise refusal from exc
        raise
    if diff is None:
        raise SourceUnavailable("RPC provider returned no state diff")
    return normalize_state_diff(diff, network, tx_hash.lower(), adapter.source_name())


# ------------------------------------------------------------------ capability matrix
CAPABILITY_KEYS = ("call_trace", "logs", "balance_changes", "state_diff", "simulation", "verified_source",
                   "storage_reads", "gas_detail")


def capabilities(network: str) -> dict:
    """Declared execution-forensics capabilities. 'provider_dependent' means the standard method exists but the
    configured RPC may refuse it; a refusal is answered with a typed not-supported state at request time."""
    if network not in ORDER:
        raise ValueError("Unknown network")
    if network not in EVM_CONFIG:
        reason = "Execution-level forensics is implemented only for EVM networks."
        return {"network": network, "family": "non-EVM",
                "capabilities": {k: {"status": "not_supported", "basis": reason} for k in CAPABILITY_KEYS}}
    adapter = EVMChain(network)
    blockscout = any(kind == "blockscout" for kind, _ in adapter.history_candidates())
    cap = {
        "call_trace": {"status": "provider_dependent", "method": "debug_traceTransaction (callTracer, withLog)",
                       "basis": "Needs a debug-enabled RPC; many free public nodes refuse it."},
        "logs": {"status": "supported", "method": "eth_getTransactionReceipt",
                 "basis": "Standard JSON-RPC; per-call log correlation additionally needs call_trace."},
        "balance_changes": {"status": "provider_dependent", "method": "debug_traceTransaction (prestateTracer, diffMode)",
                            "basis": "Exact pre/post native balances of the executed transaction."},
        "state_diff": {"status": "provider_dependent", "method": "debug_traceTransaction (prestateTracer, diffMode)",
                       "basis": "Changed-slot counts only; storage values are not exposed."},
        "simulation": {"status": "provider_dependent",
                       "method": "eth_call + eth_estimateGas; call tree via debug_traceCall (callTracer, withLog)",
                       "basis": ("Read-only prediction against a block's state: nothing is signed or sent. The outcome "
                                 "and call tree need a provider that answers these methods; see the A09 matrix.")},
        "verified_source": {"status": "supported" if blockscout else "not_supported",
                            "method": "Blockscout smart-contract API" if blockscout else None,
                            "basis": "Contract inspection uses Blockscout where configured." if blockscout
                            else "No Blockscout source is configured for this network."},
        "storage_reads": {"status": "not_supported",
                          "basis": "Not offered: raw storage values are not interpreted without verified layouts."},
        "gas_detail": {"status": "supported", "method": "eth_getTransactionReceipt; per-call gas with call_trace",
                       "basis": "Receipt gasUsed and effective gas price; per-call gas needs call_trace."},
    }
    return {"network": network, "family": "EVM", "rpc": adapter.source_name(), "capabilities": cap,
            "note": "No source-level debugger is offered; simulations are predictions, not executed history."}


async def _guarded(coro):
    try:
        return await coro
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ChainError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc


@router.get("/capabilities")
def all_capabilities(user=Depends(get_current_user)):
    return {"networks": [capabilities(n) for n in ORDER]}


@router.get("/capabilities/{network}")
def network_capabilities(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"), user=Depends(get_current_user)):
    try:
        return capabilities(network)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{network}/{tx_hash}/state-diff")
async def transaction_state_diff(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"),
                                 tx_hash: str = Path(min_length=8, max_length=160), user=Depends(get_current_user)):
    from app import audit
    result = await _guarded(state_diff(network, tx_hash))
    audit.record_standalone("transaction.state_diff", actor=user, target_type="transaction",
                            target_id=f"{network}:{tx_hash.lower()}", details={"accounts": result["account_count"]})
    return result


ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
DATA_RE = re.compile(r"^0x(?:[0-9a-fA-F]{2})*$")
MAX_CALLDATA_BYTES = 65_536


class SimulationIn(BaseModel):
    model_config = {"extra": "forbid"}
    from_address: str = Field(alias="from", min_length=42, max_length=42)
    to: str = Field(min_length=42, max_length=42)
    value: str = Field(default="0x0", max_length=66)
    data: str = Field(default="0x", max_length=2 + 2 * MAX_CALLDATA_BYTES)
    block: str = Field(default="latest", max_length=20)
    gas: str | None = Field(default=None, max_length=18)


def _quantity(value: str) -> int | None:
    return int(value, 16) if isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]{1,64}", value) else None


def _sim_inputs(network: str, body: SimulationIn) -> dict:
    if network not in EVM_CONFIG or network not in ORDER:
        raise NotSupported("Read-only simulation is available only for enabled EVM networks")
    for name, value in (("from", body.from_address), ("to", body.to)):
        if not ADDRESS_RE.fullmatch(value):
            raise ValueError(f"'{name}' must be a 0x-prefixed 20-byte address")
    if not DATA_RE.fullmatch(body.data):
        raise ValueError("'data' must be 0x-prefixed hex with whole bytes")
    value = _quantity(body.value)
    if value is None or value >= 1 << 256:
        raise ValueError("'value' must be a 0x-prefixed hex quantity in wei")
    block = body.block.lower()
    if block not in ("latest", "safe", "finalized") and not re.fullmatch(r"0x[0-9a-f]{1,16}", block):
        raise ValueError("'block' must be latest, safe, finalized or a 0x-prefixed block number")
    call = {"from": body.from_address.lower(), "to": body.to.lower(), "value": hex(value), "data": body.data.lower()}
    if body.gas is not None:
        gas = _quantity(body.gas)
        if gas is None or not 21_000 <= gas <= 60_000_000:
            raise ValueError("'gas' must be a 0x-prefixed quantity between 21,000 and 60,000,000")
        call["gas"] = hex(gas)
    return {"call": call, "block": block}


def _revert_from_error(exc: Exception) -> str | None:
    """eth_call reverts come back as RPC errors; keep the provider's message, decode standard payloads if present."""
    message = str(exc)
    payload = re.search(r"0x(?:08c379a0|4e487b71)[0-9a-fA-F]+", message)
    return decode_revert(payload.group(0)) if payload else None


async def simulate_call(network: str, body: SimulationIn, adapter: EVMChain | None = None) -> dict:
    inputs = _sim_inputs(network, body)
    adapter = adapter or EVMChain(network)
    call, block = inputs["call"], inputs["block"]
    result = {"network": network, "state": "simulated (read-only prediction, not executed)", "block": block,
              "call": {k: v for k, v in call.items() if k != "data"} | {"data_bytes": (len(call["data"]) - 2) // 2,
                                                                      "method_id": _method_id(call["data"])},
              "source": adapter.source_name(), "retrieved_at": now_iso()}
    try:
        output = await adapter.rpc("eth_call", [call, block], cache=False)
        if not isinstance(output, str) or not DATA_RE.fullmatch(output):
            raise SourceUnavailable("Provider returned a malformed eth_call result")
        result.update(outcome="success", return_data_bytes=(len(output) - 2) // 2, revert_reason=None)
    except SourceUnavailable as exc:
        message = str(exc).lower()
        if "revert" in message or "execution reverted" in message or "invalid opcode" in message:
            result.update(outcome="reverted", revert_reason=_revert_from_error(exc),
                          provider_message=str(exc)[:300])
        else:
            refusal = _unsupported(exc, adapter, "eth_call")
            if refusal:
                raise refusal from exc
            raise
    try:
        estimate = await adapter.rpc("eth_estimateGas", [call, block] if block != "latest" else [call], cache=False)
        result["gas_estimate"] = _hex_int(estimate, "gas estimate")
    except (ChainError, SourceUnavailable) as exc:
        result["gas_estimate"] = None
        result["gas_estimate_error"] = str(exc)[:200]
    try:
        trace = await adapter.rpc("debug_traceCall", [call, block, {"tracer": "callTracer",
                                  "tracerConfig": {"onlyTopCall": False, "withLog": True}}], cache=False)
        normalized = normalize_call_trace(trace, network, "simulation", adapter.source_name())
        result["trace"] = {k: normalized[k] for k in ("status", "revert_reason", "calls", "call_count",
                           "reverted_call_count", "internal_transfers", "token_transfers", "truncated", "limits",
                           "log_correlation")}
        result["trace_available"] = True
    except (ChainError, SourceUnavailable) as exc:
        result["trace_available"] = False
        result["trace_note"] = ("This provider does not expose debug_traceCall, so no call tree or token movements "
                                "are predicted." if _unsupported(exc, adapter, "debug_traceCall") else
                                f"Call tree unavailable: {str(exc)[:200]}")
    result["limitations"] = [
        "A simulation predicts what the call would do against the chosen block's state; it is not executed history, "
        "and the real outcome can differ if state changes before inclusion.",
        "Nothing is signed or broadcast. Calldata is not echoed back; only its size and method id.",
        "Token amounts in the predicted call tree are raw integers; decimals are not applied.",
        "Call trees and token movements need a debug-enabled provider; many public RPCs refuse debug_traceCall.",
    ]
    return result


@router.post("/{network}/simulate")
async def simulate(body: SimulationIn, network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"),
                   user=Depends(get_current_user)):
    from app import audit
    from app.entitlements import finish, reserve
    reservation = reserve(user, "transaction_searches")
    try:
        result = await _guarded(simulate_call(network, body))
    except Exception:
        finish(reservation, False)
        raise
    finish(reservation, True)
    audit.record_standalone("transaction.simulated", actor=user, target_type="contract",
                            target_id=f"{network}:{result['call']['to']}",
                            details={"outcome": result["outcome"], "method_id": result["call"]["method_id"],
                                     "trace": result["trace_available"]})
    return result
