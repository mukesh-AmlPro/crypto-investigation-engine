"""Can a few explainable signals tell theft wallets from ordinary ones on Ethereum? (roadmap S7.18.03, S13.8.05, S13.8.02)

Public data, no key. Nobody picks a wallet by hand. Every list is in SHA-256 order of the lower-case address:
  positives  Ethereum addresses of the official FBI packs (Bybit 2025, Binance 2026) and of US forfeiture complaints
  ordinary   senders and receivers of one block that are not contracts and sent fewer than 50 transactions. Nobody checked who they are
  busy       the same block, at least 50 sent transactions
The block is the one with most transactions among 20 blocks that start 1,000 below the newest. Wallets 1, 3, 5 ... of a list are the design
half, 2, 4, 6 ... the final half; that is settled before any history is read. The history is what the wallet page reads first: two pages.
Run: export AMLPRO_SOURCE_ETHEREUM_HISTORY_KIND=etherscan AMLPRO_SOURCE_ETHEREUM_HISTORY_URL=https://api.routescan.io/v2/network/mainnet/evm/1/etherscan/api
  PYTHONPATH=. python scripts/theft_signals.py pick --work DIR          choose the wallets
  PYTHONPATH=. python scripts/theft_signals.py read design --work DIR   read one half (again: only what is missing)
  PYTHONPATH=. python scripts/theft_signals.py measure design --work DIR --out ../docs/benchmarks/theft_signals.json
then the same two steps once with "final". The final half stays closed until the design half was measured with the same signals.
"""
import argparse
import asyncio
import hashlib
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import combinations, zip_longest
from pathlib import Path

from app.chains import base
from app.chains.registry import get_adapter
from app.intel.poisoning import is_noise
from app.intel.profile import collect_history
from app.intel.wallet_time import _amount, _when

PACKS = {"official_fbi_bybit_2025": "theft", "official_fbi_binance_2026": "theft", "official_us_forfeiture": "scam"}
HALVES, BUSY, PER_HALF, PAGES = ("design", "final"), 50, 50, 2
MIN_WALLETS = 20  # wallets read per group and half; with fewer, one wallet is more than the 5% that is allowed
KEEP = ("tx_hash", "timestamp", "block", "from_address", "to_address", "amount", "asset", "contract", "kind", "direction", "status", "flags")
base.HOST_MIN_INTERVAL["api.routescan.io"] = 1.1  # it answers 429 to faster keyless use


# Signals. Each takes (rows, complete) and returns the transactions that show the pattern, or []. rows: real dated transfers, oldest first.
# "Large" and "real" have no price behind them: they are amounts of the network's coin (also wrapped or staked) and of listed dollar coins.
COIN, DOLLAR = {"ETH", "WETH", "STETH", "WSTETH", "CMETH", "METH"}, {"USDT", "USDC", "DAI"}
LARGE, REAL = (Decimal(10), Decimal(25000)), (Decimal("0.01"), Decimal(10))
HOUR, DAY = timedelta(hours=1), timedelta(days=1)


def _over(t: dict, limits: tuple) -> bool:
    asset, flags = str(t.get("asset") or "").upper(), t.get("flags") or ()
    if "unlisted_token_contract" in flags or (asset == "ETH" and t.get("contract")):
        return False
    return asset in COIN and t["value"] >= limits[0] or asset in DOLLAR and t["value"] >= limits[1]


def rows_of(items: list[dict]) -> list[dict]:
    """Rows in which something of value moved: spam, failed rows and crumbs that strangers send are left out."""
    rows = []
    for t in items:
        at, value = _when(t.get("timestamp")), _amount(t.get("amount"))
        if at and value and t.get("direction") in ("in", "out") and not is_noise(t):
            row = {**t, "at": at, "value": value, "asset": str(t.get("asset") or "?"), "other": t.get("from_address" if t["direction"] == "in" else "to_address")}
            if t.get("kind") == "token" and row["asset"].upper() not in COIN | DOLLAR or _over(row, REAL):
                rows.append(row)
    return sorted(rows, key=lambda t: t["at"])


def _hashes(rows) -> list[str]:
    return list(dict.fromkeys(t["tx_hash"] for t in rows))


