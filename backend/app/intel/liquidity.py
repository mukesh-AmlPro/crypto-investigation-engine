"""Liquidity taken out of one pool: how much, by whom and when (roadmap S5.9.01). Read only.

Read are Uniswap V2 pairs and V3 pools, and copies with the same events. A removal is a fact. It is never called a rug pull: moving liquidity to
another pool or price range looks the same on the chain.

Removals and additions of one transaction are taken together, because trading programs often add and remove the same liquidity at once (seen live:
69% of a large pair, many times a day). What came and left again within one block is counted apart and is not a removal.

The share is what was taken of the pool's own reserves just before. A V2 pair writes its reserves in the same transaction. A V3 pool does not, so
its token balances at the end of the block before are asked from a node that keeps old states. Blocks that were not read are named. The pool's
creation is the block in which its code appeared, and is confirmed by the factory's own event.
"""
import asyncio
import time
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.intel import governance, smart_account
from app.intel.contract_control import _log_base, _logs, _windows, topic
from app.intel.contract_forensics import RPC_LOG_WINDOW, _number, _word_address
from app.intel.defi import _official_pool_manager as _official
from app.intel.governance import ADDRESS, NET, _ask, _ask_all, plain
from app.intel.oracle_check import _held, _words

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
MAX_WINDOWS, MAX_READ, MAX_SHOWN, MAX_EVENTS, PARALLEL = 20, 40, 25, 20_000, 4
LOG_SECONDS, BIRTH_SECONDS, DETAIL_SECONDS = 35, 30, 30
LARGE = Decimal(10)  # percent of a reserve; documented, not calibrated
PASSING = Decimal("0.01")  # what stayed behind of liquidity that came and left at once
NODE_SECONDS = 4  # one try; most answers take half a second, and the next node is asked after it
V2 = {"add": topic("Mint(address,uint256,uint256)"), "remove": topic("Burn(address,uint256,uint256,address)")}
V3 = {"add": topic("Mint(address,address,int24,int24,uint128,uint256,uint256)"), "remove": topic("Burn(address,int24,int24,uint128,uint256,uint256)")}
SYNC = topic("Sync(uint112,uint112)")
CREATED = {"v2": topic("PairCreated(address,address,address,uint256)"), "v3": topic("PoolCreated(address,address,uint24,int24,address)")}
FACTORY = {"v2": "Uniswap V2 Factory", "v3": "Uniswap V3 Factory"}
NOTES = (
    "A removal is a fact about the pool, not proof of fraud. People also remove liquidity to move it to another pool or price range, to take fees or to stop.",
    f"\"Large\" means {LARGE}% or more of one of the pool's reserves at that moment. This limit is documented, not calibrated.",
    "Additions and removals of one transaction are taken together. What came and left again within one block is counted apart.",
    "The signer sent the transaction. The liquidity may belong to someone else, for example the users of a vault that the signer manages.",
    "Locked or burned pool shares are not checked here, so nothing is said about whether the rest can be removed.")
V3_NOTE = ("In a V3 pool a removal is booked first and paid out later, sometimes in another transaction. The amounts here are the booked ones, without fees. "
           "The pool's balance also holds fees and payouts that wait, so the share is slightly too low.")


class _Reader:
    """The network's public nodes in order, the one that answered last first. The shared ``rpc`` starts at the first node each time, and few nodes keep old blocks."""
    def __init__(self, adapter):
        self.adapter, self.first, self.names = adapter, {}, {}
        self.endpoints = list({e["url"]: e for e in [*adapter.rpc_endpoints, *getattr(adapter, "trace_endpoints", [])]}.values())

    async def rpc(self, method: str, params: list, cache: bool = True):
        why = "no node is set"
        for i in sorted(range(len(self.endpoints)), key=lambda i: i != self.first.get(method, 0)):
            ep = self.endpoints[i]
            try:
                data = await self.adapter.request("POST", ep["url"], params=ep["params"], json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                                  cache=False, source=ep["name"], timeout=NODE_SECONDS * (3 if method == "eth_getLogs" else 1), attempts=1)
            except ChainError as exc:
                why = str(exc)
                continue
            if isinstance(data, dict) and data.get("result") is not None and not data.get("error"):
                self.first[method], self.names[ep["name"]] = i, True
                return data["result"]
            why = str(data.get("error") if isinstance(data, dict) else "malformed answer")
        raise SourceUnavailable(plain(why, 200))


