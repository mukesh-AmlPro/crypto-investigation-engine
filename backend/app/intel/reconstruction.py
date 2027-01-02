"""What happened in one EVM transaction, in order, and what came just before it (roadmap S5.9). Read only; facts, no verdict.

Joined are the call trace, the events of the receipt and past states: value moves in order, flash loans by their event, contracts made in the transaction,
called contracts that were new, and how the sender's address was funded. A part that could not be read is named. Nothing here says that a transaction is an attack.
"""
import asyncio
from decimal import Decimal

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.base import ChainError, NotFound, SourceUnavailable, now_iso, scaled, ts_iso
from app.db import connect
from app.intel import balance_changes, defi, documented_incidents, evm_execution, funding, governance, sanctions, smart_account
from app.intel.contract_forensics import _number
from app.intel.evm_execution import TRANSFER_TOPIC
from app.intel.execution_evidence import TX
from app.intel.governance import NET, plain
from app.intel.labels import labels_for
from app.intel.liquidity import _Reader
from app.intel.poisoning import is_noise
from app.intel.profile import collect_history

router = APIRouter(prefix="/intel", tags=["Execution forensics"])
MAX_MOVES, MAX_CONTRACTS, NEW_BLOCKS, SECONDS, HISTORY_PAGES = 150, 12, 50_000, 40, 3
ZERO = "0x" + "0" * 40
NOTES = (
    "Token moves stand in the order of their events. Coin moved inside calls has no event; its place between them comes from the call trace and is approximate.",
    "A flash loan is known from its event (Aave, Balancer V2, Morpho and Uniswap V3 forms; others are missing). It is ordinary for trading and also used in attacks.",
    f"\"New\" means that the contract had no code {NEW_BLOCKS:,} blocks before. Many honest contracts are new when they are first used.",
    "Who funded the sender is a lead. It does not show who controls the sender. This page gives no verdict about the transaction.")


def _logged(receipt: dict) -> list[dict]:
    rows = []
    for log in receipt.get("logs") or []:
        topics = log.get("topics") or []
        kind = str(topics[0]).lower() if topics else ""
        if len(topics) == 2 and kind in (balance_changes.WETH_DEPOSIT, balance_changes.WETH_WITHDRAWAL) and len(str(log.get("data"))) == 66:  # wrapping makes or destroys the token without a Transfer
            ends = (ZERO, "0x" + topics[1][-40:].lower())
            rows.append({"asset": str(log["address"]).lower(), **dict(zip(("from", "to"), ends if kind == balance_changes.WETH_DEPOSIT else ends[::-1])), "raw": str(int(log["data"], 16)), "native": None})
        elif len(topics) == 3 and kind == TRANSFER_TOPIC and len(str(log.get("data"))) == 66:
            rows.append({"asset": str(log["address"]).lower(), "from": "0x" + topics[1][-40:].lower(), "to": "0x" + topics[2][-40:].lower(), "raw": str(int(log["data"], 16)), "native": None})
    return rows


def _ordered(tokens: list[dict], trace: dict | None) -> list[dict]:
    """Token moves in the order of their events, with the coin moved inside calls set between them where the call trace puts it."""
    if trace is None:
        return tokens
    left, placed = list(trace["token_transfers"]), []
    for row in tokens:  # the call that wrote the event
        hit = next((t for t in left if (t["contract"], t["from_address"], t["to_address"], t["raw_amount"]) == (row["asset"], row["from"], row["to"], row["raw"])), None)
        if hit:
            left.remove(hit)
        placed.append((hit["call_index"] if hit else -1, row))
    for t in trace["internal_transfers"]:
        at = next((i for i, (call, _) in enumerate(placed) if call >= t["call_index"]), len(placed))
        placed.insert(at, (t["call_index"], {"asset": None, "from": t["from_address"], "to": t["to_address"], "raw": None, "native": t["amount"]}))
    return [row for _, row in placed]


async def _born(node, address: str, block: int) -> dict:
    """The block in which the code appeared, when that was within NEW_BLOCKS blocks before the transaction."""
    out = {"address": address, "new": None, "created_block": None, "blocks_before": None}

    async def there(n):
        return smart_account.parse_code(await node.rpc("eth_getCode", [address, hex(n)]))[0] == "contract"
    low, high = max(0, block - NEW_BLOCKS), block
    if not await there(high):
        return {**out, "new": None}
    if low and await there(low):
        return {**out, "new": False}
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if await there(middle) else (middle, high)
    return {**out, "new": True, "created_block": high, "blocks_before": block - high}


