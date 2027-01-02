"""Per-address balance changes of an executed EVM transaction, from its receipt (Phalcon-style "balance changes").

Works on any standard JSON-RPC (no debug tracer needed):
- ERC-20 deltas come from Transfer(address,address,uint256) logs (3 topics). WETH-style Deposit/Withdrawal
  logs are applied too, because they mint and burn the wrapped token without a Transfer event.
- ERC-721 transfers (4 topics) are listed as NFT movements, not summed as amounts.
- Native-coin deltas cover the top-level value, the gas fee, and the coin that the network's own wrapped-coin contract takes in or pays
  out (D02-10), so that a router which wraps what it received does not seem to gain both. Other native value moved by internal calls is
  not in the receipt; the call-trace view (debug tracer) shows it where the provider allows. This is stated, not guessed.
A reverted transaction moves no tokens and no value: only the gas fee is charged.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Path

from app.auth import get_current_user
from app.chains.base import ChainError, NotFound, NotSupported, now_iso, scaled
from app.chains.evm import EVM_CONFIG, EVMChain, l1_data_fee, outcome
from app.chains.registry import ORDER

router = APIRouter(prefix="/intel/balance-changes", tags=["Execution forensics"])

TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
ADDRESS_RE = re.compile(r"0x[0-9a-fA-F]{40}")
ADDRESS_TOPIC_RE = re.compile(r"0x0{24}[0-9a-fA-F]{40}")
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
WETH_DEPOSIT = "0xe1fffcc4923d04b559f4d29a8bfc6cda04eb5b0d3c460751c2402c5c5cc9109c"     # Deposit(address,uint256)
WETH_WITHDRAWAL = "0x7fcf532c15f0a6db0bd6d0e038bea71d30d808c7d98cb3bf7268a95bf5081b65"  # Withdrawal(address,uint256)
MAX_LOGS = 1000
MAX_TOKENS_WITH_METADATA = 40
NATIVE = "native"


def _addr_from_topic(t: object) -> str | None:
    if not isinstance(t, str) or not ADDRESS_TOPIC_RE.fullmatch(t):
        return None
    return "0x" + t[-40:].lower()


def _word(data: object) -> int | None:
    if not isinstance(data, str) or not TX_HASH_RE.fullmatch(data):
        return None
    return int(data, 16)


def _hex(v) -> int:
    try:
        return int(v, 16) if isinstance(v, str) else int(v or 0)
    except (TypeError, ValueError):
        return 0


def wrap_contracts(receipt: dict) -> set[str]:
    """Contracts with a Deposit or Withdrawal event. Any contract can write one, so only the network's own wrapped coin moves native coin."""
    logs = receipt.get("logs")
    return {log["address"].lower() for log in (logs if isinstance(logs, list) else []) if isinstance(log, dict) and isinstance(log.get("address"), str)
            and isinstance(log.get("topics"), list) and len(log["topics"]) == 2 and str(log["topics"][0]).lower() in (WETH_DEPOSIT, WETH_WITHDRAWAL)}


