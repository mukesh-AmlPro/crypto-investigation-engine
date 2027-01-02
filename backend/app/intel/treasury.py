"""Money in and out of a DAO treasury, and whether it adds up to the balance (roadmap S5.12.02, S5.12.08). Read only.

The treasury is a Governor's timelock or any EVM address that the person enters. The history is read by the trace's own bounded reader, which
says how far back each of its three lists (coin, coin inside contract calls, tokens) reached. Blocks that were not read are named.

A payment is tied to a proposal, timelock operation or Safe transaction only by the events of its own transaction, and the contract that wrote
the event is asked who it is. No such event means "no proposal found in what was read". It never means that a payment was not allowed.

The reconciliation compares opening balance + in - out - fees with the balance that a node gives for the last block. A difference is shown
with its size. Its cause is not known from these numbers, so it is not given.
"""
import asyncio
import csv
import hashlib
import io
import json
import time
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, localcontext
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response

from app import audit
from app.auth import get_current_user
from app.chains import replaced
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.db import connect
from app.entitlements import download_user
from app.intel import governance, safe_monitor, sanctions, smart_account, timelock
from app.intel.burn_addresses import is_burn
from app.intel.contract_control import topic
from app.intel.contract_forensics import _word_address
from app.intel.kyt_report import _cell, digest
from app.intel.poisoning import _listed_contracts, is_noise
from app.chains.evm_config import WHOLE_FEE_NETWORKS
from app.intel.received_check import MARGIN_SECONDS, NATIVE_LOGS, _Node
from app.intel.trace import MAX_HISTORY_PAGES_PER_ADDRESS, _collect_history_pages
from app.intel.wallet_snapshot import BALANCE_SECONDS, PRECISION, _amount, _plain, holdings, reads_tokens, spam_reason, value_now, volume

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
EXECUTED = topic("ProposalExecuted(uint256)")
SAFE_EVENTS = {topic("ExecutionSuccess(bytes32,uint256)"): "safe", topic("ExecutionFromModuleSuccess(address)"): "safe_module"}
SAFE_PAGES, SAFE_PAGE, SAFE_SECONDS = 4, 100, 15  # what the Safe Transaction Service is asked for one treasury
HISTORY_SECONDS, LINK_SECONDS, CHECK_SECONDS = 45, 30, 45
ANSWER_SECONDS = 10  # a public node answers soon or, now and then, not at all; then it is asked once more
MAX_LINKED_TX, MAX_CONTRACTS, MAX_STEPS, PARALLEL = 100, 20, 10, 6
MAX_PAYMENTS, MAX_RECIPIENTS, MAX_SCREENED, MAX_ASSETS, MAX_CHECKED = 100, 20, 300, 50, 20
TITLE, REPORT_VERSION = "DAO treasury reconciliation", "treasury-reconciliation-1"
LINK_NOTE = ("A payment is tied to a proposal, a timelock operation or a Safe transaction only when an event in the same transaction shows it (OpenZeppelin, "
             "Compound and Safe forms). \"No proposal found in what was read\" says nothing about whether a payment was allowed: a contract "
             "that got a token approval earlier (a swap, for example), a role, an old Safe version or another voting system can also pay out.")
SAFE_NOTE = ("A Safe transaction is known from the Safe's own event. Its nonce and the signers' confirmations come from the Safe Transaction Service and "
             "are not checked against the chain. A Safe transaction shows who signed, not whether a vote was held.")
PRICE_NOTE = "USD values use today's market prices, also for old payments. They put the recipients in order; they are not what was paid at the time."
CHECK_NOTES = (
    "Opening balance + in - out - fees is compared with the balance that a node gives for the last block. Only blocks that were read completely are used.",
    "A difference is a fact to look into. These numbers do not show its cause. Known causes in general: transfers that the history source does not list, "
    "tokens whose balance changes without a transfer (interest, wrapping, fees on transfer), validator rewards, and moves between chains of one network.",
    "Only assets with a transfer in the history that was read are checked. NFTs, suspected spam and fake tokens are left out.")


def _add(values) -> str:
    return _plain(sum((_amount(v) or Decimal(0) for v in values), Decimal(0)))


