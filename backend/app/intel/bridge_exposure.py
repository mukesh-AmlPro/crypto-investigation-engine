"""Exposure that goes on behind a bridge, on the other network (roadmap S7.16). Read only.

A wallet's bridge transfers are looked up one by one. Only where the two sides carry the same message ID from the operator's documented contracts (crosschain: "High", basis
"message ID") is the other side read: who received the money there, and what that address sent on afterwards in the same asset, by category. For money that came in through
Across the same is done backwards. These rows stand by themselves. They are never added to the direct share, where the same transfers already count as "service".

Every amount behind the bridge is an upper bound: at most what arrived, and at most what the address sent on. Transfers that reach one address are taken together, so nothing
counts twice. A bridge transfer without a matched ID stays "unknown beyond the bridge".
"""
import asyncio
import time
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.auth import get_current_user
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled
from app.chains.evm_config import EVM_CONFIG
from app.chains.registry import UnknownNetwork, get_adapter
from app.db import connect
from app.intel import bridge_ids as ids, crosschain, sanctions
from app.intel.burn_addresses import is_burn
from app.intel.contract_forensics import _number
from app.intel.exposure_breakdown import category
from app.intel.forensic_report import _amount, _time
from app.intel.historical_balance import block_at
from app.intel.labels import labels_for
from app.intel.liquidity import _Reader
from app.intel.one_click import metered
from app.intel.poisoning import is_noise
from app.intel.profile import collect_history

router = APIRouter(prefix="/intel", tags=["Investigation intelligence"])
PAGES, FAR_PAGES, MAX_TX, PARALLEL, SECONDS, EARLY = 3, 2, 8, 3, 120, 60
SEARCH = ((1_500, 0), (8_000, 1_500))  # (blocks, blocks after the source transfer): most arrivals come within minutes
NETWORK_OF = {config[2]: name for name, config in EVM_CONFIG.items()}  # chain ID -> network
BEYOND = "unknown beyond the bridge"
NOTES = (
    "Amounts behind a bridge are upper bounds. They do not show that the same coins were sent on, because an address can hold other money too.",
    "The direct share of this wallet already counts these transfers, as \"service\". Do not add the two.",
    "A matched message ID ties the two bridge messages together. It does not show that one person controls both addresses.",
    "Looked up: Across, deposits to OP Mainnet and Arbitrum One, and the Wormhole Token Bridge. Circle CCTP v2 has no ID that both sides share, and LayerZero deliveries and withdrawals to Ethereum cannot be searched with a few "
    "free requests, so they stay unknown here.")


def _known(network: str) -> dict[str, str]:
    """Contracts of the bridges whose IDs are read; they count as bridges also without a label."""
    named = {ids.ACROSS_SPOKE.get(network): "Across", (ids.WORMHOLE_NETWORKS.get(network) or (0, None))[1]: "Wormhole Token Bridge"}
    if network == "ethereum":
        named.update({ids.ARB_INBOX: "Arbitrum One bridge", **{p: "OP-stack portal" for p in ids.OP_PORTAL.values()}})
    return {a: n for a, n in named.items() if a}


