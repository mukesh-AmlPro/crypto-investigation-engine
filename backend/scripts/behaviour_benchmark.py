"""How often do the behaviour rules fire on wallets that were not chosen by hand? (roadmap S13.8.02, S13.8.05)

Bitcoin or TRON, public data, no key. Two groups, each in SHA-256 order so that nobody can pick easy ones:
  sanctioned   Bitcoin addresses on the official OFAC list
  ordinary     addresses paid in one recent Bitcoin block, or that sent or received TRX or a token in three TRON blocks (the height is recorded). Nobody checked who they are; most people are not criminals.
A wallet needs at least 10 dated transfers in the first pages, because rules cannot fire on an empty wallet. The share of ordinary wallets that
a rule marks is its false alarm rate at best guess. It is not an accuracy figure: a sanctioned wallet need not behave oddly, and an ordinary one may.
Run: PYTHONPATH=. python scripts/behaviour_benchmark.py --sdn sdn.xml [--network tron] [--wallets 40] [--out ../docs/benchmarks/behaviour.json]
"""
import argparse
import asyncio
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from app.chains.base import ChainError
from app.chains.registry import get_adapter
from app.intel.behaviour import analyse
from app.intel.poisoning import is_noise
from app.intel.profile import collect_history
from app.intel.sanctions import networks_for, parse_sdn_xml

MIN_ROWS, TRIED = 10, 6  # at most TRIED times the wanted number of wallets are opened
API = "https://blockstream.info/api"


def order(addresses) -> list[str]:
    return sorted(set(addresses), key=lambda a: hashlib.sha256(a.encode()).hexdigest())


TRONGRID = "https://api.trongrid.io"


async def tron_addresses(adapter, height: int | None) -> tuple[int, list[str]]:
    from app.chains.vectors import b58encode

    def text(hex21: str) -> str:
        raw = bytes.fromhex(hex21)
        return b58encode(raw + hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4])
    if height is None:
        now = await adapter.request("POST", f"{TRONGRID}/wallet/getnowblock", json={}, source="TronGrid", cache=False)
        height = int(now["block_header"]["raw_data"]["number"]) - 5000
    found = []
    for number in range(height, height + 3):
        block = await adapter.request("POST", f"{TRONGRID}/wallet/getblockbynum", json={"num": number}, source="TronGrid", cache=False)
        for tx in block.get("transactions") or []:
            for contract in tx["raw_data"].get("contract") or []:
                value = contract["parameter"]["value"]
                found += [text(value[k]) for k in ("owner_address", "to_address") if len(value.get(k) or "") == 42]
                if str(value.get("data") or "").startswith("a9059cbb") and len(value["data"]) >= 72:
                    found.append(text("41" + value["data"][32:72]))
    return height, found


async def block_addresses(adapter, height: int) -> list[str]:
    block = (await adapter.request("GET", f"{API}/blocks/{height}", source="Blockstream"))[0]["id"]  # newest first
    found = []
    for start in range(0, 500, 25):
        try:
            page = await adapter.request("GET", f"{API}/block/{block}/txs/{start}", source="Blockstream")
        except ChainError:
            break
        found += [o.get("scriptpubkey_address") for t in page for o in t.get("vout") or [] if o.get("scriptpubkey_address")]
    return found


async def group(adapter, name: str, addresses: list[str], wanted: int, skip: set[str]) -> dict:
    fired, used, small, failed = Counter(), [], 0, 0
    for address in [a for a in addresses if a not in skip][:wanted * TRIED]:
        if len(used) >= wanted:
            break
        try:
            items, coverage = await collect_history(adapter, address, 2)
        except ChainError:
            items, coverage = [], {"history_error": "failed"}
        rows = [t for t in items if t.get("timestamp") and t.get("direction") in ("in", "out") and not is_noise(t)]
        if coverage.get("history_error") and len(rows) < MIN_ROWS:
            failed += 1
            continue
        if len(rows) < MIN_ROWS:
            small += 1
            continue
        hits = [i["id"] for i in analyse(rows, address, adapter.family)["indicators"] if i["triggered"]]
        fired.update(hits)
        used.append({"address": address, "transfers": len(rows), "rules": hits})
        print(name, len(used), address[:12], len(rows), hits, flush=True)
    return {"wallets": len(used), "too_few_transfers": small, "no_answer": failed, "fired": dict(fired), "none_fired": sum(not u["rules"] for u in used), "details": used}


async def main(sdn: bytes, wanted: int, height: int | None, network: str = "bitcoin") -> dict:
    adapter = get_adapter(network)
    parsed = parse_sdn_xml(sdn)
    listed = order(e["address"] for e in parsed["addresses"] if network in networks_for(e["address"], e["currency_code"]))
    if network == "tron":
        height, found = await tron_addresses(adapter, height)
        ordinary = order(found)
    else:
        if height is None:
            height = int(await adapter.request("GET", f"{API}/blocks/tip/height", source="Blockstream")) - 1000
        ordinary = order(await block_addresses(adapter, height))
    groups = {"sanctioned": await group(adapter, "sanctioned", listed, wanted, set()), "ordinary": await group(adapter, "ordinary", ordinary, wanted, set(listed))}
    rules = sorted({i["id"] for i in analyse([], "a")["indicators"]})
    share = lambda g, r: round(100 * groups[g]["fired"].get(r, 0) / groups[g]["wallets"], 1) if groups[g]["wallets"] else None
    return {"network": network, "run_at": datetime.now(timezone.utc).isoformat(), "block_height": height, "listed_addresses": len(listed), "block_addresses": len(ordinary),
            "minimum_transfers": MIN_ROWS, "rules": {r: {"sanctioned_percent": share("sanctioned", r), "ordinary_percent": share("ordinary", r)} for r in rules}, "groups": groups,
            "note": "Shares of wallets on which each rule fired. Not accuracy: nobody checked the ordinary wallets, and a sanctioned wallet need not behave oddly."}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sdn", type=Path, required=True); p.add_argument("--wallets", type=int, default=40)
    p.add_argument("--height", type=int); p.add_argument("--network", choices=("bitcoin", "tron"), default="bitcoin"); p.add_argument("--out", type=Path)
    a = p.parse_args()
    result = asyncio.run(main(a.sdn.read_bytes(), a.wallets, a.height, a.network))
    text = json.dumps(result, indent=1)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    print(json.dumps({"rules": result["rules"], **{g: {k: v for k, v in x.items() if k != "details"} for g, x in result["groups"].items()}}, indent=1))