# ---------------------------------------------------------------- history
def _reach(collected: dict) -> dict:
    """The block down to which each list was read; that block itself may be cut. 0: read to the start. None: not read, or not known."""
    reads = collected["read_from"]
    if all(isinstance(r, dict) for r in reads):
        coin, inside, tokens = (None if any(r[k] is None for r in reads) else reads[-1][k] for k in ("native", "internal", "token"))
        return {"coin": coin, "inside": inside, "tokens": tokens, "top": None}
    ranges = [p["scanned_range"] for p in collected["pages"] if p.get("scanned_range")]  # events from a node: tokens only
    known = len(ranges) == len(collected["pages"])
    return {"coin": None, "inside": None, "tokens": max(0, min(r["from_block"] for r in ranges) - 1) if known else None,
            "top": max(r["to_block"] for r in ranges) if known else None}


async def _read(network: str, address: str, adapter=None) -> dict:
    if not smart_account.ADDRESS_RE.fullmatch(address or ""):
        raise ValueError("Enter an EVM address")
    adapter, address = adapter or smart_account._adapter(network), address.lower()
    got = await _collect_history_pages(adapter, address, page_budget={"remaining": MAX_HISTORY_PAGES_PER_ADDRESS}, deadline=time.monotonic() + HISTORY_SECONDS)
    if not got["pages"]:
        raise SourceUnavailable("The history could not be read, so the payments are unknown. " + " ".join(e["error"] for e in got["errors"])[:300])
    reach, left, items = _reach(got), Counter(), []
    for t in got["items"]:
        if t.get("direction") not in ("in", "out"):
            continue
        reason = "NFT transfers" if t.get("kind") in ("nft", "multi_token") else \
            "rows that repeat the network's own coin as a token" if t.get("contract") in NATIVE_LOGS else None
        left[reason] += 1
        if not reason:
            items.append(t)
    left.pop(None, None)
    coin = None if reach["coin"] is None else max(reach["coin"], reach["inside"] or 0)
    first = {b: await governance._header(adapter, b) for b in {coin, reach["tokens"]} if b}
    when = lambda b: ts_iso(first[b]["time"]) if b and first[b] else None
    period = {"read_at": got["pages"][0]["retrieved_at"], "newest_block_read": reach["top"],
              "coin": None if coin is None else {"after_block": coin, "after_time": when(coin), "whole": coin == 0 and reach["inside"] is not None},
              "tokens": None if reach["tokens"] is None else {"after_block": reach["tokens"], "after_time": when(reach["tokens"]), "whole": reach["tokens"] == 0}}
    missing = []
    for name, known in (("Coin", period["coin"]), ("Token", period["tokens"])):
        if known is None:
            missing.append(f"{name} transfers were not read, or the source does not say how far back it read.")
        elif known["after_block"]:
            missing.append(f"{name} transfers in blocks 0 to {known['after_block']}" + (f" (up to {known['after_time'][:10]})" if known["after_time"] else "")
                           + " were not all read. What happened there is unknown.")
    if coin is not None and reach["inside"] is None:
        missing.append(f"{adapter.symbol} payments made inside contract calls were not read. A timelock or Safe pays its {adapter.symbol} this way, so payments are probably missing.")
    missing += [f"The history source stopped early: {e['error'][:200]}" for e in got["errors"]]
    if got["duplicates_removed"]:
        missing.append(f"{got['duplicates_removed']} row(s) came twice from the source and are counted once.")
    if moved := replaced.text(got["replaced_blocks"]):
        missing.append(moved)
    return {"adapter": adapter, "address": address, "items": items, "left": left, "reach": reach, "period": period, "missing": missing,
            "fees": got["fees_paid"], "source": got["source"], "complete": bool(period["coin"] and period["coin"]["whole"] and reach["tokens"] == 0),
            "coverage": {"pages_fetched": len(got["pages"]), "complete_history": got["complete_history"], "sources": [got["source"]]}}