def _search(event: dict, network: str) -> dict | None:
    """Where the other side of one bridge event can be found: its transaction itself, or a log search. None when this protocol cannot be looked up."""
    pad = lambda n: f"0x{n:064x}"
    if event["protocol"] == ids.OP_DEPOSIT and event["kind"] == "sent" and event["id"]:
        return {"network": event["l2"], "tx": event["id"]}
    if event["protocol"] == ids.ARB_DEPOSIT and event["kind"] == "sent" and event["id"]:
        return {"network": "arbitrum-one", "tx": event["id"], "ticket": event.get("message_type") == 9}
    if event["protocol"] == ids.ACROSS:
        chain, number = (int(x) for x in (event["id"].split()[2], event["id"].split()[4]))
        far = NETWORK_OF.get(event["to_chain"] if event["kind"] == "sent" else chain)
        if far not in ids.ACROSS_SPOKE:
            return None
        topics = [ids.T_FILLED, pad(chain), pad(number)] if event["kind"] == "sent" else [ids.T_DEPOSITED, pad(ids._chain_id(network)), pad(number)]
        return {"network": far, "address": ids.ACROSS_SPOKE[far], "topics": topics, "back": event["kind"] != "sent"}
    if event["protocol"] == ids.WORMHOLE and event["kind"] == "sent" and event["to_domain"]:
        far = next((n for n, w in ids.WORMHOLE_NETWORKS.items() if w[2] == event["to_domain"]), None)
        part = event["id"].split()  # chain 2 emitter 0x.. sequence 5
        return far and {"network": far, "address": ids.WORMHOLE_NETWORKS[far][1], "topics": [ids.T_WH_REDEEMED, pad(int(part[1])), part[3], pad(int(part[5]))], "back": False}
    return None


async def _find(where: dict, moment: int) -> str | None:
    """The transaction on the other network. None: not found in the blocks that were read."""
    node = _Reader(get_adapter(where["network"]))
    if "tx" in where:
        if where.get("ticket"):  # the ticket is created in one transaction and carried out in another
            receipt = await node.rpc("eth_getTransactionReceipt", [where["tx"]]) or {}
            for log in receipt.get("logs") or []:
                if str(log.get("address")).lower() == ids.ARB_RETRYABLE and str(log["topics"][0]).lower() == ids.T_ARB_REDEEM:
                    return log["topics"][2]
            return None
        return where["tx"]
    latest = _number(await node.rpc("eth_blockNumber", [])) or 0
    start = (await block_at(node, moment, latest))["block"]
    for size, skip in SEARCH:
        first, last = (start - skip - size, start - skip + EARLY) if where["back"] else (start + skip - EARLY, start + skip + size)  # clocks of two networks differ a little
        if first > latest:
            break
        logs = await node.rpc("eth_getLogs", [{"address": where["address"], "topics": where["topics"], "fromBlock": hex(max(0, first)), "toBlock": hex(min(latest, last))}])
        found = {str(log["transactionHash"]).lower() for log in logs or [] if isinstance(log, dict) and log.get("transactionHash") and not log.get("removed")}
        if len(found) == 1:
            return found.pop()
        if found:
            return None  # one ID in two transactions names neither
    return None


def _party(event: dict, side: dict) -> tuple[str, str | None, Decimal | None] | None:
    """(address, token contract or None for the own coin, amount) at the far end; None when more than one address gained there."""
    if event["protocol"] == ids.ACROSS:
        token_in, token_out, amount_in, amount_out, depositor, recipient = event["match"]
        who, token, raw = (recipient, token_out, amount_out) if event["kind"] == "sent" else (depositor, token_in, amount_in)
        if any(who[:12]) or any(token[:12]) or not any(token):
            return None
        return "0x" + who[12:].hex(), "0x" + token[12:].hex(), Decimal(int.from_bytes(raw, "big"))
    net = defaultdict(Decimal)
    for t in side["transfers"]:
        if t.get("kind") in ("nft", "multi_token") or _amount(t.get("amount")) is None:
            continue
        for a, sign in ((t.get("from_address"), -1), (t.get("to_address"), 1)):
            if a and not is_burn(side["network"], a):
                net[a.lower(), (t.get("contract") or "").lower() or None] += sign * _amount(t["amount"])
    gained = [(a, c, v) for (a, c), v in net.items() if v > 0]
    return gained[0] if len(gained) == 1 else None


