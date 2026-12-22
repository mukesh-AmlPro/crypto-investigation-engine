"""Tier-1 end-to-end live check: Bitcoin, Ethereum and TRON against AMLPro's default public sources.

For each network: balance → history (at least one transfer) → the newest transaction looked up by its hash →
a one-hop forward trace. Read-only; no keys needed. Exits 1 if any step fails, so CI shows a red check.
The result table is written to stdout and, in GitHub Actions, to the job summary (evidence for ROADMAP S2.2).
"""
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timezone

from app.chains.base import ChainError
from app.chains.registry import get_adapter

SAMPLES = {
    "bitcoin": "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
    "ethereum": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "tron": "TQrY8tryqsYVCYS3MFbtffiPp2ccyn4STm",
}


async def step(results: list, network: str, name: str, coro):
    start = time.monotonic()
    try:
        # RPC fallback scans several log filters and enriches transfer metadata.
        # Even with this exception, all 12 step deadlines sum to 810s (< 15 min).
        budget = 150 if (network, name) == ("ethereum", "history") else 60
        value = await asyncio.wait_for(coro, timeout=budget)
        results.append({"network": network, "step": name, "ok": True, "ms": int((time.monotonic() - start) * 1000)})
        return value
    except (ChainError, ValueError, KeyError, asyncio.TimeoutError) as exc:
        results.append({"network": network, "step": name, "ok": False, "ms": int((time.monotonic() - start) * 1000),
                        "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
        return None


async def check(network: str, address: str, results: list) -> None:
    from app.intel.trace import trace
    adapter = get_adapter(network)
    await step(results, network, "balance", adapter.balance(address))
    page = await step(results, network, "history", adapter.history(address, 1 if network == "ethereum" else 10))
    items = (page or {}).get("items") or []
    if page is not None and not items:
        results[-1].update(ok=False, error="history returned no transfers")
    # Prefer a confirmed transfer: a brand-new mempool transaction may not have reached every source node yet.
    confirmed = [t for t in items if t.get("block") not in (None, "", 0)]
    tx_hash = (confirmed or items)[0].get("tx_hash") if items else None
    if tx_hash:
        await step(results, network, "transaction", adapter.transaction(tx_hash))
    else:
        results.append({"network": network, "step": "transaction", "ok": False, "ms": 0, "error": "no transaction to look up"})
    t = await step(results, network, "trace (1 hop)", trace(network, address, direction="forward", max_hops=1, max_addresses=5))
    if t is not None and not t.get("nodes"):
        results[-1].update(ok=False, error="trace returned no nodes")


def table(results: list) -> str:
    rows = ["| Network | Step | Result | Time |", "|---|---|---|---|"]
    for r in results:
        rows.append(f"| {r['network']} | {r['step']} | {'ok' if r['ok'] else 'FAILED: ' + r.get('error', '')} | {r['ms']} ms |")
    return "\n".join(rows)


async def main() -> int:
    results: list = []
    for network, address in SAMPLES.items():
        await check(network, address, results)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    text = f"## Tier-1 live check ({stamp})\n\n{table(results)}\n"
    print(text)
    print(json.dumps({"checked_at": stamp, "results": results}))
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
