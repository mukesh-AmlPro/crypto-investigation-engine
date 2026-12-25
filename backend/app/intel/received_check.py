"""Did a trace miss something that an account-network wallet RECEIVED? (roadmap S3.21, EVM networks)

A node counts only what a wallet sent (trace_verification.verify_histories). Here the Transfer events with the wallet as receiver are searched
on a node of another operator, over the blocks that the trace's history covers, and compared with every received token row of that history,
including rows that the trace leaves out on purpose. States of a wallet:

  SAME           all blocks of the range were searched and both sides have the same transfers
  MISSING        the node has transfers that the history did not give (listed)
  EXTRA          the history has transfers that the node's own receipt does not show (listed)
  PARTIAL        no difference, but only part of the range could be searched or compared
  NOT_CHECKABLE  nothing could be compared; the reason is given

A node cannot list native coin received inside contract calls. Where the fee data is exact and the node still has the old state, the change of
the balance is compared with the sum of the rows read. That finds a gap but cannot name the transfer. No answer is ever read as zero.
"""
from __future__ import annotations

import asyncio
import re
import time
from collections import Counter
from datetime import datetime
from decimal import Decimal

from app.chains.base import ChainError, SourceUnavailable, scaled, transfer
from app.chains.evm import TRANSFER_TOPIC, _abi_string
from app.chains.registry import get_adapter
from app.intel.approvals import _addr, _topic_addr
from app.intel.poisoning import _listed_contracts, annotate, is_noise

MAX_WALLETS = 10
MAX_REQUESTS = 80        # to nodes, for one check
MAX_LOG_REQUESTS = 30
MAX_RECEIPTS = 6
MAX_TOKENS = 20
MAX_LISTED = 20
PARALLEL = 3
SECONDS = 35
REQUEST_SECONDS = 5      # a public node answers within a second or, now and then, not at all; then it is asked once more
SPANS = (10_000, 100)    # blocks per search: the limits that public nodes state (measured 2026-12-25)
MARGIN_SECONDS = 180     # an explorer's index is behind the chain, and its answers are cached for a minute
ZERO = "0x" + "0" * 40
EXPLORER = re.compile(r"blockscout|etherscan|routescan", re.I)
# Contracts through which a network also reports its own coin. Those events are not token transfers in an explorer's list.
NATIVE_LOGS = {"0x000000000000000000000000000000000000800a", "0x471ece3750da237f93b8e339c536989b8978a438",
               "0xdeaddeaddeaddeaddeaddeaddeaddeaddead0000", "0xfffffffffffffffffffffffffffffffffffffffe"}
# Networks where gas used x gas price is the whole fee. Elsewhere a fee for the parent chain, or one paid in tokens, would look like a gap.
NATIVE_NETWORKS = {"ethereum", "avalanche-c"}
NOTE = ("A node of another operator was asked which tokens each wallet received in the blocks that the trace read. It covers tokens (ERC-20) only, not NFTs. "
        "Fake tokens and zero-value rows are left out of a trace on purpose and are not counted as missing.")


class _Refused(SourceUnavailable):
    """The node answered, and the answer is an error."""


def digest(address: str, collected: dict, until=None) -> dict | None:
    """What one wallet's history had, in a small form that the trace returns and the check gets back. None where the source does not say how far it read.
    until: the moment at which the reading began, when that was not now."""
    reads = collected.get("read_from") or []
    if not reads or any(not isinstance(r, dict) for r in reads) or reads[-1]["token"] is None:
        return None
    last, me = reads[-1], address.lower()
    rows, changes, native = [], Counter(), all(r["internal"] is not None and r["native"] is not None for r in reads)
    try:
        for t in collected["items"]:
            sender, receiver, block = str(t.get("from_address") or "").lower(), str(t.get("to_address") or "").lower(), t.get("block")
            if t.get("kind") == "token":
                if receiver == me:
                    rows.append([int(block), t["tx_hash"].lower(), str(t.get("contract") or ""), sender, is_noise(t)])
            elif t.get("direction") != "failed" and block is not None:
                changes[int(block)] += int(Decimal(t["amount"]).scaleb(18)) * ((receiver == me) - (sender == me))
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return None  # a row without a block cannot be placed in the range
    try:
        for block, fee in collected.get("fees_paid") or []:
            changes[int(block)] -= int(fee)
    except (TypeError, ValueError):
        native = False
    if len(rows) > 1000 or len(changes) > 2000:  # more than the check takes back
        return None
    return {"address": address, "source": collected["source"], "source_url": collected["source_url"], "read_at": until.isoformat() if until else collected["pages"][0]["retrieved_at"],
            "tokens_after": last["token"], "tokens": rows,
            "native_after": max(last["native"], last["internal"]) if native else None,
            "native": [[b, str(v)] for b, v in sorted(changes.items()) if v] if native else []}


