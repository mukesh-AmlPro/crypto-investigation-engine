"""Check a trace against a second, independent source (roadmap S3.21).

A trace is built from address histories of one source. Here each transfer in it is read again as a single transaction from a different
operator and compared: does the transaction exist, did it succeed, did this sender pay this receiver, and is the amount the same?

  CONFIRMED      the second source shows the same transfer
  DIFFERENT      the second source shows this transaction without that transfer, or as failed
  NOT_FOUND      the second source does not know the transaction (it may be pruned: this is not proof of an error)
  UNAVAILABLE    the second source did not answer
  NOT_CHECKABLE  the source cannot show this kind of transfer, or listed only part of the transaction

Where the second source counts the transactions of an address (Bitcoin, Litecoin) or a node counts those it sent (EVM networks), that count is
compared with the number the trace read, which shows a history with missing transactions. What a wallet received on
EVM networks is checked in received_check.py. Elsewhere the check cannot say whether the trace missed something.
"""
from __future__ import annotations

import asyncio
import re
import time
from decimal import Decimal, InvalidOperation

from app.chains.base import FAILED_STATUSES, ChainError, NotFound, now_iso
from app.chains.registry import get_adapter

MAX_TRANSACTIONS = 25
ZERO = "0x" + "0" * 40
PARALLEL = 3
TIME_BUDGET_SECONDS = 40
STATES = ("CONFIRMED", "DIFFERENT", "NOT_FOUND", "UNAVAILABLE", "NOT_CHECKABLE")
NOTE = ("Each listed transfer was read again from a second operator. A confirmed transfer happened as shown; that does not prove who owns an "
        "address.")
MAX_HISTORIES = 10
HISTORY_NOTE = ("The second source counts all transactions of an address. Equal numbers mean that the trace read every one. This covers only the "
                "wallets that the trace opened, not wallets further away.")
# Second sources for Bitcoin-type networks: (name, host, address of one transaction, format). The first one whose host differs is used.
UTXO_SECOND = {
    "bitcoin": [("mempool.space", "mempool.space", "https://mempool.space/api/tx/{}", "esplora"),
                ("Blockstream Esplora", "blockstream.info", "https://blockstream.info/api/tx/{}", "esplora")],
    "litecoin": [("BlockCypher", "api.blockcypher.com", "https://api.blockcypher.com/v1/ltc/main/txs/{}?limit=200", "blockcypher")],
}


def _number(value):
    try:
        n = Decimal(str(value))
        return n if n.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def _same(value) -> str:
    text = str(value or "")
    return text.lower() if text[:2].lower() == "0x" else text


def compare_utxo(edge: dict, inputs: list[tuple], outputs: list[tuple], complete: bool = True) -> tuple[str, str]:
    """inputs and outputs are (address, whole coins). One payment equals one output, or all outputs of the transaction to that address."""
    sender, receiver, amount = _same(edge.get("from")), _same(edge.get("to")), _number(edge.get("amount"))
    paid = [_number(v) for a, v in outputs if _same(a) == receiver]
    has_sender = any(_same(a) == sender for a, _ in inputs)
    if has_sender and paid and amount is not None and (amount in paid or amount == sum(p for p in paid if p is not None)):
        return "CONFIRMED", "Same sender, receiver and amount."
    if not complete:
        return "NOT_CHECKABLE", "The second source listed only part of this transaction."
    if not has_sender:
        return "DIFFERENT", "The sender is not an input of this transaction."
    if not paid:
        return "DIFFERENT", "The receiver is not an output of this transaction."
    return "DIFFERENT", f"The second source shows {', '.join(str(p) for p in paid[:5])} to this receiver."


def _wrapped(edge: dict, events: list[dict]) -> bool:
    """Explorers show wrapping as a transfer from the zero address and unwrapping as one to it; the chain has a Deposit or Withdrawal event."""
    sender, receiver = _same(edge.get("from")), _same(edge.get("to"))
    account, event = (receiver, "wrap") if sender == ZERO else (sender, "unwrap") if receiver == ZERO else (None, None)
    amount = _number(edge.get("amount"))
    return amount is not None and any(e["event"] == event and _same(e["account"]) == account and _same(e["contract"]) == _same(edge.get("contract"))
                                      and _number(e["amount"]) == amount for e in events)


