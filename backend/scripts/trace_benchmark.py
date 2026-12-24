"""Live accuracy check of traces against a second source (roadmap S3.21). Reads public blockchains only; needs no key.

Seeds are not chosen by hand: they are the first addresses, in SHA-256 order, of AMLPro's official label packs, so nobody could pick easy
ones. Each seed is traced and every transfer that can be checked is read again from an independent operator.
Where a second source counts the transactions of a wallet, that count is compared with what the trace read.
Bitcoin also gets a completeness check: the newest page of each seed is read from the second source and compared with the trace.
Run: PYTHONPATH=. python scripts/trace_benchmark.py [--seeds 6] [--out ../docs/benchmarks/trace_verification.json]
"""
import argparse
import asyncio
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from app.chains.base import ChainError
from app.chains.registry import get_adapter
from app.intel import trace_verification
from app.intel.trace import trace

PACKS = Path(__file__).resolve().parents[1] / "app" / "intel" / "label_packs"


def seeds(network: str, count: int, packs: str = "*") -> list[str]:
    found = set()
    for pack in sorted(PACKS.glob(f"{packs}.json")):
        if pack.name.startswith("community"):
            continue
        data = json.loads(pack.read_text(encoding="utf-8"))
        for row in data.get("labels") or data.get("entries") or []:
            if (row.get("network") or data.get("network")) == network and row.get("address"):
                found.add(row["address"])
    return sorted(found, key=lambda a: hashlib.sha256(a.lower().encode()).hexdigest())[:count]


async def bitcoin_missing(seed: str, edges: list[dict]) -> dict:
    """Transactions of the seed's newest page on the second source that the trace does not have."""
    adapter = get_adapter("bitcoin")
    page = await adapter.request("GET", f"https://mempool.space/api/address/{seed}/txs", source="mempool.space")
    outgoing = [t["txid"] for t in page if (t.get("status") or {}).get("confirmed")
                and any((v.get("prevout") or {}).get("scriptpubkey_address") == seed for v in t.get("vin") or [])
                and any(o.get("scriptpubkey_address") not in (None, seed) for o in t.get("vout") or [])]
    have = {e["tx_hash"] for e in edges if e["from"] == seed}
    return {"outgoing_on_second_source": len(set(outgoing)), "missing_from_trace": sorted(set(outgoing) - have)}


async def main(count: int, networks: list[str], packs: str = "*") -> dict:
    rows = []
    for network in networks:
        for seed in seeds(network, count, packs):
            row = {"network": network, "seed": seed}
            try:
                t = await trace(network, seed, direction="forward", max_hops=2, max_addresses=4)
                row.update(transfers=len(t["edges"]), coverage=t["data_coverage"]["status"], failed_skipped=t["record_reconciliation"]["failed_transaction_records"])
                if t["edges"]:
                    v = await trace_verification.verify(network, t["edges"])
                    row.update(status=v["status"], second_source=v["second_source"], first_sources=v["first_sources"], summary=v["summary"],
                               differences=[r for r in v["results"] if r["state"] == "DIFFERENT"][:10])
                    counts = await trace_verification.verify_histories(network, [
                        {k: n[k] for k in ("address", "transactions_read", "history_complete")} for n in t["nodes"] if n.get("transactions_read") is not None])
                    if counts:
                        row["histories"] = {"counts": counts["counts"], "results": counts["results"]}
                    if network == "bitcoin":
                        row["completeness"] = await bitcoin_missing(seed, t["edges"])
            except ChainError as exc:
                row["error"] = str(exc)[:160]
            rows.append(row)
            print(json.dumps({k: v for k, v in row.items() if k not in ("differences",)})[:420], flush=True)
    total = {}
    for network in networks:
        s = [r["summary"] for r in rows if r["network"] == network and r.get("summary")]
        confirmed, different = sum(x["CONFIRMED"] for x in s), sum(x["DIFFERENT"] for x in s)
        done = [r["completeness"] for r in rows if r["network"] == network and r.get("completeness")]
        wallets = [x["state"] for r in rows if r["network"] == network for x in (r.get("histories") or {}).get("results", [])]
        total[network] = {"wallet_counts": {state: wallets.count(state) for state in sorted(set(wallets))}, "seeds": sum(r["network"] == network for r in rows), "seeds_compared": sum(bool(x["compared"]) for x in s),
                          "confirmed": confirmed, "different": different,
                          "not_answered": sum(x["NOT_FOUND"] + x["UNAVAILABLE"] + x["NOT_CHECKABLE"] for x in s),
                          "confirmed_pct": round(100 * confirmed / (confirmed + different), 1) if confirmed + different else None,
                          **({"seed_transactions_on_second_source": sum(d["outgoing_on_second_source"] for d in done),
                              "missing_from_trace": sum(len(d["missing_from_trace"]) for d in done)} if done else {})}
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "target_pct": 95, "totals": total, "runs": rows,
            "packs": packs, "method": "Seeds are the first addresses in SHA-256 order of the official label packs; two hops forward, four wallets per trace, up to "
                      f"{trace_verification.MAX_TRANSACTIONS} transactions per trace read again from a second operator.",
            "limits": "A sample at one moment, not a statistical accuracy figure. It checks that listed transfers are right; only Bitcoin also gets a check for missing ones."}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seeds", type=int, default=6)
    p.add_argument("--networks", default="bitcoin,ethereum")
    p.add_argument("--packs", default="*", help="label pack names, for example exchange_* for wallets that are in use now")
    p.add_argument("--out")
    a = p.parse_args()
    report = asyncio.run(main(a.seeds, a.networks.split(","), a.packs))
    print(json.dumps(report["totals"], indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