# ---------------------------------------------------------------- which proposal or operation
def _carried(receipt: dict, treasury: str) -> list[dict]:
    """Proposals, timelock operations and Safe transactions of this treasury that the events of one transaction say were carried out."""
    out = {}
    for log in receipt["logs"]:
        topics = [str(t).lower() for t in log.get("topics") or [] if t]
        if topics[:1] == [EXECUTED]:
            word = topics[1] if len(topics) == 2 else str(log.get("data") or "")
            if len(word) == 66:
                step = {"kind": "proposal", "contract": str(log.get("address") or "").lower(), "id": str(int(word, 16))}
                out[tuple(step.values())] = step
            continue
        if topics[:1] and topics[0] in SAFE_EVENTS:  # the hash or module is a topic since Safe 1.4 (hash) and 1.3 (module), and data before
            by, word = str(log.get("address") or "").lower(), (topics[1:] or [str(log.get("data") or "")[:66].lower()])[0]
            if by == treasury and len(word) == 66:
                step = {"kind": SAFE_EVENTS[topics[0]], "contract": by, "id": word if SAFE_EVENTS[topics[0]] == "safe" else _word_address(word)}
                out[tuple(step.values())] = step
            continue
        step = timelock.decode(log)
        if step and step["step"] == "carried out":
            step = {"kind": "operation", "contract": step["contract"], "id": step["operation"]}
            out[tuple(step.values())] = step
    return list(out.values())


async def _links(adapter, treasury: str, hashes: list[str]) -> dict[str, dict]:
    """Per transaction: linked, same_transaction (another contract, or one that was not confirmed), none, or not_checked with the reason."""
    gate, deadline, out = asyncio.Semaphore(PARALLEL), time.monotonic() + LINK_SECONDS, {}

    async def one(tx):
        async with gate:
            for last in (False, True):
                left = deadline - time.monotonic()
                if left <= 0:
                    return "the time limit was reached"
                try:
                    receipt = await asyncio.wait_for(adapter.rpc("eth_getTransactionReceipt", [tx]), min(left, ANSWER_SECONDS))
                    break
                except ChainError:
                    return "the receipt could not be read"
                except asyncio.TimeoutError:
                    if last:
                        return "no node answered in time"
        if not isinstance(receipt, dict) or str(receipt.get("transactionHash")).lower() != tx.lower() or not isinstance(receipt.get("logs"), list):
            return "no node gave the receipt"
        try:
            return _carried(receipt, treasury)
        except (ValueError, TypeError, AttributeError, IndexError, OverflowError):
            return "a timelock, Safe or proposal event could not be decoded"

    async def ask(kind, contract):
        names = (("votingPeriod()",), ("votingDelay()",), ("timelock()",)) if kind == "proposal" else \
            (("getThreshold()",), ("nonce()",)) if kind.startswith("safe") else (("getMinDelay()",), ("delay()",))
        async with gate:
            got, failed = await governance._ask_all(adapter, contract, names)
        words = [g for g in got if g and len(g) == 66]
        confirmed = (bool(got[0] and got[1]) if kind == "proposal" else len(words) == 2 if kind.startswith("safe") else bool(words)) or (None if failed else False)
        return {"confirmed": confirmed, "of_this_treasury": contract == treasury or (kind == "proposal" and _word_address(got[2]) == treasury)}
    asked = hashes[:MAX_LINKED_TX]
    found = dict(zip(asked, await asyncio.gather(*(one(tx) for tx in asked))))
    contracts = list(dict.fromkeys((s["kind"], s["contract"]) for steps in found.values() if isinstance(steps, list) for s in steps))[:MAX_CONTRACTS]
    about = dict(zip(contracts, await asyncio.gather(*(ask(*c) for c in contracts))))
    for tx in hashes:
        steps = found.get(tx, f"only {MAX_LINKED_TX} transactions are looked up per read")
        if isinstance(steps, str):
            out[tx] = {"status": "not_checked", "reason": steps, "steps": []}
            continue
        steps = [{**s, **about.get((s["kind"], s["contract"]), {"confirmed": None, "of_this_treasury": False})} for s in steps]
        steps.sort(key=lambda s: (not (s["confirmed"] and s["of_this_treasury"]), s["kind"] != "proposal"))
        out[tx] = {"status": "none" if not steps else "linked" if steps[0]["confirmed"] and steps[0]["of_this_treasury"] else "same_transaction",
                   "reason": None, "steps": steps[:MAX_STEPS]}
    return out


