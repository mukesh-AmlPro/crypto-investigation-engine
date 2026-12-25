"""Do the same wallets buy and sell again and again in one pool? (roadmap S7.17, the wash trading row of docs/TYPOLOGY_COVERAGE.md). Read only.

Read are the newest trades of a Uniswap V2 pair or V3 pool and who signed each. A wallet "goes round" when it bought and sold at least MIN_SIDES times each
and what it kept is at most KEPT percent of what it moved. Wash traders do this. So do arbitrage programs, market makers and people who trade for other
wallets, so the answer is a figure about the pool and never a verdict. One person with many wallets, each trading one way, is not found.
"""
import asyncio
import time
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.chains.base import ChainError, SourceUnavailable, now_iso, scaled, ts_iso
from app.intel import governance
from app.intel.contract_control import _log_base, _logs, topic
from app.intel.contract_forensics import RPC_LOG_WINDOW, _word_address
from app.intel.governance import ADDRESS, NET, plain
from app.intel.liquidity import _describe, _Reader
from app.intel.oracle_check import _words

router = APIRouter(prefix="/intel/defi", tags=["DeFi intelligence"])
SWAP = {"v2": topic("Swap(address,uint256,uint256,uint256,uint256,address)"), "v3": topic("Swap(address,address,int256,int256,uint160,uint128,int24)")}
MAX_TRADES, MAX_WINDOWS, PARALLEL, LOG_SECONDS, SIGNER_SECONDS, MAX_SHOWN = 240, 12, 6, 25, 35, 15
MIN_SIDES, KEPT, ENOUGH = 3, Decimal(5), 30
NOTES = (
    f"A wallet goes round here when it bought and sold at least {MIN_SIDES} times each and kept at most {KEPT}% of what it moved. The limits are documented, not calibrated.",
    "This is not proof of wash trading. Arbitrage programs and market makers do the same, and they are common in large pools.",
    "One person can use many wallets that each trade one way. That is not found here, so a low share does not show that the trading is genuine.",
    "The signer sent the transaction. A program can trade for other people.")


def decode(log, pool: dict, start: int, end: int) -> dict:
    """One trade as the pool's gain of each token (negative: paid out). ValueError when the record is not readable."""
    base = _log_base(log, {pool["address"]}, start, end)
    words = _words("0x" + base["data"], 4 if pool["kind"] == "v2" else 5) if base and base["topics"][0] == SWAP[pool["kind"]] else None
    if not words or len(base["topics"]) != 3:
        raise ValueError("unreadable")
    n = [int(w, 16) for w in words]
    gain = [n[0] - n[2], n[1] - n[3]] if pool["kind"] == "v2" else [v - (1 << 256) if v >> 255 else v for v in n[:2]]
    return {"block": base["block"], "log_index": base["log_index"], "tx_hash": base["tx_hash"], "gain": gain}


def rounds(trades: list[dict]) -> tuple[list[dict], list[int]]:
    """(one row per signer, volume of both tokens). Trades of one transaction count as one; what a transaction took and gave back at once is volume all the same."""
    people: dict[str, dict] = defaultdict(lambda: {"bought": 0, "sold": 0, "moved": [0, 0], "net": [0, 0]})
    by_tx: dict[str, list] = defaultdict(list)
    volume = [0, 0]
    for t in trades:
        by_tx[t["tx_hash"]].append(t)
        volume = [v + abs(g) for v, g in zip(volume, t["gain"])]
    for group in by_tx.values():
        p, total = people[group[0]["signer"]], [sum(t["gain"][i] for t in group) for i in (0, 1)]
        for i in (0, 1):
            p["moved"][i] += sum(abs(t["gain"][i]) for t in group)
            p["net"][i] -= total[i]
        within = {t["gain"][0] < 0 for t in group}
        p["bought"] += True in within  # the pool lost token0, so the signer's side got it
        p["sold"] += False in within
    rows = []
    for address, p in people.items():
        kept = Decimal(abs(p["net"][0])) * 100 / p["moved"][0] if p["moved"][0] else Decimal(100)
        rows.append({"address": address, **p, "kept_percent": kept, "round": min(p["bought"], p["sold"]) >= MIN_SIDES and kept <= KEPT})
    rows.sort(key=lambda r: (not r["round"], -r["moved"][0]))
    return rows, volume