def compute_changes(tx: dict, receipt: dict, wrapped: str | None = None) -> dict:
    """Pure function: raw integer deltas per (address, asset) and NFT movements. wrapped: the verified wrapped-coin contract of the network."""
    deltas: dict[tuple[str, str], int] = {}
    nfts: list[dict] = []

    def add(address, asset, amount):
        if not address or amount == 0:
            return
        key = (address.lower(), asset)
        deltas[key] = deltas.get(key, 0) + amount

    success = outcome(tx, receipt) != "failed"  # None: before October 2017, and the record does not tell; the events show what moved
    sender = (tx.get("from") or receipt.get("from") or "").lower()
    to = tx.get("to") or receipt.get("to")
    if not to:
        created = receipt.get("contractAddress")
        if isinstance(created, str) and ADDRESS_RE.fullmatch(created):
            to = created
    to = to.lower() if to else None
    gas_price = _hex(receipt.get("effectiveGasPrice") or tx.get("gasPrice"))
    fee = _hex(receipt.get("gasUsed")) * gas_price + (l1_data_fee(receipt) or 0)
    add(sender, NATIVE, -fee)
    value = _hex(tx.get("value"))
    if success and value and to:
        add(sender, NATIVE, -value)
        add(to, NATIVE, value)
    direct = value if success and wrapped and to == wrapped else 0  # the sender wrapped with the transaction itself; that value is booked above
    unwrapped, skipped = {}, 0
    logs = receipt.get("logs", [])
    if not isinstance(logs, list):
        logs = []
        skipped = 1
    if success:
        for log in logs[:MAX_LOGS]:
            if not isinstance(log, dict):
                skipped += 1
                continue
            if log.get("removed"):
                continue
            topics = log.get("topics")
            contract = log.get("address")
            if not isinstance(topics, list) or not isinstance(contract, str) or not ADDRESS_RE.fullmatch(contract):
                skipped += 1
                continue
            if not topics:
                continue
            contract = contract.lower()
            t0 = str(topics[0]).lower()
            if t0 == TRANSFER and len(topics) == 3:
                amount = _word(log.get("data"))
                src, dst = _addr_from_topic(topics[1]), _addr_from_topic(topics[2])
                if amount is None or not src or not dst:
                    skipped += 1
                    continue
                add(src, contract, -amount)
                add(dst, contract, amount)
            elif t0 == TRANSFER and len(topics) == 4:
                src, dst = _addr_from_topic(topics[1]), _addr_from_topic(topics[2])
                token_id = _word(topics[3])
                if token_id is None or not src or not dst or log.get("data") != "0x":
                    skipped += 1
                    continue
                nfts.append({"contract": contract, "from_address": src, "to_address": dst, "token_id": str(token_id)})
            elif t0 in (WETH_DEPOSIT, WETH_WITHDRAWAL) and len(topics) == 2:
                amount = _word(log.get("data"))
                who = _addr_from_topic(topics[1])
                if amount is None or not who:
                    skipped += 1
                    continue
                add(who, contract, amount if t0 == WETH_DEPOSIT else -amount)
                if contract != wrapped:
                    continue
                if t0 == WETH_WITHDRAWAL:
                    add(wrapped, NATIVE, -amount)
                    add(who, NATIVE, amount)
                    unwrapped[who] = unwrapped.get(who, 0) + amount
                elif who == sender and direct >= amount > 0:
                    direct -= amount
                else:
                    add(who, NATIVE, -amount)
                    add(wrapped, NATIVE, amount)
    return {"success": success, "sender": sender, "fee": fee, "value": value, "deltas": deltas, "nfts": nfts,
            "value_attributed": bool(success and value and to), "unwrapped": unwrapped,
            "skipped_logs": skipped, "log_count": len(logs), "logs_truncated": len(logs) > MAX_LOGS}


async def blockscout_receipt(adapter: EVMChain, h: str) -> tuple[dict, dict]:
    """(tx, receipt) in JSON-RPC shape from Blockscout, for transactions the RPC node no longer serves."""
    bases = [url for kind, url in adapter.history_candidates() if kind == "blockscout"]
    if not bases:
        raise NotFound("Transaction receipt not found on the configured RPC")
    last = None
    for base in bases:
        try:
            tx = await adapter.request("GET", f"{base}/transactions/{h}", not_found_ok=True, source="Blockscout")
            if not tx or not tx.get("hash"):
                raise NotFound("Transaction not found on Blockscout")
            logs, params = [], None
            for _ in range(5):  # at most 5 pages of 50 logs
                page = await adapter.request("GET", f"{base}/transactions/{h}/logs", params=params, source="Blockscout") or {}
                logs += page.get("items") or []
                params = page.get("next_page_params")
                if not params:
                    break
        except ChainError as exc:
            last = exc
            continue
        to_hash = (tx.get("to") or {}).get("hash") if isinstance(tx.get("to"), dict) else None
        rpc_tx = {"from": (tx.get("from") or {}).get("hash"), "to": to_hash, "value": hex(int(tx.get("value") or 0)),
                  "gasPrice": hex(int(tx.get("gas_price") or 0)), "gas": hex(int(tx.get("gas_limit") or 0))}
        block = tx.get("block_number", tx.get("block"))
        receipt = {"transactionHash": h, "blockNumber": hex(int(block)) if block is not None else None,
                   "from": rpc_tx["from"], "to": to_hash,
                   "status": {"ok": "0x1", "error": "0x0"}.get(tx.get("status")), "gasUsed": hex(int(tx.get("gas_used") or 0)),
                   "effectiveGasPrice": hex(int(tx.get("gas_price") or 0)),
                   "contractAddress": (tx.get("created_contract") or {}).get("hash"),
                   "logs": [{"address": (l.get("address") or {}).get("hash"), "topics": [t for t in (l.get("topics") or []) if t],
                             "data": l.get("data") or "0x", "logIndex": hex(int(l.get("index") or 0)),
                             "transactionHash": h} for l in logs]}
        return rpc_tx, receipt
    raise last or NotFound("Transaction receipt not found on the configured RPC")