async def _follow(network: str, tx: dict, way: str, tenant_id: str) -> dict:
    """One bridge transaction of the wallet: the other side when the message ID matches, or why it is unknown."""
    out = {"tx_hash": tx["tx_hash"], "timestamp": tx["timestamp"], "amount": tx["amount"], "asset": tx["asset"], "bridge": tx["bridge"], "protocol": None, "message_id": None, "far": None, "reason": None}
    receipt = await crosschain._receipt_ids(get_adapter(network), network, tx["tx_hash"])
    if receipt is None or receipt["receipt"] != "ok":
        return {**out, "reason": "the receipt could not be read" if receipt else "message IDs are read on EVM networks only"}
    events = [e for e in receipt["events"] if e["kind"] == ("sent" if way == "out" else "done") and e.get("id")]
    usable = [(e, w) for e in events if (w := _search(e, network))]
    if len(usable) != 1:
        kinds = sorted({e["protocol"] for e in receipt["events"]})
        return {**out, "protocol": ", ".join(kinds) or None, "reason": "more than one message in this transaction" if len(usable) > 1 else
                "the other side of this kind of message cannot be looked up here" if kinds else "no message ID from a documented bridge contract"}
    event, where = usable[0]
    out.update(protocol=event["protocol"], message_id=event["id"])
    try:
        get_adapter(where["network"])
    except UnknownNetwork:
        return {**out, "reason": f"the money went to {where['network']}, a network that AMLPro does not read" if way == "out" else f"the money came from {where['network']}, a network that AMLPro does not read"}
    moment = _time(tx["timestamp"])
    if moment is None:
        return {**out, "reason": "the transfer has no time"}
    far_tx = await _find(where, int(moment.timestamp()))
    if not far_tx:
        return {**out, "reason": f"no transaction with this message ID was found on {where['network']} in the blocks that were read"}
    ends = (network, tx["tx_hash"], where["network"], far_tx)
    link = await crosschain.correlate(*(ends if way == "out" else ends[2:] + ends[:2]), tenant_id)
    if link["correlation_confidence"] != "High" or link["basis"] != "message ID":
        return {**out, "reason": f"the two sides were compared, but not matched by message ID ({link['correlation_confidence']})"}
    side = link["destination" if way == "out" else "source"]
    party = _party(event, side)
    if party is None:
        return {**out, "far": None, "reason": f"matched on {where['network']}, but it is not clear which address received the money", "far_tx": far_tx, "far_network": where["network"]}
    address, token, amount = party
    adapter = get_adapter(where["network"])
    symbol, decimals = await adapter._token_meta(token) if token else (adapter.symbol, 18)
    if event["protocol"] == ids.ACROSS:
        amount = _amount(scaled(str(int(amount)), decimals)) if decimals is not None else None
    if amount is None:
        return {**out, "reason": f"matched on {where['network']}, but the amount there is not known"}
    return {**out, "far": {"network": where["network"], "tx_hash": far_tx, "timestamp": side["timestamp"], "address": address, "token": token, "asset": symbol, "amount": amount}}


