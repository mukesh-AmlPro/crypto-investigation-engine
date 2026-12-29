"""How often do the history warnings fire on wallets that were not chosen by hand? (roadmap S13.8.02)

The behaviour rules were measured in behaviour_benchmark.py. This measures the other warnings that a wallet page shows on single history rows
(app.intel.poisoning): zero_value, lookalike_address, lookalike_token, dust_token, unlisted_token_contract and advert_token.
The wallets are chosen exactly as there (same sources, SHA-256 order, at least 10 dated real transfers in the first two pages), so a run at the
same block height reads the same kind of wallet. Public data, no key.

Two warnings can be wrong in a way that matters to a user:
  value_to_lookalike   the wallet sent real value (not zero, not dust) to an address that was marked as imitating another one. Either the
                       wallet was robbed by address poisoning, or the warning sits on a real counterparty. The pairs are written out so that a
                       person can look at them; nobody has.
  unlisted_contract    a token with the symbol of an issuer-listed asset came from another contract. Bridged versions use the same symbol.
A share is how often a warning fired, not an accuracy figure: nobody checked the ordinary wallets, and spam really does reach ordinary wallets.
Run: PYTHONPATH=. python scripts/flag_benchmark.py --sdn sdn.xml [--network tron] [--wallets 100] [--height N] [--out ../docs/benchmarks/flags_tron.json]
"""
import argparse
import asyncio
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from app.chains.base import ChainError
from app.chains.registry import get_adapter
from app.intel.poisoning import FLAGS, _identity, _key, _positive_transfer
from app.intel.profile import collect_history
from app.intel.sanctions import networks_for, parse_sdn_xml
from scripts.behaviour_benchmark import API, MIN_ROWS, TRIED, block_addresses, order, tron_addresses
from scripts.flag_benchmark_validation import validate_report


def counterparty(t: dict):
    return t.get("to_address") if t.get("direction") == "out" else t.get("from_address")


def summarise(address: str, items: list[dict]) -> dict:
    """Warnings of one wallet's rows: rows per flag, and real payments to addresses marked as imitators, each with the address it imitates."""
    per_flag = Counter(f for t in items for f in t.get("flags") or ())
    seen = {_identity(cp) for t in items if isinstance(cp := counterparty(t), str) and _key(cp)}
    paid = []
    for t in items:
        if t.get("direction") != "out" or "lookalike_address" not in (t.get("flags") or ()) or not _positive_transfer(t):
            continue
        fake = counterparty(t)
        if not isinstance(fake, str) or not _key(fake):
            continue
        twins = sorted(a for a in seen if a != _identity(fake) and _key(a) == _key(fake))
        paid.append({"tx_hash": t.get("tx_hash"), "to": fake, "looks_like": twins,
                     "amount": t.get("amount"), "asset": t.get("asset"), "timestamp": t.get("timestamp"),
                     "contract": t.get("contract"), "token_id": t.get("token_id"), "status": t.get("status")})
    return {"rows": len(items), "flags": dict(per_flag), "value_to_lookalike": paid}


async def group(adapter, name: str, addresses: list[str], wanted: int, skip: set[str]) -> dict:
    wallets, rows_flagged, used, small, failed = Counter(), Counter(), [], 0, 0
    for address in [a for a in addresses if a not in skip][:wanted * TRIED]:
        if len(used) >= wanted:
            break
        try:
            items, coverage = await collect_history(adapter, address, 2)
        except ChainError:
            items, coverage = [], {"history_error": "failed"}
        real = [t for t in items if t.get("timestamp") and t.get("direction") in ("in", "out") and _positive_transfer(t)]
        if coverage.get("history_error") and len(real) < MIN_ROWS:
            failed += 1
            continue
        if len(real) < MIN_ROWS:
            small += 1
            continue
        s = summarise(address, items)
        wallets.update(s["flags"].keys())
        rows_flagged.update(s["flags"])
        if s["value_to_lookalike"]:
            wallets["value_to_lookalike"] += 1
        used.append({"address": address, **s})
        print(name, len(used), address[:12], s["rows"], s["flags"], len(s["value_to_lookalike"]), flush=True)
    return {"wallets": len(used), "too_few_transfers": small, "no_answer": failed, "wallets_with": dict(wallets), "rows_with": dict(rows_flagged),
            "rows_read": sum(u["rows"] for u in used), "none_flagged": sum(not u["flags"] for u in used), "details": used}


def shares(groups: dict) -> dict:
    out = {}
    for flag in [*FLAGS, "value_to_lookalike"]:
        out[flag] = {g: (round(100 * x["wallets_with"].get(flag, 0) / x["wallets"], 1) if x["wallets"] else None) for g, x in groups.items()}
    return out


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
    return {"network": network, "run_at": datetime.now(timezone.utc).isoformat(), "block_height": height, "listed_addresses": len(listed), "block_addresses": len(ordinary),
            "minimum_transfers": MIN_ROWS, "percent_of_wallets": shares(groups), "groups": groups,
            "note": "Shares of wallets with at least one row carrying each warning. Not accuracy: nobody checked the ordinary wallets or the pairs."}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sdn", type=Path, required=True); p.add_argument("--wallets", type=int, default=40)
    p.add_argument("--height", type=int); p.add_argument("--network", choices=("bitcoin", "tron"), default="bitcoin"); p.add_argument("--out", type=Path)
    a = p.parse_args()
    result = asyncio.run(main(a.sdn.read_bytes(), a.wallets, a.height, a.network))
    validate_report(result, FLAGS)
    if a.out:
        a.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"percent_of_wallets": result["percent_of_wallets"], **{g: {k: v for k, v in x.items() if k != "details"} for g, x in result["groups"].items()}}, indent=1))