def one_large_source(rows, complete):
    """The first large amount came from one address that sent at least 90% of that asset and has no contact after one day."""
    first = next((t for t in rows if t["direction"] == "in" and _over(t, LARGE)), None)
    if not complete or not first:
        return []
    same = [t for t in rows if t["direction"] == "in" and t["asset"] == first["asset"]]
    given = [t for t in same if t["other"] == first["other"]]
    gone = all(abs(t["at"] - first["at"]) <= DAY for t in rows if t["other"] == first["other"])
    return _hashes(given) if gone and sum(t["value"] for t in given) >= Decimal("0.9") * sum(t["value"] for t in same) else []


def near_equal_parts(rows, complete):
    """Within 48 hours at least three addresses got near-equal parts (within 25% of the middle one) of at least 80% of what came in, a large amount."""
    for asset in sorted({t["asset"] for t in rows if _over(t, LARGE)}):
        out = [t for t in rows if t["direction"] == "out" and t["asset"] == asset]
        came = sum(t["value"] for t in rows if t["direction"] == "in" and t["asset"] == asset)
        for start in out:
            part = [t for t in out if start["at"] <= t["at"] <= start["at"] + 2 * DAY]
            middle = sorted(t["value"] for t in part)[len(part) // 2]
            equal = [t for t in part if abs(t["value"] - middle) <= middle / 4]
            total = sum(t["value"] for t in equal)
            if len({t["other"] for t in equal}) >= 3 and total >= Decimal("0.8") * came and _over({**start, "value": total}, LARGE):
                return _hashes(equal)
    return []


def many_tokens_swapped(rows, complete):
    """At least three different tokens came from one address within an hour, and at least two of them left within a day."""
    came = [t for t in rows if t["direction"] == "in" and t.get("contract")]
    for start in came:
        batch = [t for t in came if t["other"] == start["other"] and start["at"] <= t["at"] <= start["at"] + HOUR]
        if len({t["contract"] for t in batch}) >= 3:
            left = [t for t in rows if t["direction"] == "out" and t.get("contract") in {b["contract"] for b in batch} and start["at"] <= t["at"] <= start["at"] + DAY]
            if len({t["contract"] for t in left}) >= 2:
                return _hashes(batch + left)
    return []


def young_and_large(rows, complete):
    """A large amount arrived within a day of the wallet's first transfer."""
    return _hashes(t for t in rows if t["direction"] == "in" and _over(t, LARGE) and t["at"] <= rows[0]["at"] + DAY) if complete else []


def small_then_large(rows, complete):
    """The first coin was a small amount (under 1) from one address; a large amount from another address followed within seven days."""
    first = next((t for t in rows if t["direction"] == "in"), None)
    if not complete or not first or first["asset"] != "ETH" or first["value"] >= 1:
        return []
    large = [t for t in rows if t["direction"] == "in" and _over(t, LARGE) and t["other"] != first["other"] and t["at"] <= first["at"] + 7 * DAY]
    return _hashes([first, *large]) if large else []


def quick_exit(rows, complete):
    """At least 90% of a large amount left in the same asset within a day."""
    for t in rows:
        if t["direction"] == "in" and _over(t, LARGE):
            out = [o for o in rows if o["direction"] == "out" and o["asset"] == t["asset"] and t["at"] <= o["at"] <= t["at"] + DAY]
            if sum(o["value"] for o in out) >= Decimal("0.9") * t["value"]:
                return _hashes([t, *out])
    return []


def single_use(rows, complete):
    """Whole life within seven days and 15 transfers; a large amount came in and at least 90% of that asset left again."""
    if not complete or not rows or len(rows) > 15 or rows[-1]["at"] - rows[0]["at"] > 7 * DAY:
        return []
    totals = defaultdict(Decimal)
    for t in rows:
        totals[t["asset"], t["direction"]] += t["value"]
    large = {t["asset"] for t in rows if t["direction"] == "in" and _over(t, LARGE)}
    used = {a for a in large if totals[a, "out"] >= Decimal("0.9") * totals[a, "in"]}
    return _hashes(t for t in rows if t["asset"] in used)


SIGNALS = {f.__name__: f for f in (one_large_source, near_equal_parts, many_tokens_swapped, young_and_large, small_then_large, quick_exit, single_use)}
MAX_ORDINARY, MIN_POSITIVE = 5, 30  # percent: what a signal must reach in the final half to be shown to users


def order(addresses) -> list[str]:
    return sorted({a.lower() for a in addresses}, key=lambda a: hashlib.sha256(a.encode()).hexdigest())


async def pick() -> dict:
    adapter, source = get_adapter("ethereum"), {}
    for pack in PACKS:
        entries = json.loads((Path(__file__).parents[1] / f"app/intel/label_packs/{pack}.json").read_text(encoding="utf-8"))["entries"]
        source.update({e["address"].lower(): pack for e in entries if e["network"] == "ethereum"})
    tip = int(await adapter.rpc("eth_blockNumber", []), 16)
    blocks = [await adapter.rpc("eth_getBlockByNumber", [hex(h), True]) for h in range(tip - 1000, tip - 980)]
    block = max(blocks, key=lambda b: len(b["transactions"]))
    seen = order(a for t in block["transactions"] for a in (t["from"], t.get("to")) if a)
    gate = asyncio.Semaphore(4)

    async def kind(address):
        async with gate:
            code = await adapter.rpc("eth_getCode", [address, "latest"])
            sent = int(await adapter.rpc("eth_getTransactionCount", [address, "latest"]), 16)
        return address, code in ("0x", "", None) or code.startswith("0xef0100"), sent  # 0xef0100: a person's wallet that delegates (EIP-7702)
    kinds = {a: (person, sent) for a, person, sent in await asyncio.gather(*(kind(a) for a in order([*seen, *source])))}
    people = [a for a in seen if kinds[a][0] and a not in source]
    groups = {"positives": [a for a in order(source) if kinds[a][0]], "ordinary": [a for a in people if kinds[a][1] < BUSY],
              "busy": [a for a in people if kinds[a][1] >= BUSY]}
    return {"network": "ethereum", "picked_at": datetime.now(timezone.utc).isoformat(), "block_height": int(block["number"], 16),
            "block_time": datetime.fromtimestamp(int(block["timestamp"], 16), timezone.utc).isoformat(), "block_addresses": len(seen),
            "contracts_left_out": {"block": sum(not kinds[a][0] for a in seen), "positives": [a for a in source if not kinds[a][0]]},
            "available": {g: len(v) for g, v in groups.items()},
            "wallets": {g: {h: [{"address": a, "sent": kinds[a][1], **({"pack": source[a]} if g == "positives" else {})} for a in v[i::2][:PER_HALF]]
                            for i, h in enumerate(HALVES)} for g, v in groups.items()}}


async def read(picked: dict, half: str, work: Path) -> None:
    adapter = get_adapter("ethereum")
    if not any("routescan" in url for _, url in adapter.history_candidates()):
        raise SystemExit("Set the two environment variables named at the top of this script.")
    os.environ["AMLPRO_EVM_RPC_HISTORY"] = "off"  # a node reads only recent logs; such a sample must not be mixed in
    turns = [(g, w["address"]) for row in zip_longest(*([(g, w) for w in halves[half]] for g, halves in picked["wallets"].items())) for g, w in filter(None, row)]
    for group, address in turns:  # one of each group in turn, so an early stop leaves groups of equal size
        target = work / half / f"{address}.json"
        if target.exists():
            continue
        items, coverage = await collect_history(adapter, address, PAGES)
        if error := coverage.get("history_error"):
            print(group, address, "NO ANSWER", error[:200], flush=True)
            if "rate limit" in error or "circuit open" in error:
                raise SystemExit("The source limits requests. Stopped; run the same command again later.")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"complete": coverage["complete_history"], "note": coverage["coverage_note"],
                                      "items": [{k: t[k] for k in KEEP if t.get(k) is not None} for t in items]}), encoding="utf-8")
        print(group, address, len(items), coverage["complete_history"], flush=True)


