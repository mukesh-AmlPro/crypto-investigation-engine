"""Transaction-level native balance deltas from Geth-compatible prestateTracer diff mode.

The RPC trace is transaction-scoped (unlike eth_getBalance at a block tag).
Balances are emitted only when both sides can be established safely.
"""
import re
from decimal import Decimal

from app.chains.base import NotSupported, SourceUnavailable, now_iso, scaled
from app.chains.evm import EVM_CONFIG, EVMChain

TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
MAX_ACCOUNTS = 200


def _wei(value, field: str) -> int:
    if isinstance(value, str) and value.startswith("0x"):
        try:
            return int(value, 16)
        except ValueError as exc:
            raise SourceUnavailable(f"Provider returned malformed {field} in state diff") from exc
    if isinstance(value, int) and value >= 0:
        return value
    raise SourceUnavailable(f"Provider returned malformed {field} in state diff")


def normalize_balance_diff(diff: dict, network: str, tx_hash: str, source: str,
                           sender: str | None, execution_fee_wei: int | None,
                           max_accounts: int = MAX_ACCOUNTS) -> dict:
    if not isinstance(diff, dict) or not isinstance(diff.get("pre"), dict) or not isinstance(diff.get("post"), dict):
        raise SourceUnavailable("Provider returned an invalid prestateTracer diff response")

    pre, post = diff["pre"], diff["post"]
    addresses = sorted(set(pre) | set(post))
    truncated = len(addresses) > max_accounts
    rows = []
    for address in addresses[:max_accounts]:
        if not ADDRESS_RE.fullmatch(address):
            continue
        before_account = pre.get(address)
        after_account = post.get(address)
        before = 0 if before_account is None else (
            _wei(before_account["balance"], "pre balance") if "balance" in before_account else None
        )
        after = 0 if after_account is None else (
            _wei(after_account["balance"], "post balance") if "balance" in after_account else None
        )
        delta = after - before if before is not None and after is not None else None
        row = {
            "address": address.lower(),
            "pre_balance_native": scaled(before, 18) if before is not None else None,
            "post_balance_native": scaled(after, 18) if after is not None else None,
            "balance_delta_native": scaled(delta, 18) if delta is not None else None,
            "balance_delta_known": delta is not None,
            "role": "sender" if sender and address.lower() == sender.lower() else None,
        }
        if delta is None or delta != 0:
            rows.append(row)

    sender_delta = next((r["balance_delta_native"] for r in rows if r["role"] == "sender"), None)
    fee = scaled(execution_fee_wei, 18) if execution_fee_wei is not None else None
    sender_delta_ex_fee = None
    if sender_delta is not None and fee is not None:
        sender_delta_ex_fee = format(Decimal(sender_delta) + Decimal(fee), "f")

    return {
        "network": network,
        "tx_hash": tx_hash,
        "available": True,
        "trace_type": "geth_prestateTracer_diffMode",
        "accounts": rows,
        "account_count": len(rows),
        "truncated": truncated,
        "limits": {"max_accounts": max_accounts},
        "sender": sender.lower() if sender else None,
        "execution_fee_native": fee,
        "sender_balance_delta_excluding_execution_fee_native": sender_delta_ex_fee,
        "fee_note": "Execution fee is gasUsed × effectiveGasPrice; chain-specific L2 data fees may be additional.",
        "source": source,
        "retrieved_at": now_iso(),
        "limitations": [
            "Requires a provider that supports debug_traceTransaction with prestateTracer diffMode.",
            "Only accounts and balance fields present in the provider state diff are considered; missing balance fields remain unknown, not zero.",
            "The sender delta includes transaction execution fee; the separately reported fee is not silently subtracted.",
            "This reports native-asset balance changes only. Token/NFT changes require contract-specific state or receipt-log analysis.",
            "Provider-specific trace completeness and historical state availability may vary.",
            "Balance changes are transaction evidence, not proof of beneficial ownership or wrongdoing.",
        ],
    }


async def trace_evm_balance_delta(network: str, tx_hash: str) -> dict:
    if network not in EVM_CONFIG:
        raise NotSupported("Native balance-delta tracing is currently available only for EVM networks")
    if not isinstance(tx_hash, str) or not TX_HASH_RE.fullmatch(tx_hash):
        raise ValueError("Transaction hash must be a 32-byte 0x-prefixed EVM hash")

    adapter = EVMChain(network)
    tx = await adapter.rpc("eth_getTransactionByHash", [tx_hash.lower()], cache=False)
    if not tx:
        raise SourceUnavailable("Transaction not found on the configured RPC provider")
    receipt = await adapter.rpc("eth_getTransactionReceipt", [tx_hash.lower()], cache=False)
    if not receipt or not receipt.get("blockNumber"):
        raise NotSupported("Transaction is pending or has no receipt; transaction-level balance diff is unavailable")

    fee_wei = None
    gas_used, gas_price = receipt.get("gasUsed"), receipt.get("effectiveGasPrice") or tx.get("gasPrice")
    if gas_used is not None and gas_price is not None:
        fee_wei = _wei(gas_used, "gas used") * _wei(gas_price, "effective gas price")

    try:
        diff = await adapter.rpc(
            "debug_traceTransaction",
            [tx_hash.lower(), {"tracer": "prestateTracer", "tracerConfig": {"diffMode": True}}],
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
                f"{adapter.name} RPC provider does not expose prestateTracer diffMode"
            ) from exc
        raise
    if diff is None:
        raise SourceUnavailable("RPC provider returned no transaction state diff")
    return normalize_balance_diff(
        diff, network, tx_hash.lower(), adapter.source_name(),
        tx.get("from"), fee_wei,
    )