def compare_account(edge: dict, tx: dict) -> tuple[str, str]:
    if str(tx.get("status") or "").lower() in FAILED_STATUSES:
        return "DIFFERENT", "The transaction failed, so nothing moved."
    if tx.get("status") is None:
        return "UNAVAILABLE", "The second source did not say whether the transaction succeeded."
    if edge.get("kind") == "internal":
        return "NOT_CHECKABLE", "A transfer inside a contract call is not part of the transaction record."
    contract = _same(edge.get("contract"))
    same_parties = [t for t in tx.get("transfers") or [] if _same(t.get("from_address")) == _same(edge.get("from"))
                    and _same(t.get("to_address")) == _same(edge.get("to")) and _same(t.get("contract")) == contract]
    if tx.get("transfers_truncated") and not any(_number(t.get("amount")) == _number(edge.get("amount")) for t in same_parties):
        return "NOT_CHECKABLE", "The second source listed only part of this transaction."
    if not same_parties and _wrapped(edge, tx.get("wrap_events") or []):
        return "CONFIRMED", "Wrapped or unwrapped coins: same account, contract and amount in the contract's own event."
    if not same_parties:
        return "DIFFERENT", "The second source shows no such transfer between these addresses."
    amount = _number(edge.get("amount"))
    if amount is None:
        return "NOT_CHECKABLE", "The trace has no amount for this transfer."
    if any(_number(t.get("amount")) == amount for t in same_parties):
        return "CONFIRMED", "Same sender, receiver, asset and amount."
    if contract and all(t.get("asset") in ("TOKEN", "TRC20") for t in same_parties):
        return "NOT_CHECKABLE", "The second source did not return the token's decimals."
    return "DIFFERENT", f"The second source shows {', '.join(str(t.get('amount')) for t in same_parties[:5])} for this transfer."


def _utxo_reader(network: str, adapter):
    primary = re.sub(r"^https?://([^/]+).*$", r"\1", str(adapter.base_url))
    second = next((s for s in UTXO_SECOND[network] if s[1] != primary), None)
    if second is None:
        return None, None
    name, _host, address, style = second

    async def read(edges):
        tx = await adapter.request("GET", address.format(edges[0]["tx_hash"]), source=name, not_found_ok=True, attempts=2)
        if not tx:
            raise NotFound("Transaction not found")
        coin = Decimal(10) ** adapter.decimals
        if style == "esplora":
            inputs = [((v.get("prevout") or {}).get("scriptpubkey_address"), None) for v in tx.get("vin") or []]
            outputs = [(o.get("scriptpubkey_address"), Decimal(o.get("value") or 0) / coin) for o in tx.get("vout") or []]
            complete = True
        else:
            inputs = [(a, None) for i in tx.get("inputs") or [] for a in i.get("addresses") or []]
            outputs = [((o.get("addresses") or [None])[0], Decimal(o.get("value") or 0) / coin) for o in tx.get("outputs") or []]
            complete = not tx.get("next_inputs") and not tx.get("next_outputs")
        return [compare_utxo(e, inputs, outputs, complete) for e in edges]
    return name, read


def _tron_reader(adapter):
    from app.chains.account import Tronscan, TronSecondNode
    second = Tronscan() if Tronscan().api_key else TronSecondNode()
    if second.base_url == adapter.base_url:
        return None, None

    async def read(edges):
        tx = await second.transaction(edges[0]["tx_hash"])
        return [compare_account(e, tx) for e in edges]
    return second.source_name(), read


def _evm_reader(adapter, sources: set[str]):
    explorer = [s for s in sources if re.search(r"blockscout|etherscan|routescan", s, re.I)]
    if explorer and len(explorer) == len(sources):  # the trace used an explorer's index: ask a node
        async def read(edges):
            tx = await adapter._rpc_transaction(edges[0]["tx_hash"])
            return [compare_account(e, tx) for e in edges]
        return "JSON-RPC node (transaction receipt)", read
    base = next((url for kind, url in adapter.history_candidates() if kind == "blockscout"), None)
    if explorer or base is None:  # a mixed trace, or no explorer to ask
        return None, None

    async def read_explorer(edges):
        tx = await adapter._blockscout_transaction(edges[0]["tx_hash"], base, "independent check")
        return [compare_account(e, tx) for e in edges]
    return "Blockscout", read_explorer