async def _sender(adapter, node, address: str, block: int, when: int | None) -> dict:
    """Nonce and balance before the block from a node, and the earliest funding from the history source."""
    out, gaps = {"address": address, "transactions_before": None, "balance_before": None, "first_funder": None, "history_whole": None}, []
    for name, method, use in (("the number of earlier transactions", "eth_getTransactionCount", lambda v: ("transactions_before", v)), ("the balance before", "eth_getBalance", lambda v: ("balance_before", scaled(v, 18)))):
        try:
            key, got = use(int(await node.rpc(method, [address, hex(block - 1)]), 16))
            out[key] = got
        except (ChainError, ValueError, TypeError):
            gaps.append(f"{name} of the sender could not be read")
    items, coverage = await collect_history(adapter, address, HISTORY_PAGES)
    if not coverage["pages_fetched"]:
        return {**out, "gaps": gaps + [f"the sender's history could not be read ({plain(str(coverage['history_error'] or 'no source'), 120)}), so who funded it is unknown"]}
    past = [t for t in items if not is_noise(t) and (when is None or not t.get("timestamp") or str(t["timestamp"]) <= ts_iso(when))]
    out.update(first_funder=funding.first_funder(past, address, bool(coverage["complete_history"]), {}, {}), history_whole=bool(coverage["complete_history"]))
    if not out["history_whole"]:
        gaps.append("the sender's history was not read to its start, so an earlier funder can be missing")
    return {**out, "gaps": gaps}