async def _signed(network: str, treasury: str, links: dict[str, dict]) -> str | None:
    """Add nonce and confirmations to the Safe steps, from the Safe Transaction Service. Returns why some are missing."""
    wanted = {(s["id"], tx.lower()): s for tx, link in links.items() for s in link["steps"] if s["kind"] == "safe"}
    if not wanted:
        return None
    if network not in safe_monitor.SAFE_NETWORKS:
        return "The Safe Transaction Service is not read for this network, so nonces and signers are not shown."
    missing, why = set(wanted), f"not among the newest {SAFE_PAGES * SAFE_PAGE} transactions that the service lists"

    async def read():
        service, safe = safe_monitor._service(network), safe_monitor.to_checksum(treasury)
        for page in range(SAFE_PAGES):
            got = await service.transactions(safe, SAFE_PAGE, page * SAFE_PAGE)
            for row in got["results"]:
                key = (str(row.get("safeTxHash")).lower(), str(row.get("transactionHash")).lower())
                if key in missing and str(row.get("safe")).lower() == treasury:
                    signers = [{"owner": str(c["owner"]).lower(), "at": c.get("submissionDate")} for c in row.get("confirmations") or []]
                    wanted[key].update(nonce=safe_monitor._int(row.get("nonce")), required=safe_monitor._int(row.get("confirmationsRequired")), confirmations=signers)
                    missing.discard(key)
            if not missing or not got.get("next"):
                return
    try:
        await asyncio.wait_for(read(), SAFE_SECONDS)
    except (ChainError, asyncio.TimeoutError) as exc:
        why = str(exc)[:200] or "the service took too long"
    except (AttributeError, KeyError, TypeError):
        why = "the service gave an unexpected answer"
    return f"Nonce and signers of {len(missing)} of {len(wanted)} Safe transaction(s) are not known: {why}." if missing else None


# ---------------------------------------------------------------- flows
async def _held(adapter, address: str, items: list) -> tuple[dict, list]:
    """Balance now, as (result, assets). Where the source has no token list, the tokens of the history are asked for one by one."""
    try:
        balance = await asyncio.wait_for(adapter.balance(address), BALANCE_SECONDS)
        if reads_tokens(adapter) is False:
            balance["token_balances_note"] = "The history source here has no list of all tokens held."
        if balance.get("token_balances_note"):
            balance = await adapter.add_tokens_seen(address, balance, [
                (t["contract"], t["asset"]) for t in sorted(items, key=lambda t: t["direction"] != "out") if t.get("contract") and not is_noise(t)])
    except (ChainError, asyncio.TimeoutError) as exc:
        return {"error": str(exc)[:200] or "The balance source took too long."}, []
    return balance, holdings(adapter, balance)[0]


def _months(items: list) -> dict[tuple, list]:
    months = defaultdict(lambda: defaultdict(lambda: {"in": [], "out": []}))
    for t in items:
        months[(t.get("contract"), t["asset"])][(t.get("timestamp") or "unknown")[:7]][t["direction"]].append(t.get("amount"))
    return {key: [{"month": m, "incoming": _add(v["in"]), "outgoing": _add(v["out"]), "in_count": len(v["in"]), "out_count": len(v["out"])}
                  for m, v in sorted(rows.items(), reverse=True)] for key, rows in months.items()}