async def trades(network: str, address: str, tenant_id: str = "default", adapter=None) -> dict:
    adapter, address, latest = await governance._contract(network, address, adapter)
    pool = await _describe(adapter, network, address)
    node, found, bad, start_read, error, deadline = _Reader(adapter), {}, 0, None, None, time.monotonic() + LOG_SECONDS
    end, size = latest, 200  # a large pool has thousands of trades in one full window, a small one has none in many blocks
    for _ in range(MAX_WINDOWS):
        left, start = deadline - time.monotonic(), max(0, end - size + 1)
        if left <= 0 or len(found) >= MAX_TRADES or end < 0:
            break
        try:
            logs = await asyncio.wait_for(_logs(node, address, [SWAP[pool["kind"]]], start, end), left)
        except (ChainError, ValueError, asyncio.TimeoutError) as exc:
            error = plain(str(exc), 200) or "the time limit was reached"
            break
        start_read = start
        for log in logs:
            try:
                t = decode(log, pool, start, end)
                found[t["block"], t["log_index"]] = t
            except (ValueError, TypeError, KeyError):
                bad += 1
        end, size = start - 1, min(size * 4, RPC_LOG_WINDOW)
    if start_read is None:
        raise SourceUnavailable(f"The pool's trades could not be read. {error or ''}".strip())
    newest = [found[k] for k in sorted(found, reverse=True)]
    hashes = list(dict.fromkeys(t["tx_hash"] for t in newest))[:MAX_TRADES]
    gate, until = asyncio.Semaphore(PARALLEL), time.monotonic() + SIGNER_SECONDS

    async def signer(tx):
        async with gate:
            left = until - time.monotonic()
            try:
                got = await asyncio.wait_for(node.rpc("eth_getTransactionByHash", [tx]), left) if left > 0 else None
                return _word_address(str(got["from"]).lower()[2:].rjust(64, "0")) if got and str(got["hash"]).lower() == tx else None
            except (ChainError, asyncio.TimeoutError, KeyError, TypeError, ValueError):
                return None
    who = dict(zip(hashes, await asyncio.gather(*(signer(h) for h in hashes))))
    used = [{**t, "signer": who[t["tx_hash"]]} for t in newest if who.get(t["tx_hash"])]
    people, volume = rounds(used)
    going = [p for p in people if p["round"]]
    share = format(Decimal(sum(p["moved"][0] for p in going)) * 100 / volume[0], ".1f") if volume[0] and len(used) >= ENOUGH else None
    facts, loaded = governance._facts(network, [p["address"] for p in people[:MAX_SHOWN]], tenant_id)
    span = [min((t["block"] for t in used), default=None), max((t["block"] for t in used), default=None)]
    times = await asyncio.gather(*(governance._header(node, b) for b in span)) if used else [None, None]
    amount = lambda raw, i: scaled(raw, pool["tokens"][i]["decimals"]) if pool["tokens"][i]["decimals"] is not None else None  # noqa: E731
    notes = []
    if len(used) < len(newest):
        notes.append(f"{len(newest) - len(used)} of the {len(newest)} trades found are left out: only the newest {MAX_TRADES} transactions are looked up, or their signer could not be read.")
    if bad:
        notes.append(f"{bad} event(s) could not be read and are not counted.")
    if error:
        notes.append(f"Older blocks were not read ({error}).")
    if not pool["factory_official"]:
        notes.append("The pool does not name an official Uniswap factory of this network, and its events may say anything.")
    if len(used) < ENOUGH:
        notes.append(f"Fewer than {ENOUGH} trades were read, which is too few for a share.")
    return {"network": network, "pool": {k: v for k, v in pool.items() if k != "tokens"}, "tokens": [{k: t[k] for k in ("address", "symbol", "decimals")} for t in pool["tokens"]],
            "trades": len(used), "transactions": len({t["tx_hash"] for t in used}), "signers": len(people), "from_block": span[0], "to_block": span[1],
            "from_time": ts_iso(times[0]["time"]) if times[0] else None, "to_time": ts_iso(times[1]["time"]) if times[1] else None, "volume": [amount(v, i) for i, v in enumerate(volume)],
            "going_round": len(going), "going_round_share_percent": share,
            "people": [{"address": p["address"], "bought": p["bought"], "sold": p["sold"], "moved": [amount(v, i) for i, v in enumerate(p["moved"])], "kept_percent": format(p["kept_percent"], ".2f"),
                        "round": p["round"], "facts": facts.get(p["address"])} for p in people[:MAX_SHOWN]],
            "sanctions_checked": loaded, "notes": notes + list(NOTES), "source": ", ".join(node.names) or adapter.source_name(), "retrieved_at": now_iso()}


@router.get("/{network}/round-trades/{address}")
async def round_trades(network: str = NET, address: str = ADDRESS, user=Depends(get_current_user)):
    return await governance._metered(user, lambda: trades(network, address, user.get("tenant_id", "default")))