def rules_hash() -> str:
    """Fingerprint of the signals, so that the final half can be shown to use the ones that were settled on the design half."""
    text = Path(__file__).read_text(encoding="utf-8")
    return hashlib.sha256(text[text.index("# Signals."):text.index("def order(")].encode()).hexdigest()


def measure(picked: dict, half: str, work: Path) -> dict:
    groups = {}
    for group, halves in picked["wallets"].items():
        used, no_answer, empty = [], 0, 0
        for wallet in halves[half]:
            file = work / half / f"{wallet['address']}.json"
            if not file.exists():
                no_answer += 1
                continue
            data = json.loads(file.read_text(encoding="utf-8"))
            rows = rows_of(data["items"])
            empty += not rows
            used.append({**wallet, "transfers": len(data["items"]), "counted": len(rows), "complete": data["complete"],
                         "large": any(t["direction"] == "in" and _over(t, LARGE) for t in rows),
                         "signals": {n: h[:5] for n, f in SIGNALS.items() if (h := f(rows, data["complete"]))}})
        groups[group] = {"wallets": len(used), "no_answer": no_answer, "nothing_counted": empty, "complete_history": sum(bool(u["complete"]) for u in used),
                         "with_large_amount": sum(u["large"] for u in used), "details": used}
    sets = {**groups, **{kind: {"details": [u for u in groups["positives"]["details"] if PACKS[u["pack"]] == kind]} for kind in ("theft", "scam")}}

    def share(names):
        out = {}
        for g, x in sets.items():
            n = sum(all(s in u["signals"] for s in names) for u in x["details"])
            out[g] = {"fired": n, "of": len(x["details"]), "percent": round(100 * n / len(x["details"]), 1) if x["details"] else None}
        out["holds"] = all(len(groups[g]["details"]) >= MIN_WALLETS for g in groups) and all(out[g]["percent"] is not None and out[g]["percent"] <= MAX_ORDINARY for g in ("ordinary", "busy")) and (out["positives"]["percent"] or 0) >= MIN_POSITIVE
        return out
    return {"rules_sha256": rules_hash(), "measured_at": datetime.now(timezone.utc).isoformat(), "groups": groups,
            "signals": {n: {"rule": f.__doc__, **share([n])} for n, f in SIGNALS.items()},
            "combinations": {" + ".join(c): share(c) for size in (2, 3) for c in combinations(SIGNALS, size)
                             if any(x["details"] for x in groups.values())}}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=("pick", "read", "measure")); p.add_argument("half", nargs="?", choices=HALVES, default="design")
    p.add_argument("--work", type=Path, required=True); p.add_argument("--out", type=Path)
    a = p.parse_args()
    a.work.mkdir(parents=True, exist_ok=True)
    wallets = a.work / "wallets.json"
    if a.step == "pick":
        if wallets.exists():
            raise SystemExit("The wallets were already chosen.")
        wallets.write_text(json.dumps(asyncio.run(pick()), indent=1), encoding="utf-8")
    elif a.step == "read":
        if a.half == "final":
            settled = json.loads(a.out.read_text(encoding="utf-8"))["halves"]["design"] if a.out and a.out.exists() else {}
            if settled.get("rules_sha256") != rules_hash() or not settled["groups"]["positives"]["wallets"]:
                raise SystemExit("Measure the design half with these signals first (--out names its result).")
        asyncio.run(read(json.loads(wallets.read_text(encoding="utf-8")), a.half, a.work))
    else:
        picked = json.loads(wallets.read_text(encoding="utf-8"))
        result = measure(picked, a.half, a.work)
        if a.out:
            old = json.loads(a.out.read_text(encoding="utf-8")) if a.out.exists() else {}
            text = json.dumps({**picked, "halves": {**old.get("halves", {}), a.half: result}}, indent=1)
            a.out.write_text(text + "\n", encoding="utf-8")
        for name, r in {**result["signals"], **result["combinations"]}.items():
            print(f"{name:62}", *(f"{g} {r[g]['fired']}/{r[g]['of']}" for g in ("positives", "theft", "scam", "ordinary", "busy")), "HOLDS" if r["holds"] else "")
        print({g: {k: v for k, v in x.items() if k != "details"} for g, x in result["groups"].items()})