async def flows(network: str, address: str, tenant_id: str = "default", adapter=None) -> dict:
    read = await _read(network, address, adapter)
    adapter, address, items = read["adapter"], read["address"], read["items"]
    real = [t for t in items if not is_noise(t) and not spam_reason(adapter.id, str(t["asset"]), t.get("contract"), adapter.symbol)]
    paid = sorted((t for t in real if t["direction"] == "out"), key=lambda t: t.get("timestamp") or "", reverse=True)
    links, (balance, held) = await asyncio.gather(_links(adapter, address, list(dict.fromkeys(t["tx_hash"] for t in paid))), _held(adapter, address, items))
    unsigned = await _signed(network, address, links)
    with localcontext() as ctx:
        ctx.prec = PRECISION
        moved, months = volume(adapter, items, read["coverage"], address), _months(real)
        by_contract = {r["contract"]: r for r in held}
        rows = held + [{"key": r["contract"] or "native", "asset": r["asset"], "contract": r["contract"], "amount": "0"}  # asked for its price only
                       for r in moved["rows"] if r["contract"] not in by_contract]
        value = await value_now(adapter, rows)
        price = {r["contract"]: _amount(r.get("usd_price")) for r in rows}
        unread = Counter((t.get("contract"), t["asset"]) for t in real if _amount(t.get("amount")) is None)
        assets = []
        for r in moved["rows"]:
            now = by_contract.get(r["contract"])
            key = next((k for k in months if k[0] == r["contract"] and str(k[1])[:80] == r["asset"]), None)
            assets.append({**r, "months": months.get(key, []), "without_amount": unread[key], "held_now": now and now["amount"], "held_usd": now and now.get("usd_value"),
                           "received_only": bool(r["contract"] and not r["out_count"] and not price.get(r["contract"]))})
        assets.sort(key=lambda a: (a["contract"] is not None, a["received_only"], -(price.get(a["contract"]) or 0) * (_amount(a["incoming"]) + _amount(a["outgoing"]))))
        people = {}
        for t in paid:
            p = people.setdefault(t["to_address"], {"address": t["to_address"], "payments": 0, "sums": defaultdict(list), "last": t.get("timestamp"), "copy": False})
            p["payments"] += 1
            p["sums"][(t["asset"], t.get("contract"))].append(t.get("amount"))
            p["copy"] = p["copy"] or "lookalike_address" in (t.get("flags") or ())
        for p in people.values():
            sums = p.pop("sums")
            worth = [_amount(_add(v)) * price[c] for (_, c), v in sums.items() if price.get(c)]
            p["assets"] = [{"asset": str(a)[:80], "contract": c, "amount": _add(v)} for (a, c), v in sums.items()]
            p["usd_now"], p["usd_part"] = format(sum(worth), ".2f") if worth else None, 0 < len(worth) < len(sums)
        ranked = sorted(people.values(), key=lambda p: (-(_amount(p["usd_now"]) or 0), -p["payments"], str(p["address"])))
    screened = [p["address"] for p in ranked if p["address"]][:MAX_SCREENED]
    facts, loaded = governance._facts(network, screened, tenant_id)
    with connect() as db:
        listed = sanctions.list_info(db)
    for i, p in enumerate(ranked, 1):
        p.update(rank=i, burn=is_burn(network, p["address"]), facts=facts.get(p["address"]))
    shown = [p for p in ranked if p["rank"] <= MAX_RECIPIENTS or (p["facts"] or {}).get("warning")]
    payments = [{**{k: t.get(k) for k in ("tx_hash", "block", "timestamp", "to_address", "contract", "amount")}, "asset": str(t["asset"])[:80],
                 "link": links[t["tx_hash"]]} for t in paid]
    noise = moved["noise_left_out"]
    left = dict(read["left"]) | ({"zero-value, dust, look-alike and advert rows": noise} if noise else {})
    notes = ([] if loaded else ["No sanctions list is loaded, so the recipients were not checked against one."]) + ([listed["warning"]] if loaded and listed["warning"] else [])
    if len(ranked) > MAX_SCREENED:
        notes.append(f"{len(ranked) - MAX_SCREENED} smaller recipients were not checked for labels or sanctions.")
    if unsigned:
        notes.append(unsigned)
    if value["prices"]["error"]:
        notes.append("Prices could not be read, so the recipients are in order of the number of payments.")
    return {"network": network, "address": address, "symbol": adapter.symbol, "period": read["period"], "complete": read["complete"], "not_read": read["missing"],
            "assets": assets[:MAX_ASSETS], "assets_omitted": max(0, len(assets) - MAX_ASSETS) + moved["rows_omitted"], "spam": moved["spam_rows"][:MAX_ASSETS],
            "spam_total": len(moved["spam_rows"]), "left_out": left, "transfers": len(items),
            "recipients": shown, "recipients_total": len(ranked), "sanctions_checked": loaded,
            "payments": payments[:MAX_PAYMENTS], "payments_total": len(payments), "links": dict(Counter(p["link"]["status"] for p in payments)),
            "carried_by": dict(Counter(p["link"]["steps"][0]["kind"] for p in payments if p["link"]["status"] == "linked")),
            "holdings": {"error": balance.get("error"), "assets": held[:MAX_ASSETS], "omitted": max(0, len(held) - MAX_ASSETS), "total_usd": value["total_usd"],
                         "note": balance.get("token_balances_note")},
            "prices": value["prices"], "notes": notes + [PRICE_NOTE, LINK_NOTE] + [SAFE_NOTE] * any(s["kind"] == "safe" for link in links.values() for s in link["steps"]), "source": read["source"], "retrieved_at": now_iso()}