async def reconstruct(network: str, tx_hash: str, tenant_id: str = "default", adapter=None) -> dict:
    adapter, tx_hash, gaps = adapter or smart_account._adapter(network), tx_hash.lower(), []
    tx, receipt = await asyncio.gather(adapter.rpc("eth_getTransactionByHash", [tx_hash]), adapter.rpc("eth_getTransactionReceipt", [tx_hash]))
    if not isinstance(tx, dict) or not isinstance(receipt, dict):
        raise NotFound("No public node has this transaction with its receipt")
    block, sender = _number(receipt.get("blockNumber")), str(tx.get("from") or "").lower()
    if block is None or not smart_account.ADDRESS_RE.fullmatch(sender):
        raise SourceUnavailable("The node gave an incomplete transaction")
    header, node = await governance._header(adapter, block), _Reader(adapter)
    failed = _number(receipt.get("status")) == 0

    async def bounded(work):
        try:
            return await asyncio.wait_for(work, SECONDS)
        except asyncio.TimeoutError:
            return SourceUnavailable("the time limit was reached")
        except ChainError as exc:
            return exc
    trace = await bounded(evm_execution.trace_evm_execution(network, tx_hash))
    if isinstance(trace, Exception):
        gaps.append(f"The call trace could not be read ({plain(str(trace), 150)}). Coin moved inside calls and contracts made in the transaction are missing.")
    elif trace["truncated"]:
        gaps.append("The call trace was cut at the reader's limit, so some coin moves and contracts made are missing. Token moves come from the receipt and are complete.")
    moves = [] if failed else _ordered(_logged(receipt), None if isinstance(trace, Exception) else trace)
    if not failed and _number(tx.get("value")) and tx.get("to"):
        moves.insert(0, {"asset": None, "from": sender, "to": str(tx["to"]).lower(), "raw": None, "native": scaled(_number(tx["value"]), 18)})
    total, moves = len(moves), moves[:MAX_MOVES]
    units = {}
    for a in list(dict.fromkeys(m["asset"] for m in moves if m["asset"]))[:balance_changes.MAX_TOKENS_WITH_METADATA]:
        units[a] = await adapter._token_meta(a)
    rows = []
    for i, m in enumerate(moves, 1):
        symbol, decimals = units.get(m["asset"], (None, None)) if m["asset"] else (adapter.symbol, 18)
        amount = m["native"] if m["asset"] is None else scaled(m["raw"], decimals) if decimals is not None and 0 <= decimals <= 36 else None
        rows.append({"step": i, "from": str(m["from"]).lower(), "to": str(m["to"]).lower(), "asset": m["asset"], "symbol": plain(symbol, 20) or None, "amount": amount, "raw": m["raw"],
                     "kind": "created" if m["from"] == ZERO else "destroyed" if m["to"] == ZERO else "moved"})
    loans = []
    for log in receipt.get("logs") or []:
        event = defi.decode_log(log) if isinstance(log, dict) else None
        if event and event["action"] == "flash_loan":
            f = event["fields"]
            token = f.get("asset") or f.get("token")
            symbol, decimals = units.get(token) or (await adapter._token_meta(token) if token else (None, None))
            loans.append({"lender": event["contract"], "family": event["family"], "asset": token, "symbol": plain(symbol, 20) or None,
                          "amount": scaled(f["amount"], decimals) if f.get("amount") is not None and decimals is not None else None})
    made = [] if isinstance(trace, Exception) else [{"address": str(c["to"]).lower(), "by": str(c["from"]).lower()} for c in trace["calls"] if c["type"] in ("CREATE", "CREATE2") and not c["reverted"] and c["to"]]
    if receipt.get("contractAddress"):
        made = list({m["address"]: m for m in [{"address": str(receipt["contractAddress"]).lower(), "by": sender}, *made]}.values())
    called = [str(tx["to"]).lower()] if tx.get("to") else []
    called += [] if isinstance(trace, Exception) else [str(c["to"]).lower() for c in trace["calls"] if c["to"] and c["type"] in ("CALL", "DELEGATECALL", "STATICCALL")]
    called = [a for a in dict.fromkeys(called) if a not in {m["address"] for m in made} and int(a, 16) > 0xFFFF]
    gate = asyncio.Semaphore(4)

    async def age(a):
        async with gate:
            return await bounded(_born(node, a, block))
    *ages, who = await asyncio.gather(*(age(a) for a in called[:MAX_CONTRACTS]), bounded(_sender(adapter, node, sender, block, header and header["time"])))
    contracts = [{"address": a, "new": None, "created_block": None, "blocks_before": None, "reason": plain(str(g), 120)} if isinstance(g, Exception) else {**g, "reason": None if g["new"] is not None else "no code at that block"} for a, g in zip(called, ages)]
    if unknown := sum(c["reason"] is not None for c in contracts):
        gaps.append(f"The age of {unknown} called contract(s) could not be read.")
    if len(called) > MAX_CONTRACTS:
        gaps.append(f"{len(called) - MAX_CONTRACTS} more called contracts were not checked for their age.")
    if isinstance(who, Exception):
        gaps.append(f"The sender's past could not be read ({plain(str(who), 120)}).")
        who = {"address": sender, "gaps": []}
    gaps += [g[0].upper() + g[1:] + "." for g in who.pop("gaps")]
    names = list(dict.fromkeys([sender, *called[:MAX_CONTRACTS], *(m["address"] for m in made), *(x for r in rows for x in (r["from"], r["to"])), *(l["lender"] for l in loans)] + ([who["first_funder"]["address"]] if who.get("first_funder") else [])))
    with connect() as db:
        labels = labels_for(db, network, names, tenant_id)
        loaded = sanctions.dataset_available(db)
        listed = [a for a in names[:300] if loaded and sanctions.screen_address(db, network, a)["confirmed"]]
    net = {}
    for r in rows:
        if r["amount"] is not None:
            for a, sign in ((r["from"], -1), (r["to"], 1)):
                key = (a, r["asset"], r["symbol"])
                net[key] = net.get(key, Decimal(0)) + sign * Decimal(r["amount"])
    gained = [{"address": a, "asset": t, "symbol": s, "amount": format(v.normalize(), "f")} for (a, t, s), v in net.items() if a != ZERO and v > 0]
    by_address = {}
    for g in gained:
        by_address.setdefault(g["address"], []).append(g)
    return {"network": network, "tx_hash": tx_hash, "block": block, "transaction_index": _number(receipt.get("transactionIndex")), "block_time": ts_iso(header["time"]) if header else None, "block_hash": header.get("hash") if header else None, "status": "failed: nothing moved but the fee" if failed else "carried out", "sender": who,
            "documented": documented_incidents.find(network, tx_hash), "moves": rows, "moves_total": total, "flash_loans": loans, "contracts_made": made, "called_contracts": contracts,
            "net_receivers": [{"address": a, "received": xs} for a, xs in sorted(by_address.items(), key=lambda kv: (-len(kv[1]), kv[0]))][:20] if total <= MAX_MOVES and not failed else [],
            "net_complete": not isinstance(trace, Exception) and not trace["truncated"] and total <= MAX_MOVES and all(r["amount"] is not None for r in rows), "labels": {a: [{k: x.get(k) for k in ("label", "category", "classification", "source")} for x in xs][:3] for a, xs in labels.items() if xs},
            "sanctioned": listed, "sanctions_checked": loaded, "gaps": gaps, "notes": list(NOTES), "source": adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/reconstruction/{network}/{tx_hash}")
async def transaction_reconstruction(network: str = NET, tx_hash: str = TX, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: reconstruct(network, tx_hash, user.get("tenant_id", "default")))