async def balance_changes(network: str, tx_hash: str, adapter: EVMChain | None = None) -> dict:
    if network not in EVM_CONFIG or network not in ORDER:
        raise NotSupported("Balance changes are available for enabled EVM networks")
    if not TX_HASH_RE.fullmatch(tx_hash or ""):
        raise ValueError("Transaction hash must be a 32-byte 0x-prefixed EVM hash")
    adapter = adapter or EVMChain(network)
    h = tx_hash.lower()
    receipt = await adapter.rpc("eth_getTransactionReceipt", [h])
    method, source = "eth_getTransactionReceipt + eth_getTransactionByHash", adapter.source_name()
    if receipt:
        tx = await adapter.rpc("eth_getTransactionByHash", [h]) or {}
    else:
        # Pruned public nodes drop old receipts. Blockscout keeps the same logs, so rebuild the receipt from it.
        tx, receipt = await blockscout_receipt(adapter, h)
        method, source = "Blockscout transaction + logs (the RPC node returned no receipt)", "Blockscout"
    wrapped = None
    if wrap_contracts(receipt):
        from app.intel.oracle_check import _coin
        wrapped = await _coin(adapter, network, "latest")
    c = compute_changes(tx, receipt, wrapped)

    tokens = sorted({asset for (_, asset) in c["deltas"] if asset != NATIVE})
    meta: dict[str, tuple] = {}
    for tok in tokens[:MAX_TOKENS_WITH_METADATA]:
        meta[tok] = await adapter._token_meta(tok)
    native_symbol = EVM_CONFIG[network][1]

    by_addr: dict[str, list] = {}
    for (address, asset), raw in c["deltas"].items():
        if raw == 0:
            continue
        if asset == NATIVE:
            row = {"asset": NATIVE, "symbol": native_symbol, "raw_delta": str(raw), "delta": scaled(raw, 18)}
            if c["unwrapped"].get(address) and raw > 0:
                row["note"] = "From unwrapping. If this address paid it on inside the transaction, that payment is not in the receipt and this figure is too high."
        else:
            sym, dec = meta.get(asset, (None, None))
            row = {"asset": asset, "symbol": sym, "raw_delta": str(raw),
                   "delta": scaled(raw, dec) if dec is not None else None, "decimals": dec}
        by_addr.setdefault(address, []).append(row)
    accounts = [{"address": a, "is_sender": a == c["sender"], "changes": sorted(rows, key=lambda r: (r["asset"] != NATIVE, r["asset"]))}
                for a, rows in by_addr.items()]
    accounts.sort(key=lambda x: (not x["is_sender"], -len(x["changes"]), x["address"]))

    limitations = ["Native-coin changes include the top-level value, the gas fee and coin wrapped or unwrapped at the network's own wrapped-coin contract. "
                   "Other native value moved by internal calls is not in the receipt; use Trace execution (debug tracer) where the provider allows it.",
                   "Token changes come from standard Transfer events (and WETH-style Deposit/Withdrawal). Tokens that "
                   "change balances without these events (for example rebasing tokens) are not reflected."]
    if outcome(tx, receipt) is None:
        limitations.insert(0, "This record does not say whether the transaction succeeded (before October 2017 that was not written down). It used its whole gas limit, so it may have "
                              "failed, and then its value did not move.")
    if wrap_contracts(receipt) - {wrapped}:
        limitations.append("A contract reported wrapping or unwrapping, but it is not the wrapped coin that Uniswap's contract on this network names, so no native coin was booked for it.")
    if not c["success"]:
        limitations.insert(0, "The transaction reverted: no token or value movement took effect; only the gas fee was charged.")
    elif c["value"] and not c["value_attributed"]:
        limitations.append("The provider returned top-level value without a recipient or a valid created contract address, "
                           "so the value movement is missing from these balance changes.")
    if len(tokens) > MAX_TOKENS_WITH_METADATA:
        limitations.append(f"Token symbol/decimals were looked up for the first {MAX_TOKENS_WITH_METADATA} tokens only; others show raw amounts.")
    if c["logs_truncated"]:
        limitations.append(f"Only the first {MAX_LOGS} of {c['log_count']} logs were read.")
    if c["skipped_logs"]:
        limitations.append(f"{c['skipped_logs']} malformed log(s) were skipped.")
    return {"network": network, "tx_hash": h, "status": "success" if c["success"] else "reverted",
            "sender": c["sender"], "gas_fee": scaled(c["fee"], 18), "value": scaled(c["value"], 18),
            "accounts": accounts, "nft_transfers": c["nfts"], "token_count": len(tokens),
            "method": method, "source": source,
            "retrieved_at": now_iso(), "limitations": limitations}


@router.get("/{network}/{tx_hash}")
async def transaction_balance_changes(network: str = Path(pattern=r"^[a-z0-9-]{2,40}$"),
                                      tx_hash: str = Path(min_length=66, max_length=66), user=Depends(get_current_user)):
    try:
        return await balance_changes(network, tx_hash)
    except (NotSupported, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ChainError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