# ---------------------------------------------------------------- the pool
async def _describe(adapter, network: str, address: str) -> dict:
    names = ("token0()", "token1()", "factory()", "getReserves()", "slot0()", "fee()")
    (t0, t1, by, reserves, slot0, fee), failed = await _ask_all(adapter, address, [(n,) for n in names])
    tokens = [_word_address(t0), _word_address(t1)]
    kind = "v2" if _words(reserves, 3) else "v3" if _words(slot0, 7) and fee else None
    if None in tokens or kind is None:
        if failed:
            raise SourceUnavailable("The pool could not be read just now")
        raise ValueError("This contract does not answer like a Uniswap V2 pair or V3 pool. Pools inside one shared contract (Uniswap V4, Balancer) are not read here")
    meta = await asyncio.gather(*(adapter._token_meta(t) for t in tokens))
    held = [int(w, 16) for w in _words(reserves, 2)] if kind == "v2" else await asyncio.gather(*(_held(adapter, t, address, "latest") for t in tokens))
    official = _official(network, FACTORY[kind])
    factory = _word_address(by)
    return {"address": address, "kind": kind, "factory": factory, "factory_official": bool(official and factory == official["address"]),
            "tokens": [{"address": t, "symbol": plain(s, 20) or None, "decimals": d if d is not None and 0 <= d <= 36 else None, "raw_now": h}
                       for t, (s, d), h in zip(tokens, meta, held)]}


async def first_block(node, address: str, latest: int, seconds: float) -> int:
    """The block in which the contract's code appeared. ChainError when no public node gives the old states, or not in time."""
    deadline = time.monotonic() + seconds

    async def there(block):
        left = deadline - time.monotonic()
        try:
            if left > 0:
                state = smart_account.parse_code(await asyncio.wait_for(node.rpc("eth_getCode", [address, hex(block)]), left))[0]
                if state != "unknown":
                    return state == "contract"
                raise SourceUnavailable("a node gave an unreadable answer")
        except asyncio.TimeoutError:
            pass
        raise SourceUnavailable("the time limit was reached")
    low, high, step = 0, latest, 10_000  # no code at low, code at high
    while high - step > 0 and await there(high - step):  # most contracts that are asked about are young
        high, step = high - step, step * 8
    low = max(0, high - step)
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if await there(middle) else (middle, high)
    return high


async def _birth(adapter, pool: dict, latest: int) -> dict:
    """The block in which the code appeared, and who sent that transaction. ``block`` is None when no node gave old states."""
    out, address = {"block": None, "time": None, "tx_hash": None, "by": None, "reason": None}, pool["address"]
    try:
        high = await first_block(adapter, address, latest, BIRTH_SECONDS)
    except ChainError:
        return {**out, "reason": "no public node gave old states of this network, or not in time"}
    header = await governance._header(adapter, high)
    out.update(block=high, time=header and header["time"])
    for _ in range(2):  # a public node now and then does not answer once
        try:
            logs = await _logs(adapter, pool["factory"], [CREATED[pool["kind"]]], high, high)
            base = next((b for b in (_log_base(log, {pool["factory"]}, high, high) for log in logs) if b and address[2:] in b["data"].lower()), None)
            if base is None:
                return {**out, "reason": "the factory's event for this pool was not found, so who made it is unknown"}
            out["tx_hash"] = base["tx_hash"]
            out["by"] = _word_address(str((await adapter.rpc("eth_getTransactionReceipt", [base["tx_hash"]]))["from"]).lower()[2:].rjust(64, "0"))
            return out
        except (ChainError, ValueError, KeyError, TypeError):
            pass
    return {**out, "reason": "the transaction that made the pool could not be read, so who made it is unknown"}