def reader_for(network: str, sources: set[str]):
    """(name of the second source, function that checks the edges of one transaction), or (None, None) when there is none."""
    adapter = get_adapter(network)
    if network in UTXO_SECOND:
        return _utxo_reader(network, adapter)
    if network == "tron":
        return _tron_reader(adapter)
    if adapter.family == "EVM":
        return _evm_reader(adapter, sources)
    return None, None


def _count_reader(network: str, adapter):
    """(name, function that returns how many transactions an address has), from another operator than the trace used."""
    primary = re.sub(r"^https?://([^/]+).*$", r"\1", str(adapter.base_url))
    second = next((s for s in UTXO_SECOND.get(network, []) if s[1] != primary), None)
    if second is None:
        return None, None
    name, _host, tx_address, style = second

    async def count(address):
        if style == "esplora":
            data = await adapter.request("GET", tx_address.replace("/tx/{}", f"/address/{address}"), source=name, attempts=2, cache=False)
            total = sum(int(data[part]["tx_count"]) for part in ("chain_stats", "mempool_stats"))
        else:
            data = await adapter.request("GET", tx_address.split("/txs/")[0] + f"/addrs/{address}/balance", source=name, attempts=2, cache=False)
            total = int(data["final_n_tx"])
        return total
    return name, count


class ContractAccount(Exception):
    pass


NONCE_NOTE = ("A node counts the transactions that a wallet sent. Equal numbers mean that the trace read every one of those. Received coins and tokens are "
              "not counted here, and a signed account delegation (EIP-7702) can raise the count without a transaction. Only wallets that the trace opened are covered.")


def _nonce_reader(adapter):
    async def count(address):
        code = await adapter.rpc("eth_getCode", [address, "latest"])
        if not isinstance(code, str):
            raise ValueError("no code answer")
        if code not in ("0x", "0x0", "") and not code.lower().startswith("0xef0100"):  # a delegated wallet is still a wallet
            raise ContractAccount
        return int(await adapter.rpc("eth_getTransactionCount", [address, "latest"], cache=False), 16)
    return count


def compare_history(read: int, total: int, said_complete: bool, noun: str = "transactions") -> tuple[str, str]:
    if read == total:
        return "ALL_READ", f"All {total} {noun} were read."
    if read > total:
        return "NOT_COMPARABLE", f"The trace read {read} {noun} and the second source counts {total}. One of them may be behind."
    if said_complete:
        return "MISSING", (f"The first source gave {read} {noun} as the full history, but the second source counts {total}. Some may be missing, "
                           "or newer than the trace. Run the trace again.")
    return "PARTIAL", f"{read} of {total} {noun} were read. Transfers in the other {total - read} are not in this trace."


async def verify_histories(network: str, histories: list[dict]) -> dict | None:
    """Compare how many transactions the trace read per wallet with the second source's own count. None where no source can count."""
    adapter = get_adapter(network)
    evm = adapter.family == "EVM"
    name, count = ("JSON-RPC node (account nonce)", _nonce_reader(adapter)) if evm else _count_reader(network, adapter)
    if count is None or not histories:
        return None
    gate = asyncio.Semaphore(PARALLEL)

    async def one(row):
        try:
            address = adapter.validate(row["address"])
            async with gate:
                total = await count(address)
            state, detail = compare_history(row["transactions_read"], total, bool(row.get("history_complete")),
                                            "sent transactions" if evm else "transactions")
        except ContractAccount:
            total, state, detail = None, "NOT_COMPARABLE", "This is a contract. A node does not count what it takes part in."
        except (ChainError, KeyError, TypeError, ValueError):
            total, state, detail = None, "UNAVAILABLE", "The second source did not give a count."
        return {"address": row["address"], "read": row["transactions_read"], "total": total, "state": state, "detail": detail}
    chosen = histories[:MAX_HISTORIES]
    try:
        rows = await asyncio.wait_for(asyncio.gather(*(one(r) for r in chosen)), timeout=20)
    except asyncio.TimeoutError:
        rows = [{"address": r["address"], "read": r["transactions_read"], "total": None, "state": "UNAVAILABLE",
                 "detail": "The second source did not answer in time."} for r in chosen]
    return {"second_source": name, "wallets_checked": len(rows), "wallets_in_trace": len(histories), "results": rows, "counts": "sent" if evm else "all",
            "note": NONCE_NOTE if evm else HISTORY_NOTE}