def _operator(url: str | None) -> str:
    host = re.match(r"https?://([^/:?#]+)", url or "")
    return ".".join(host.group(1).lower().split(".")[-2:]) if host else ""


class _Node:
    """One node, with one limit on requests and one on time for the whole check."""
    def __init__(self, adapter):
        self.adapter, self.endpoint, self.used, self.deadline = adapter, None, 0, time.monotonic() + SECONDS

    async def ask(self, method: str, params: list):
        try:
            return await self._ask(method, params)
        except SourceUnavailable as exc:
            if "is unreachable" not in str(exc):
                raise
        return await self._ask(method, params)

    async def _ask(self, method: str, params: list):
        left = self.deadline - time.monotonic()
        if left <= 0 or self.used >= MAX_REQUESTS:
            raise SourceUnavailable("The limit of this check was reached.")
        self.used += 1
        ep = self.endpoint
        try:
            data = await asyncio.wait_for(self.adapter.request(
                "POST", ep["url"], params=ep["params"], json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, cache=False,
                source=ep["name"], timeout=REQUEST_SECONDS, attempts=1), timeout=left)
        except asyncio.TimeoutError as exc:
            raise SourceUnavailable("The node did not answer in time.") from exc
        if not isinstance(data, dict) or "result" not in data or data.get("error"):
            raise _Refused(str((data.get("error") if isinstance(data, dict) else None) or "malformed answer")[:200])
        return data["result"]

    async def logs(self, low: int, high: int, wallets: list[str]) -> list[dict]:
        found = await self.ask("eth_getLogs", [{"fromBlock": hex(low), "toBlock": hex(high), "topics": [TRANSFER_TOPIC, None, [_topic_addr(w) for w in wallets]]}])
        if not isinstance(found, list):
            raise _Refused("no list")
        return found

    async def block_time(self, height: int) -> int:
        block = await self.ask("eth_getBlockByNumber", [hex(height), False])
        if not isinstance(block, dict):
            raise _Refused("no block")
        return int(block["timestamp"], 16)

    async def block_at(self, head: int, when: float) -> int | None:
        """A block at or shortly before a time, by the average block time."""
        high, best, block = (head, await self.block_time(head)), None, max(0, head - 1000)
        if high[1] <= when:
            return head
        for _ in range(6):
            stamp = await self.block_time(block)
            if stamp <= when:
                best = max(best or 0, block)
                if when - stamp <= 60:
                    break
            per_block = max((high[1] - stamp) / max(1, high[0] - block), 0.01)
            step = int((when - stamp) // per_block)
            block = min(head - 1, max(0, block + (step or -1)))
        return best


async def _open(adapter, sources: set[str], wallet: str) -> tuple[_Node, int, int]:
    """(node, blocks per search, newest block): the first node of another operator that searches events by receiver."""
    node, why = _Node(adapter), "no node of another operator is known"
    for ep in adapter.rpc_endpoints:
        if _operator(ep["url"]) in sources:
            continue
        node.endpoint = ep
        try:
            head = int(await node.ask("eth_blockNumber", []), 16) - adapter.HEAD_MARGIN
            for span in SPANS:
                try:
                    await node.logs(max(0, head - span + 1), head, [wallet])
                    return node, span, head
                except ChainError as exc:
                    why = "the public nodes for this network refuse to search events by receiver"
                    if not re.search(r"range|blocks", str(exc), re.I):
                        break
        except (ChainError, TypeError, ValueError):
            why = "no node answered"
    raise SourceUnavailable(why)


def plan(reads: list[dict], end: int, span: int) -> list[tuple[int, int, list[int]]]:
    """Searches to make, as (first block, last block, wallets). Blocks in which a history has rows come first, then the newest; wallets take turns."""
    rank: dict[tuple[int, int], tuple] = {}
    for r in reads:
        first = r["tokens_after"] + 1 if r["tokens_after"] else 0
        if first > end:
            continue
        with_rows = Counter((end - row[0]) // span for row in r["tokens"] if first <= row[0] <= end)
        order = [k for k, _ in with_rows.most_common()] + [k for k in range(min((end - first) // span + 1, MAX_LOG_REQUESTS)) if k not in with_rows]
        for i, k in enumerate(order):
            high = end - k * span
            key = (max(first, high - span + 1), high)
            rank[key] = min(rank.get(key, (True, i)), (k not in with_rows, i))
    out = []
    for low, high in sorted(rank, key=lambda k: (*rank[k], -k[1]))[:MAX_LOG_REQUESTS]:
        whole = low == max(0, high - span + 1)
        # A wallet whose range starts inside this stretch has a search of its own, so that a busy wallet never brings rows that are not needed.
        out.append((low, high, [i for i, r in enumerate(reads) if (r["tokens_after"] + 1 if r["tokens_after"] else 0) <= low
                                and (whole or r["tokens_after"] + 1 == low)]))
    return out


def _log_row(log: dict) -> tuple | None:
    topics = log.get("topics") or []
    if len(topics) != 3 or log.get("removed") or str(topics[0]).lower() != TRANSFER_TOPIC:  # four topics: an NFT
        return None
    return log["transactionHash"].lower(), log["address"].lower(), _addr(topics[1])


async def _receipt_says(node: _Node, row: tuple, wallet: str) -> str:
    """Why is this row of the history not in the node's list? LISTED: the list is wrong; OTHER_FORM: the event cannot be searched; ABSENT; NO_ANSWER."""
    try:
        receipt = await node.ask("eth_getTransactionReceipt", [row[0]])
    except ChainError:
        return "NO_ANSWER"
    if not isinstance(receipt, dict) or not isinstance(receipt.get("logs"), list):
        return "NO_ANSWER"  # pruned
    mine = [x for x in receipt["logs"] if str(x.get("address") or "").lower() == row[1]]
    if any(_log_row(x) == row and _addr(x["topics"][2]) == wallet for x in mine):
        return "LISTED"
    return "OTHER_FORM" if any(wallet[2:] in ("".join(x.get("topics") or []) + str(x.get("data") or "")).lower() for x in mine) else "ABSENT"


async def _token(node: _Node, contract: str):
    """(symbol, decimals); decimals None: the node did not answer; False: the contract answers no such question, so it is no ERC-20 token."""
    try:
        raw = await node.ask("eth_call", [{"to": contract, "data": "0x313ce567"}, "latest"])
        decimals = int(raw, 16) if raw not in (None, "0x") else False
    except _Refused as exc:
        return None, False if "revert" in str(exc).lower() else None
    except (ChainError, ValueError):
        return None, None
    try:
        return _abi_string(await node.ask("eth_call", [{"to": contract, "data": "0x95d89b41"}, "latest"])), decimals
    except (ChainError, ValueError, TypeError):
        return None, decimals


async def _native(node: _Node, read: dict, end: int) -> dict:
    after = read["native_after"]
    if node.adapter.id not in NATIVE_NETWORKS:
        return {"state": "NOT_CHECKED", "detail": "Not checked: on this network the fees in the history are not the whole cost."}
    if after is None:
        return {"state": "NOT_CHECKED", "detail": "Not checked: the history lacks transfers made inside contract calls, or its fees."}
    if after >= end:
        return {"state": "NOT_CHECKED", "detail": "Not checked: the rows read are too new to compare."}
    try:
        now, before = [int(await node.ask("eth_getBalance", [read["address"], hex(b)]), 16) if b else 0 for b in (end, after)]
    except (ChainError, TypeError, ValueError):
        return {"state": "NOT_CHECKED", "detail": "Not checked: the node did not give the old balance."}
    gap = now - before - sum(int(v) for b, v in read["native"] if after < b <= end)
    symbol, where = node.adapter.symbol, f"blocks {after + 1} to {end}"
    if not gap:
        return {"state": "SAME", "detail": f"The {symbol} balance changed by exactly the sum of the rows read ({where})."}
    return {"state": "DIFFERENT", "difference": scaled(gap, 18),
            "detail": f"The balance change and the rows read differ by {scaled(gap, 18)} {symbol} ({where}). A payment may be missing. Validator "
                      "rewards and moves between chains of one network also change a balance without a row."}


async def _compare(node: _Node, read: dict, end: int, searched: list[tuple[int, int, list | None]], spare: dict) -> dict:
    wallet, first = read["address"].lower(), read["tokens_after"] + 1 if read["tokens_after"] else 0
    done = [(low, high) for low, high, logs in searched if logs is not None]
    blocks, total = sum(high - low + 1 for low, high in done), end - first + 1
    out = {"from_block": first, "to_block": end, "blocks_searched": blocks, "blocks_in_range": max(0, total), "same": 0, "missing_count": 0, "missing": [],
           "extra_count": 0, "extra": [], "left_out": 0, "unclear": 0, "rows_not_searched": 0}
    if total <= 0 or not done:
        return {**out, "state": "NOT_CHECKABLE", "detail": "The rows read are too new to compare." if total <= 0 else "The node did not answer the searches for this wallet."}
    chain, seen = {}, set()
    listed = {a.lower() for (net, _), found in _listed_contracts().items() if net == node.adapter.id for a in found}
    for _, _, logs in searched:
        for log in logs or []:
            row = _log_row(log)
            if row and _addr(log["topics"][2]) == wallet and row[1] not in NATIVE_LOGS and (log["transactionHash"], log.get("logIndex")) not in seen:
                seen.add((log["transactionHash"], log.get("logIndex")))
                chain.setdefault(row, []).append(log)
    have, noise = {}, set()
    for block, tx, contract, sender, left_out in read["tokens"]:
        if contract in NATIVE_LOGS or not first <= block <= end:
            continue
        if not any(low <= block <= high for low, high in done):
            out["rows_not_searched"] += 1
        else:
            have.setdefault((tx, contract, sender), []).append(block)
            if left_out:
                noise.add((tx, contract, sender))
    out["same"] = sum(min(len(v), len(have.get(row, []))) for row, v in chain.items())
    out["left_out"] = sum(len(v) for row, v in have.items() if row in noise)
    for row, found in have.items():
        n = len(found) - len(chain.get(row, []))
        if n <= 0 or row in noise:
            continue
        if row[2] == ZERO:  # wrapped coins have a Deposit event, which explorers may show as a transfer from the zero address
            out["unclear"] += n
            continue
        spare["receipts"] -= 1
        says = await _receipt_says(node, row, wallet) if spare["receipts"] >= 0 else "NO_ANSWER"
        if says == "LISTED":
            return {**out, "state": "NOT_CHECKABLE", "detail": "The node's search left out a transfer that its own receipt shows, so it cannot be used here."}
        if says == "OTHER_FORM":
            out["same"] += n
        elif says == "NO_ANSWER":
            out["unclear"] += n
        else:
            out["extra_count"] += n
            out["extra"].append({"tx_hash": row[0], "contract": row[1], "from": row[2], "block": found[0]})
    for row, logs in chain.items():
        for log in logs[len(have.get(row, [])):]:
            try:
                raw = int(log.get("data") or "0x0", 16) if log.get("data") != "0x" else 0
            except ValueError:
                raw = None
            if raw == 0:
                out["left_out"] += 1
                continue
            tokens = spare["tokens"]
            if row[1] not in tokens:
                tokens[row[1]] = await _token(node, row[1]) if len(tokens) < MAX_TOKENS else (None, None)
            symbol, decimals = tokens[row[1]]
            if decimals is False:  # no ERC-20 token: explorers do not list it as one
                out["left_out"] += 1
                continue
            if (decimals is None or symbol is None) and row[1] not in listed:  # which token this is was not read, so nothing can be said about it
                out["unclear"] += 1
                continue
            item = transfer(node.adapter.id, row[0], from_address=row[2], to_address=wallet, contract=row[1], kind="token", asset=symbol or "TOKEN",
                            amount=scaled(raw, decimals) if raw is not None and decimals is not None else None, address=wallet, block=int(log["blockNumber"], 16))
            annotate(wallet, [item])
            if is_noise(item):
                out["left_out"] += 1
                continue
            out["missing_count"] += 1
            out["missing"].append({"tx_hash": row[0], "contract": row[1], "from": row[2], "block": item["block"], "asset": symbol, "amount": item["amount"],
                                   "possible_fake": "unlisted_token_contract" in (item.get("flags") or [])})
    out["missing"], out["extra"] = out["missing"][:MAX_LISTED], out["extra"][:MAX_LISTED]
    state = ("MISSING" if out["missing_count"] else "EXTRA" if out["extra_count"] else "PARTIAL" if blocks < total or out["unclear"] else "SAME")
    return {**out, "state": state, "detail": None}


async def check(network: str, reads: list[dict], wallets_in_trace: int | None = None) -> dict | None:
    """Compare received tokens (and the native balance) of the wallets in a trace with a node. None for networks without such a node."""
    adapter = get_adapter(network)
    if adapter.family != "EVM":
        return None
    base = {"second_source": None, "wallets_in_trace": max(wallets_in_trace or 0, len(reads)), "wallets_checked": 0, "results": [], "requests": 0, "note": NOTE}
    usable = [r for r in reads if EXPLORER.search(r["source"] or "")][:MAX_WALLETS]
    if not usable:
        return {**base, "message": "Received transfers were not checked: the trace does not say which blocks an explorer's history covered."}
    try:
        node, span, head = await _open(adapter, {_operator(r["source_url"]) for r in usable}, usable[0]["address"])
    except SourceUnavailable as exc:
        return {**base, "message": f"Received transfers were not checked: {exc}."}
    try:
        end = await node.block_at(head, min(datetime.fromisoformat(r["read_at"].replace("Z", "+00:00")).timestamp() for r in usable) - MARGIN_SECONDS)
    except (ChainError, KeyError, TypeError, ValueError):
        end = None
    if end is None:
        return {**base, "message": "Received transfers were not checked: the node did not give the block at the time of the trace."}
    gate = asyncio.Semaphore(PARALLEL)

    async def search(low, high, wallets):
        async with gate:
            try:
                return low, high, wallets, await node.logs(low, high, [usable[i]["address"] for i in wallets])
            except ChainError:
                return low, high, wallets, None

    async def coin(read):
        async with gate:
            return await _native(node, read, end)
    found = await asyncio.gather(*(search(*p) for p in plan(usable, end, span)))
    native = await asyncio.gather(*(coin(r) for r in usable))
    spare, results = {"receipts": MAX_RECEIPTS, "tokens": {}}, []
    for i, read in enumerate(usable):
        try:
            row = await _compare(node, read, end, [(low, high, logs) for low, high, wallets, logs in found if i in wallets], spare)
        except (AttributeError, KeyError, TypeError, ValueError):
            row = {"state": "NOT_CHECKABLE", "detail": "The node gave an answer that could not be read."}
        results.append({"address": read["address"], **row, "native": native[i]})
    return {**base, "second_source": node.endpoint["name"], "first_source": usable[0]["source"], "wallets_checked": len(results), "results": results,
            "requests": node.used, "blocks_per_search": span}