async def _beyond(group: list[dict], way: str, tenant_id: str) -> dict:
    """What the address on the other network did with (or before) the money, by category, never more than what crossed."""
    far, crossed = group[0]["far"], sum(x["far"]["amount"] for x in group)
    network, address = far["network"], far["address"]
    adapter = get_adapter(network)
    moments = [t for x in group if (t := _time(x["far"]["timestamp"]))]
    out = {"network": network, "address": address, "asset": far["asset"], "token": far["token"], "crossed": crossed, "transfers": group, "categories": [], "not_seen": None, "history": "read", "labels": []}
    text = lambda v: format(v.normalize(), "f")
    share = lambda v: str(round(100 * v / crossed, 2)) if crossed else None
    with connect() as db:
        own = labels_for(db, network, [address], tenant_id).get(address, [])
        loaded = sanctions.dataset_available(db)
        listed = sanctions.screen_address(db, network, address)["classification"] if loaded else None
    out["labels"], out["sanctions_checked"] = [x["label"] for x in own][:3], loaded
    here = category(own, listed)
    if here != "unknown":  # the money arrived at (or came from) a known place: the way ends there
        out["categories"] = [{"category": here, "at_most": text(crossed), "share_percent": share(crossed), "names": out["labels"]}]
        out["not_seen"] = "0"
    elif not moments:
        out.update(history="not read: the transfer on the other network has no time", not_seen=text(crossed))
    else:
        edge = min(moments) if way == "out" else max(moments)
        items, coverage = await collect_history(adapter, address, FAR_PAGES)
        reached = coverage.get("complete_history") or any((t := _time(i.get("timestamp"))) and t <= edge for i in items)
        if not coverage["pages_fetched"]:
            out["history"] = f"not read: {coverage['history_error'] or 'the source gave nothing'}"
        elif not (reached if way == "out" else coverage.get("complete_history")):
            out["history"] = "only the newest part was read, so more can have moved"
        native = far["token"] is None or str(far["asset"] or "").upper() == f"W{adapter.symbol}".upper()  # bridges pay out the wrapped coin as the coin itself
        same = lambda i: (i.get("contract") or "").lower() == (far["token"] or "") or (native and not i.get("contract"))
        slack = timedelta(minutes=1)
        rows = [i for i in items if i.get("direction") == way and not is_noise(i) and same(i) and _amount(i.get("amount")) and (t := _time(i.get("timestamp"))) and (t >= edge - slack if way == "out" else t <= edge + slack)]
        other = lambda i: i["to_address"] if way == "out" else i["from_address"]
        names = list({other(i) for i in rows if other(i)})
        with connect() as db:
            labels = labels_for(db, network, names, tenant_id)
            screens = {a: sanctions.screen_address(db, network, a)["classification"] for a in names} if loaded else {}
        totals, named = defaultdict(Decimal), defaultdict(set)
        for i in rows:
            c = category(labels.get(other(i), []), screens.get(other(i)))
            totals[c] += _amount(i["amount"])
            named[c].update(x["label"] for x in labels.get(other(i), [])[:1])
        out["categories"] = [{"category": c, "at_most": text(min(v, crossed)), "share_percent": share(min(v, crossed)), "names": sorted(named[c])[:3]} for c, v in sorted(totals.items(), key=lambda kv: (kv[0] == "unknown", -kv[1]))]
        out["not_seen"] = text(max(Decimal(0), crossed - sum(totals.values())))
    out["crossed"] = text(crossed)
    out["transfers"] = [{**x, "far": {**x["far"], "amount": text(x["far"]["amount"])}} for x in group]
    return out