# ---------------------------------------------------------------- reconciliation
async def _open(adapter, address: str, read_at: str, oldest: int, top: int | None) -> tuple[list[_Node], int, str | None]:
    """(nodes, last block compared, why the opening balance cannot be had). First the public node that still has the balance at ``oldest``, then
    those that were not asked yet: one address can stand for several machines, of which only some keep old balances (seen live)."""
    recent, when, nodes = None, datetime.fromisoformat(read_at.replace("Z", "+00:00")).timestamp() - MARGIN_SECONDS, []
    for ep in {e["url"]: e for e in [*adapter.rpc_endpoints, *getattr(adapter, "trace_endpoints", [])]}.values():
        nodes.append(_Node(adapter))
        nodes[-1].endpoint = ep
    while nodes:
        node = nodes.pop(0)
        node.deadline = time.monotonic() + CHECK_SECONDS
        try:
            end = await node.block_at(int(await node.ask("eth_blockNumber", []), 16), when)
            if end is None:
                continue
            end = min(end, top or end)
            await node.ask("eth_getBalance", [address, hex(end)])
            recent = recent or ([node], end)
            if oldest:
                await node.ask("eth_getBalance", [address, hex(oldest)])
        except (ChainError, KeyError, TypeError, ValueError):
            continue
        return [node, *nodes], end, None
    if recent is None:
        raise SourceUnavailable("No public node gave a balance, so nothing could be compared")
    return *recent, f"no public node gave the balance at block {oldest}"


async def _balance_at(nodes: list[_Node], address: str, contract: str | None, block: int) -> int:
    """From the first node, asked twice, then from the others. A node that cannot be reached is not asked again."""
    for node in [nodes[0], *nodes]:
        if node not in nodes:
            continue
        try:
            if contract is None:
                return int(await node.ask("eth_getBalance", [address, hex(block)]), 16)
            raw = await node.ask("eth_call", [{"to": contract, "data": "0x70a08231" + address[2:].rjust(64, "0")}, hex(block)])
            if raw == "0x" and await node.ask("eth_getCode", [contract, hex(block)]) == "0x":
                return 0  # the token contract did not exist yet
            return int(raw[:66], 16)
        except (ChainError, TypeError, ValueError) as exc:
            if "is unreachable" in str(exc) and node is not nodes[0] and node in nodes:
                nodes.remove(node)
    raise SourceUnavailable("no node gave the balance")