# ---------------------------------------------------------------- events
def _decode(log, pool: dict, start: int, end: int) -> dict:
    """One addition or removal. ValueError when the record is not readable."""
    base = _log_base(log, {pool["address"]}, start, end)
    topics, events = base and base["topics"], V2 if pool["kind"] == "v2" else V3
    action = next((k for k, v in events.items() if base and v == topics[0]), None)
    words = _words("0x" + base["data"], len(base["data"]) // 64) if action else None
    need = {("v2", "add"): (2, 2, 0), ("v2", "remove"): (3, 2, 0), ("v3", "add"): (4, 4, 2), ("v3", "remove"): (4, 3, 1)}
    count, size, at = need[pool["kind"], action] if action else (0, 0, 0)
    if not action or len(topics) != count or not words or len(words) < size:
        raise ValueError("unreadable")
    v3 = pool["kind"] == "v3"
    return {"action": action, "block": base["block"], "log_index": base["log_index"], "tx_hash": base["tx_hash"], "raw": [int(words[at], 16), int(words[at + 1], 16)],
            "owner": _word_address(topics[1]) if v3 else None, "range": tuple(topics[2:4]) if v3 else None,
            "paid_to": _word_address(topics[2]) if not v3 and action == "remove" else None}


async def _events(adapter, pool: dict, low: int, top: int) -> dict:
    """Newest blocks first. ``from`` is the oldest block that was read completely, None when nothing was."""
    found, bad, first_read, error, deadline = {}, 0, None, None, time.monotonic() + LOG_SECONDS
    wanted = [list((V2 if pool["kind"] == "v2" else V3).values())]
    for start, end in _windows(low, top, MAX_WINDOWS):
        left = deadline - time.monotonic()
        if left <= 0 or len(found) > MAX_EVENTS:
            error = "the time limit was reached" if left <= 0 else "there are very many events"
            break
        logs = None
        for _ in range(2):  # a public node now and then does not answer once
            try:
                logs = await asyncio.wait_for(_logs(adapter, pool["address"], wanted, start, end), max(1, deadline - time.monotonic()))
                break
            except (ChainError, ValueError, asyncio.TimeoutError) as exc:
                error = plain(str(exc), 200) or "the time limit was reached"
        if logs is None:
            break
        error = None
        for log in logs:
            try:
                event = _decode(log, pool, start, end)
                found[event["block"], event["log_index"]] = event
            except (ValueError, TypeError, KeyError):
                bad += 1
        first_read = start
    return {"events": [found[k] for k in sorted(found)], "from": first_read, "unreadable": bad, "error": error}


# ---------------------------------------------------------------- one removal
def _groups(events: list[dict]) -> list[dict]:
    """Events that belong together: one transaction, and in a V3 pool also the same owner and price range within one block.
    ``raw`` is what left the pool (negative: what came in)."""
    where, parts = {}, []  # key -> part number; parts can be joined
    for e in events:
        keys = [("tx", e["tx_hash"])] + ([("range", e["block"], e["owner"], e["range"])] if e["range"] and any(e["raw"]) else [])
        old = sorted({where[k] for k in keys if k in where})
        at = old[0] if old else len(parts)
        if not old:
            parts.append([])
        for other in old[1:]:
            parts[at] += parts[other]
            parts[other] = []
            where = {k: at if v == other else v for k, v in where.items()}
        parts[at].append(e)
        where.update(dict.fromkeys(keys, at))
    out = []
    for part in filter(None, parts):
        part.sort(key=lambda e: e["log_index"])
        outs, ins = ([e for e in part if e["action"] == a and any(e["raw"])] for a in ("remove", "add"))
        gone = [sum(e["raw"][i] for e in outs) for i in (0, 1)]
        net = [g - sum(e["raw"][i] for e in ins) for i, g in enumerate(gone)]
        last = (outs or part)[-1]
        out.append({**{k: last[k] for k in ("block", "log_index", "tx_hash", "owner", "paid_to")}, "raw": net, "removes": len(outs), "adds": len(ins),
                    "settled": [g - sum(e["raw"][i] for e in ins if e["log_index"] < last["log_index"]) for i, g in enumerate(gone)],  # up to the last removal
                    "passing": bool(outs and ins) and all(abs(n) <= g * PASSING for n, g in zip(net, gone))})
    return out


def _reserves_after(event: dict, receipt: dict, pool: str) -> list[int] | None:
    """V2: the pair writes Sync (its reserves after) just before each Burn."""
    sync = None
    for log in receipt.get("logs") or []:
        if str(log.get("address") or "").lower() != pool or (_number(log.get("logIndex")) or 0) >= event["log_index"]:
            continue
        topics = log.get("topics") or []
        sync = _words(str(log.get("data")), 2) if topics and str(topics[0]).lower() == SYNC else sync
    return [int(word, 16) for word in sync] if sync else None


async def _detail(node, pool: dict, event: dict, crowded: bool) -> dict:
    """Signer and share. Each part that cannot be read stays None with the reason."""
    out, why = {"signer": None, "share_percent": None, "shares": [None, None], "share_unknown": None}, None
    try:
        receipt = await node.rpc("eth_getTransactionReceipt", [event["tx_hash"]])
        if not isinstance(receipt, dict) or str(receipt.get("transactionHash")).lower() != event["tx_hash"]:
            raise ValueError
        out["signer"] = _word_address(str(receipt["from"]).lower()[2:].rjust(64, "0"))
    except (ChainError, ValueError, KeyError, TypeError):
        receipt, why = None, "the transaction's receipt could not be read"
    before = None
    if pool["kind"] == "v2":
        if receipt:
            try:
                after = _reserves_after(event, receipt, pool["address"])
            except (ValueError, TypeError, AttributeError):
                after = None
            before = [a + n for a, n in zip(after, event["settled"])] if after else None
            why = None if before else "the pair wrote no reserves with this removal"
    elif crowded:
        why = "others added liquidity in the same block, so the balance just before is not known"
    else:
        before = await asyncio.gather(*(_held(node, t["address"], pool["address"], hex(event["block"] - 1)) for t in pool["tokens"]))
        why = "no node gave the pool's balances for the block before" if None in before else None
        before = None if None in before else before
    if before:
        shares = [None if had <= 0 else max(Decimal(0), Decimal(net) * 100 / had) for net, had in zip(event["raw"], before)]
        if any(s is not None and s > 100 for s in shares):
            why = "more was taken than the pool held a block earlier, so other transactions in the same block changed it"
        elif any(s is not None for s in shares):
            out["shares"] = [None if s is None else format(s, ".4f") for s in shares]
            out["share_percent"] = format(max(s for s in shares if s is not None), ".4f")
        else:
            why = "the pool held nothing before"
    return {**out, "share_unknown": why if out["share_percent"] is None else None}


def _pick(removals: list[dict], limit: int) -> list[dict]:
    """The largest removals by either token; a removal of one token only counts by that token."""
    order = [sorted(range(len(removals)), key=lambda i: -removals[i]["raw"][side]) for side in (0, 1)]
    chosen = list(dict.fromkeys(i for pair in zip(*order) for i in pair))[:limit]
    return [removals[i] for i in sorted(chosen)]


# ---------------------------------------------------------------- together
async def removals(network: str, address: str, tenant_id: str = "default", before: int | None = None, adapter=None) -> dict:
    adapter, address, latest = await governance._contract(network, address, adapter)
    top = latest if before is None else min(before, latest)
    pool = await _describe(adapter, network, address)
    node = _Reader(adapter)
    birth = await _birth(node, pool, latest)
    born = birth["block"]
    first = born if born is not None and birth["tx_hash"] and born <= top else 0  # nothing can be older than a confirmed creation
    read = await _events(node, pool, first, top)
    start = read["from"]
    if start is None:
        raise SourceUnavailable(f"The pool's events could not be read, so its removals are unknown. {read['error'] or ''}".strip())
    whole = start == first
    early = born + MAX_WINDOWS * RPC_LOG_WINDOW - 1 if born is not None else None  # reading up to here covers the pool's first blocks
    groups = _groups(read["events"])
    passing = [g for g in groups if g["passing"]]
    taken = [g for g in groups if g["removes"] and not g["passing"] and max(g["raw"]) > 0]  # a V3 removal of nothing only collects fees
    came = defaultdict(int)
    for g in groups:
        came[g["block"]] += min(g["raw"]) < 0 and not g["passing"]
    looked, gate, deadline = _pick(taken, MAX_READ), asyncio.Semaphore(PARALLEL), time.monotonic() + DETAIL_SECONDS

    async def detail(event):
        async with gate:
            left = deadline - time.monotonic()
            try:
                if left > 0:
                    return await asyncio.wait_for(_detail(node, pool, event, came[event["block"]] > (min(event["raw"]) < 0)), left)
            except asyncio.TimeoutError:
                pass
            return {"signer": None, "share_percent": None, "shares": [None, None], "share_unknown": "the time limit was reached"}
    rows = [{**e, **d} for e, d in zip(looked, await asyncio.gather(*(detail(e) for e in looked)))]
    rows.sort(key=lambda r: (r["share_percent"] is None, -Decimal(r["share_percent"] or 0), -r["raw"][1]))
    shown = rows[:MAX_SHOWN]
    blocks = list(dict.fromkeys(r["block"] for r in shown))

    async def stamp(block):
        async with gate:
            return await governance._header(node, block)
    times = dict(zip(blocks, await asyncio.gather(*(stamp(b) for b in blocks))))
    amount = lambda raw, i: scaled(raw, pool["tokens"][i]["decimals"]) if raw is not None and pool["tokens"][i]["decimals"] is not None else None
    out_rows = []
    for r in shown:
        when = times[r["block"]] and times[r["block"]]["time"]
        out_rows.append({k: r[k] for k in ("block", "tx_hash", "signer", "owner", "paid_to", "removes", "adds", "share_percent", "shares", "share_unknown")} | {
            "timestamp": ts_iso(when) if when else None, "amounts": [amount(v, i) for i, v in enumerate(r["raw"])], "raw_amounts": [str(v) for v in r["raw"]],
            "large": None if r["share_percent"] is None else Decimal(r["share_percent"]) >= LARGE,
            "seconds_after_creation": when - birth["time"] if when and birth["time"] else None,
            "blocks_after_creation": r["block"] - born if born is not None and r["block"] >= born else None,
            "by_creator": None if None in (birth["by"], r["signer"]) else birth["by"] == r["signer"]})
    signers = defaultdict(lambda: {"removals": 0, "raw": [0, 0]})
    for r in rows:
        if r["signer"]:
            signers[r["signer"]]["removals"] += 1
            signers[r["signer"]]["raw"] = [a + b for a, b in zip(signers[r["signer"]]["raw"], (max(0, v) for v in r["raw"]))]
    moved = [g["raw"] for g in groups if not g["passing"]]
    sums = {name: [sum(max(0, sign * raw[i]) for raw in moved) for i in (0, 1)] for name, sign in (("removed", 1), ("added", -1))}
    people = sorted(signers.items(), key=lambda kv: -max(v / s if s else 0 for v, s in zip(kv[1]["raw"], sums["removed"])))[:MAX_SHOWN]
    facts, loaded = governance._facts(network, [a for a, _ in people], tenant_id)
    notes = []
    if not whole:
        notes.append(f"Blocks before {start} were not read" + (f" ({read['error']})" if read["error"] else "") + ". Whether liquidity was removed there is unknown.")
    if top < latest:
        notes.append(f"Blocks after {top} are not part of this answer.")
    if read["unreadable"]:
        notes.append(f"{read['unreadable']} event(s) could not be read and are not counted.")
    if birth["reason"]:
        notes.append(f"Creation: {birth['reason']}.")
    if not pool["factory_official"]:
        notes.append("The pool does not name an official Uniswap factory of this network. It can be a copy or another exchange, and its events may say anything.")
    if len(taken) > len(rows):
        notes.append(f"{len(taken) - len(rows)} smaller removals (by amount) were counted, but their signer and share were not looked up.")
    if len(rows) > len(shown):
        notes.append(f"{len(rows) - len(shown)} more removals were looked up and are only in the sums per signer.")
    if not loaded:
        notes.append("No sanctions list is loaded, so the signers were not checked against one.")
    return {"network": network, "pool": {k: v for k, v in pool.items() if k != "tokens"}, "tokens": [
                {**{k: t[k] for k in ("address", "symbol", "decimals")}, "held_now": amount(t["raw_now"], i), "removed": amount(sums["removed"][i], i),
                 "added": amount(sums["added"][i], i)} for i, t in enumerate(pool["tokens"])],
            "created": {**birth, "time": ts_iso(birth["time"]) if birth["time"] else None}, "read": {"from_block": start, "to_block": top, "whole_life": whole and top == latest},
            "older_before": None if whole else start - 1, "first_blocks_before": early if early is not None and not whole and early < top else None, "removals_total": len(taken), "additions_total": sum(g["adds"] > 0 and not g["removes"] for g in groups), "passing_total": len(passing), "looked_up": len(rows),
            "large_total": sum(r["share_percent"] is not None and Decimal(r["share_percent"]) >= LARGE for r in rows),
            "share_unknown_total": sum(r["share_percent"] is None for r in rows), "removals": out_rows,
            "signers": [{"address": a, "removals": v["removals"], "amounts": [amount(x, i) for i, x in enumerate(v["raw"])], "is_creator": None if not birth["by"] else a == birth["by"],
                         "facts": facts.get(a)} for a, v in people], "signers_total": len(signers), "sanctions_checked": loaded,
            "large_percent": str(LARGE), "notes": notes + ([V3_NOTE] if pool["kind"] == "v3" else []) + list(NOTES), "source": ", ".join(node.names) or adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/{network}/liquidity/{address}")
async def liquidity_removals(network: str = NET, address: str = ADDRESS, before: int | None = Query(None, ge=0, lt=1 << 53), user=Depends(get_current_user)):
    return await governance._metered(user, lambda: removals(network, address, user.get("tenant_id", "default"), before))