async def expose(network: str, address: str, way: str, tenant_id: str = "default") -> dict:
    adapter = get_adapter(network)
    address = adapter.validate(address)
    items, coverage = await collect_history(adapter, address, PAGES)
    if not coverage["pages_fetched"]:
        raise SourceUnavailable(coverage["history_error"] or "The history source gave nothing")
    side, known = "to_address" if way == "out" else "from_address", _known(network)
    moves = [t for t in items if t.get("direction") == way and not is_noise(t) and t.get("tx_hash") and t.get(side) and _amount(t.get("amount"))]
    with connect() as db:
        labels = labels_for(db, network, list({t[side] for t in moves}), tenant_id)
    name = lambda a: next((x["label"] for x in labels.get(a, []) if x.get("category") == "bridge"), None) or known.get(a.lower())
    found = {}
    for t in moves:
        if name(t[side]):
            row = found.setdefault((t["tx_hash"], t.get("contract") or "", t.get("asset")), {"tx_hash": t["tx_hash"], "timestamp": t.get("timestamp"), "asset": t.get("asset"), "contract": t.get("contract"), "bridge": name(t[side]), "amount": Decimal(0)})
            row["amount"] += _amount(t["amount"])
    rows = sorted(found.values(), key=lambda r: str(r["timestamp"] or ""), reverse=True)
    twice = {h for h in (r["tx_hash"] for r in rows) if sum(r["tx_hash"] == h for r in rows) > 1}
    end, gate = time.monotonic() + SECONDS, asyncio.Semaphore(PARALLEL)

    async def one(row):
        async with gate:
            left = end - time.monotonic()
            try:
                if row["tx_hash"] in twice:
                    return {**row, "far": None, "reason": "two assets crossed in this transaction, so they cannot be told apart"}
                if left > 0:
                    return await asyncio.wait_for(_follow(network, row, way, tenant_id), left)
                raise asyncio.TimeoutError
            except asyncio.TimeoutError:
                return {**row, "far": None, "reason": "the time limit was reached"}
            except ChainError as exc:
                return {**row, "far": None, "reason": f"not read: {str(exc)[:150]}"}
    looked = await asyncio.gather(*(one(r) for r in rows[:MAX_TX])) + [{**r, "far": None, "reason": f"above the limit of {MAX_TX} transfers"} for r in rows[MAX_TX:]]
    groups = defaultdict(list)
    for r in looked:
        if r["far"]:
            groups[r["far"]["network"], r["far"]["address"], r["far"]["token"]].append(r)
    behind = []
    for group in groups.values():
        try:
            behind.append(await asyncio.wait_for(_beyond(group, way, tenant_id), max(1.0, end - time.monotonic())))
        except (asyncio.TimeoutError, ChainError):
            for r in group:
                r.update(far=None, reason="matched, but the other network was not read in time")
    text = lambda v: format(v.normalize(), "f")
    share = lambda v, total: str(round(100 * v / total, 2)) if total else None
    totals = defaultdict(lambda: {"all": Decimal(0), "matched": Decimal(0), "moved": Decimal(0), "transfers": 0, "matched_transfers": 0})
    label = lambda t: (t.get("asset"), t.get("contract") or None)
    for t in moves:
        totals[label(t)]["moved"] += _amount(t["amount"])
    for row, r in zip(rows, looked):
        s = totals[label(row)]
        s["all"] += row["amount"]
        s["transfers"] += 1
        s["matched"] += row["amount"] if r["far"] else 0
        s["matched_transfers"] += bool(r["far"])
    clean = lambda r: {**{k: r.get(k) for k in ("tx_hash", "timestamp", "asset", "bridge", "protocol", "message_id", "reason")}, "amount": text(r["amount"])}
    for b in behind:
        b["transfers"] = [{**clean(x), "far": x["far"]} for x in b["transfers"]]
    return {"network": network, "address": address, "way": way, "assets": [{"asset": a, "contract": c, "bridged": text(s["all"]), "bridged_share_of_direct_percent": share(s["all"], s["moved"]), "transfers": s["transfers"], "matched": text(s["matched"]), "matched_percent": share(s["matched"], s["all"]),
                        "matched_transfers": s["matched_transfers"], "unknown_beyond": text(s["all"] - s["matched"]), "unknown_percent": share(s["all"] - s["matched"], s["all"])} for (a, c), s in totals.items() if s["transfers"]],
            "behind": behind, "unmatched": [clean(r) for r in looked if not r["far"]][:50], "bridge_transfers": len(rows), "whole_history": bool(coverage.get("complete_history")), "history_problem": coverage["history_error"],
            "denominator": f"\"Bridged\" is all {'outgoing' if way == 'out' else 'incoming'} value of one asset that went {'to' if way == 'out' else 'through'} a known bridge in what was read. Shares behind a bridge are shares of what crossed in that row.", "notes": list(NOTES), "beyond": BEYOND,
            "source": ", ".join(coverage["sources"]), "retrieved_at": now_iso()}


class BridgeExposureIn(BaseModel):
    model_config = {"extra": "forbid"}
    network: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    address: str = Field(min_length=2, max_length=130)
    way: str = Field(default="out", pattern="^(in|out)$")


@router.post("/bridge-exposure")
async def bridge_exposure(payload: BridgeExposureIn, user=Depends(get_current_user)):
    return await metered(user, lambda: expose(payload.network, payload.address.strip(), payload.way, user.get("tenant_id", "default")))