async def _asset(nodes, adapter, read: dict, end: int, no_opening: str | None, contract: str | None, name: str, rows: list) -> tuple[dict, list]:
    """One asset: opening + in - out - fees against the closing balance, and the rows that went into it."""
    reach, address, coin = read["reach"], read["address"], contract is None
    out = {"asset": name[:80], "contract": contract, "state": "NOT_CHECKABLE", "reason": None, "from_block": None, "to_block": end, "opening": None, "incoming": None,
           "outgoing": None, "fees": None, "expected": None, "closing": None, "difference": None, "in_count": 0, "out_count": 0, "rows_outside": 0}
    after = (None if None in (reach["coin"], reach["inside"]) else max(reach["coin"], reach["inside"])) if coin else reach["tokens"]
    if after is None:
        return {**out, "reason": f"{adapter.symbol} transfers, or those inside contract calls, were not read" if coin else "the source does not say how far back it read"}, []
    out["from_block"] = after + 1
    if after >= end:
        return {**out, "reason": "the rows that were read are too new to compare"}, []
    if any(t.get("block") is None for t in rows):
        return {**out, "reason": "a row has no block number"}, []
    used = [t for t in rows if after < t["block"] <= end]
    entries = [{"asset": out["asset"], "contract": contract, "kind": t["direction"], "amount": t.get("amount"), "other_side": t["from_address"] if t["direction"] == "in" else t["to_address"],
                "tx_hash": t["tx_hash"], "block": t["block"], "timestamp": t.get("timestamp")} for t in used]
    try:
        fees = [(int(b), int(v)) for b, v in read["fees"] if after < int(b) <= end] if coin else []
    except (TypeError, ValueError):
        return {**out, "reason": "a network fee could not be read"}, entries
    entries += [{"asset": out["asset"], "contract": None, "kind": "fee", "amount": scaled(v, 18), "other_side": None, "tx_hash": None, "block": b, "timestamp": None} for b, v in fees]
    sums = {k: _add(e["amount"] for e in entries if e["kind"] == k) for k in ("in", "out", "fee")}
    out.update(incoming=sums["in"], outgoing=sums["out"], fees=sums["fee"], in_count=sum(e["kind"] == "in" for e in entries),
               out_count=sum(e["kind"] == "out" for e in entries), rows_outside=len(rows) - len(used))
    if any(_amount(t.get("amount")) is None for t in used):
        return {**out, "reason": "a row has no readable amount"}, entries
    if fees and adapter.id not in WHOLE_FEE_NETWORKS:
        return {**out, "reason": "on this network the fees in the history are not the whole cost"}, entries
    decimals = 18 if coin else (await adapter._token_meta(contract))[1]
    if decimals is None or not 0 <= decimals <= 36:
        return {**out, "reason": "the token contract does not give its number of decimals"}, entries
    unit = Decimal(10) ** decimals
    try:
        out["closing"] = _plain(await _balance_at(nodes, address, contract, end) / unit)
        if after and no_opening:
            return {**out, "reason": no_opening}, entries
        out["opening"] = _plain((await _balance_at(nodes, address, contract, after) if after else 0) / unit)
    except ChainError:
        return {**out, "reason": "no node gave the balance at the " + ("first" if out["closing"] else "last") + " block"}, entries
    expected = Decimal(out["opening"]) + Decimal(sums["in"]) - Decimal(sums["out"]) - Decimal(sums["fee"])
    gap = Decimal(out["closing"]) - expected
    return {**out, "expected": _plain(expected), "difference": _plain(gap), "state": "DIFFERENT" if gap else "AGREES",
            "reason": f"the balance is {_plain(abs(gap))} {out['asset']} {'higher' if gap > 0 else 'lower'} than the transfers explain" if gap else None}, entries


async def reconcile(network: str, address: str, user: dict, adapter=None) -> dict:
    """The report. ``entries`` holds every row that went into the sums, so that they can be added up again."""
    read = await _read(network, address, adapter)
    adapter, address, reach = read["adapter"], read["address"], read["reach"]
    groups, left = {}, Counter(read["left"])
    for t in read["items"]:
        groups.setdefault(t.get("contract"), []).append(t)
    groups.setdefault(None, [])
    for contract, rows in list(groups.items()):
        if contract and (spam_reason(adapter.id, str(rows[0]["asset"]), contract, adapter.symbol) or all(is_noise(t) for t in rows)):
            left["rows of suspected spam and fake tokens"] += len(groups.pop(contract))
    listed = {a for (net, _), found in _listed_contracts().items() if net == network for a in found}
    paid = {t.get("contract") for t in read["items"] if t["direction"] == "out" and not is_noise(t)}
    order = sorted(groups, key=lambda c: (c is not None, c not in paid and c not in listed, -len(groups[c]), str(c)))  # what was paid out comes first
    after = [a for a in (reach["coin"] and max(reach["coin"], reach["inside"] or 0), reach["tokens"]) if a]
    nodes, end, no_opening = await _open(adapter, address, read["period"]["read_at"], min(after, default=0), reach["top"])
    gate, asked = asyncio.Semaphore(3), list(nodes)
    for node in nodes:
        node.deadline, node.used = time.monotonic() + CHECK_SECONDS, 0

    async def one(contract):
        async with gate:
            return await _asset(nodes, adapter, read, end, no_opening, contract, adapter.symbol if contract is None else str(groups[contract][0]["asset"]), groups[contract])
    with localcontext() as ctx:
        ctx.prec = PRECISION
        done = await asyncio.gather(*(one(c) for c in order[:MAX_CHECKED]))
    assets, rest = [a for a, _ in done], order[MAX_CHECKED:]
    last = await governance._header(adapter, end)
    states = Counter(a["state"] for a in assets)
    out = [a for a in assets if a["out_count"]]
    report = {"title": TITLE, "report_version": REPORT_VERSION, "generated_at": now_iso(), "generated_by": str(user.get("email") or ""),
              "network": network, "address": address,
              "statement": f"Of {len(assets)} asset(s), {states['AGREES']} agree with the balance on the chain, {states['DIFFERENT']} differ and {states['NOT_CHECKABLE']} could not be checked."
              + (f" Of the {len(out)} that were paid out, {sum(a['state'] == 'AGREES' for a in out)} agree and {sum(a['state'] == 'DIFFERENT' for a in out)} differ." if out else "")
              + (f" {len(rest)} more token(s) were not checked: a report covers {MAX_CHECKED} assets, those with payments first." if rest else ""),
              "period": {**read["period"], "last_block": end, "last_time": ts_iso(last["time"]) if last else None},
              "sources": {"history": read["source"], "balances": ", ".join(n.endpoint["name"] for n in asked if n.used)},
              "assets": assets, "assets_not_checked": [{"asset": str(groups[c][0]["asset"])[:80], "contract": c, "rows": len(groups[c])} for c in rest],
              "entries": [e for _, rows in done for e in rows], "not_read": read["missing"], "left_out": dict(left), "limitations": list(CHECK_NOTES),
              "verification": "content_sha256 is the SHA-256 of this report as canonical JSON (keys sorted, no spaces) with content_sha256 set to an empty string.",
              "content_sha256": ""}
    report["content_sha256"] = digest(report)
    return report