# Second sources that keep only recent transactions (measured 2026-12-24: 16 days yes, 43 days no). The newest are read first.
RECENT_ONLY = {"tron": "The second source does not have this transaction; without a Tronscan key it keeps only the last few weeks."}


def choose(edges: list[dict], priority: list[str] | None = None, newest_first: bool = False) -> tuple[list[tuple[str, list[int]]], int]:
    """Transactions to read, most important first: transfers that touch the given addresses (a path or flagged wallets), then by hop."""
    wanted = {_same(a) for a in priority or []}
    by_tx: dict[str, list[int]] = {}
    for i, e in enumerate(edges):
        if e.get("tx_hash"):
            by_tx.setdefault(e["tx_hash"], []).append(i)

    def rank(item):
        rows = [edges[i] for i in item[1]]
        age = sorted((str(e.get("timestamp") or "") for e in rows), reverse=True)[0] if newest_first else ""
        return (newest_first and not age, tuple(-ord(c) for c in age), not any(_same(e.get("from")) in wanted or _same(e.get("to")) in wanted for e in rows),
                min(int(e.get("hop") or 1) for e in rows), item[1][0])
    ordered = sorted(by_tx.items(), key=rank)
    return ordered[:MAX_TRANSACTIONS], len(ordered)


async def verify(network: str, edges: list[dict], priority: list[str] | None = None) -> dict:
    sources = {str(e.get("source") or "") for e in edges}
    name, read = reader_for(network, sources)
    base = {"network": network, "first_sources": sorted(s for s in sources if s), "second_source": name, "checked_at": now_iso(), "note": NOTE}
    if read is None:
        return {**base, "status": "NO_SECOND_SOURCE", "results": [], "summary": {},
                "message": "AMLPro has no second, independent source for this network or this trace, so it was not checked."}
    chosen, total = choose(edges, priority, newest_first=network in RECENT_ONLY and name != "Tronscan")
    gate, deadline = asyncio.Semaphore(PARALLEL), time.monotonic() + TIME_BUDGET_SECONDS

    async def one(indexes):
        async with gate:
            left = deadline - time.monotonic()
            if left <= 0:
                return [("UNAVAILABLE", "The time for this check ran out.")] * len(indexes)
            try:
                return await asyncio.wait_for(read([edges[i] for i in indexes]), timeout=left)
            except NotFound:
                return [("NOT_FOUND", RECENT_ONLY.get(network, "The second source does not know this transaction."))] * len(indexes)
            except (asyncio.TimeoutError, ChainError):
                return [("UNAVAILABLE", "The second source did not answer.")] * len(indexes)
    answers = await asyncio.gather(*(one(indexes) for _, indexes in chosen))
    results = [{"index": i, "tx_hash": tx, "from": edges[i].get("from"), "to": edges[i].get("to"), "amount": edges[i].get("amount"),
                "asset": edges[i].get("asset"), "state": state, "detail": detail}
               for (tx, indexes), rows in zip(chosen, answers) for i, (state, detail) in zip(indexes, rows)]
    counts = {s: sum(r["state"] == s for r in results) for s in STATES}
    compared = counts["CONFIRMED"] + counts["DIFFERENT"]
    return {**base, "status": "DIFFERENCES" if counts["DIFFERENT"] else "CONFIRMED" if compared else "NOT_VERIFIED", "results": results,
            "summary": {**counts, "transfers_checked": len(results), "transfers_in_trace": len(edges), "transactions_checked": len(chosen),
                        "transactions_in_trace": total, "compared": compared,
                        "confirmed_pct": round(100 * counts["CONFIRMED"] / compared, 1) if compared else None}}