def to_csv(report: dict) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["section", "field", "value"])
    for key in ("title", "report_version", "generated_at", "generated_by", "network", "address", "statement", "content_sha256", "verification"):
        w.writerow(["report", key, _cell(report[key])])
    for section in ("period", "sources", "left_out"):
        for key, value in report[section].items():
            for sub, item in (value.items() if isinstance(value, dict) else ((None, value),)):
                w.writerow([section, _cell(key + (f".{sub}" if sub else "")), _cell("" if item is None else item)])
    for section in ("not_read", "limitations"):
        for i, text in enumerate(report[section], 1):
            w.writerow([section, i, _cell(text)])
    for section, name in (("assets", "asset"), ("assets_not_checked", "asset_not_checked"), ("entries", "entry")):
        for i, row in enumerate(report[section], 1):
            for key, value in row.items():
                w.writerow([name, f"{i}.{key}", _cell("" if value is None else value)])
    return out.getvalue()


# ---------------------------------------------------------------- routes
NET, ADDRESS = governance.NET, governance.ADDRESS


@router.get("/{network}/treasury/{address}")
async def treasury_flows(network: str = NET, address: str = ADDRESS, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: flows(network, address, user.get("tenant_id", "default")))


@router.get("/{network}/treasury/{address}/reconciliation")
async def treasury_reconciliation(network: str = NET, address: str = ADDRESS, user=Depends(get_current_user)):
    """The report for the screen. The rows behind the sums are in the files."""
    report = await governance._metered(user, lambda: reconcile(network, address, user))
    return {**report, "entries": len(report["entries"])}


@router.get("/{network}/treasury/{address}/reconciliation/export")
async def export_reconciliation(network: str = NET, address: str = ADDRESS, format: Literal["csv", "json"] = Query("csv"), user=Depends(download_user)):
    report = await governance._metered(user, lambda: reconcile(network, address, user))
    body = (json.dumps(report, indent=2, ensure_ascii=False) if format == "json" else to_csv(report)).encode()
    file_sha256 = hashlib.sha256(body).hexdigest()
    with connect() as db:  # fail closed: no audit record, no download
        audit.record(db, "treasury.reconciliation_exported", actor=user, target_type="treasury", target_id=f"{network}:{report['address']}",
                     tenant_id=str(user.get("tenant_id") or "default"),
                     details={"format": format, "states": dict(Counter(a["state"] for a in report["assets"])), "last_block": report["period"]["last_block"],
                              "content_sha256": report["content_sha256"], "file_sha256": file_sha256})
    return Response(body, media_type="application/json" if format == "json" else "text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="amlpro-treasury-{network}-{report["address"][:10]}.{format}"',
        "X-Content-SHA256": file_sha256, "Cache-Control": "no-store"})
