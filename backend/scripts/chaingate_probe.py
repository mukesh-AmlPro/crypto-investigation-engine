"""Live probe of ChainGate hosted JSON-RPC for the five networks ChainGate documents as RPC-only.

Each network is tested against ChainGate ALONE (no public-RPC fallback), so a pass proves ChainGate itself:
  chain_id      eth_chainId equals the network's chain id
  fresh_block   latest block is younger than FRESH_SECONDS
  balance       eth_getBalance answers for an address seen in the latest block
  receipt       eth_getTransactionReceipt answers for a transaction of the latest block
  logs          topic-only eth_getLogs over one block (needed by AMLPro's partial RPC history fallback)
Indexed wallet history is reported as not offered: ChainGate documents these networks as RPC-only.

RPC is LIVE only when chain_id, fresh_block, balance and receipt all pass. Uses AMLPRO_CHAINGATE_API_KEY when
set (never printed); otherwise ChainGate's documented keyless tier, which is rate-limited per IP.
Exit status is non-zero when any network's RPC is not LIVE. Usage: PYTHONPATH=. python scripts/chaingate_probe.py
"""
import asyncio
import json
import os
import sys
import time

from app.chains import chaingate
from app.chains.evm import EVMChain, TRANSFER_TOPIC

FRESH_SECONDS = int(os.getenv("CHAINGATE_PROBE_FRESH_SECONDS", "900"))
# The keyless tier is rate-limited per IP: pace calls and pause between networks unless a key is configured.
KEYLESS_CALL_INTERVAL = float(os.getenv("CHAINGATE_PROBE_KEYLESS_CALL_INTERVAL", "3"))
KEYLESS_NETWORK_PAUSE = float(os.getenv("CHAINGATE_PROBE_KEYLESS_NETWORK_PAUSE", "45"))


async def probe(network: str, key: str) -> dict:
    a = EVMChain(network)
    a.rpc_endpoints = [{"name": chaingate.SOURCE_NAME, "url": chaingate.rpc_url(network),
                        "params": {"api_key": key} if key else None, "timeout": chaingate.timeout(), "kind": "chaingate"}]
    if not key:
        a.min_interval = KEYLESS_CALL_INTERVAL
    checks, started = {}, time.perf_counter()

    async def check(name, coro):
        try:
            checks[name] = {"ok": True, "detail": await coro}
        except Exception as exc:  # recorded per check; never fatal for the rest of the probe
            checks[name] = {"ok": False, "detail": f"{type(exc).__name__}: {chaingate.redact(str(exc))[:200]}"}

    async def chain_id():
        got = int(await a.rpc("eth_chainId", [], cache=False), 16)
        if got != a.chain_id:
            raise ValueError(f"chain id {got} != {a.chain_id}")
        return got

    block = {}

    async def fresh_block():
        b = await a.rpc("eth_getBlockByNumber", ["latest", True], cache=False)
        block.update(b or {})
        age = time.time() - int(b["timestamp"], 16)
        if age > FRESH_SECONDS:
            raise ValueError(f"latest block is {int(age)} s old")
        return {"number": int(b["number"], 16), "age_seconds": int(age), "transactions": len(b.get("transactions") or [])}

    await check("chain_id", chain_id())
    await check("fresh_block", fresh_block())
    txs = [t for t in block.get("transactions") or [] if isinstance(t, dict)]
    if block.get("number") and not any(t.get("from") and int(t["from"], 16) > 0xFFFFFF for t in txs):
        # Quiet chains (e.g. Sonic) often produce empty blocks: look back a few blocks for a transaction to sample.
        for back in range(1, 6):
            try:
                prev = await a.rpc("eth_getBlockByNumber", [hex(int(block["number"], 16) - back), True], cache=False)
            except Exception:
                break
            txs = [t for t in (prev or {}).get("transactions") or [] if isinstance(t, dict)]
            if any(t.get("from") and int(t["from"], 16) > 0xFFFFFF for t in txs):
                break
    # Skip chain system senders (e.g. Arbitrum's 0x...0a4b05 ArbOS transaction) and try up to 3 ordinary transactions.
    candidates = [t for t in txs if t.get("from") and int(t["from"], 16) > 0xFFFFFF][:3]
    sample = candidates[0] if candidates else None
    if sample:
        await check("balance", _value(a.rpc("eth_getBalance", [sample["from"], "latest"], cache=False)))
        attempts = []
        for tx in candidates:
            await check("receipt", _value(a.rpc("eth_getTransactionReceipt", [tx["hash"]], cache=False), key="status"))
            attempts.append({"tx": tx["hash"], "ok": checks["receipt"]["ok"]})
            if checks["receipt"]["ok"]:
                break
        checks["receipt"]["attempts"] = attempts
    elif block:
        checks["balance"] = checks["receipt"] = {"ok": False, "detail": "no transaction in the latest block to sample"}
    else:
        checks["balance"] = checks["receipt"] = {"ok": False, "detail": "skipped: latest block was not retrieved"}
    if block.get("number"):
        await check("logs", _count(a.rpc("eth_getLogs", [{"fromBlock": block["number"], "toBlock": block["number"],
                                                           "topics": [TRANSFER_TOPIC]}], cache=False)))
    else:
        checks["logs"] = {"ok": False, "detail": "skipped: latest block was not retrieved"}
    rpc_live = all(checks[k]["ok"] for k in ("chain_id", "fresh_block", "balance", "receipt"))
    limited = any(str(c["detail"]).startswith("RateLimited") for c in checks.values())
    status = "LIVE" if rpc_live else ("RATE_LIMITED" if limited else "FAILED")
    return {"network": network, "endpoint": chaingate.rpc_url(network), "auth": "api_key" if key else "keyless tier",
            "rpc_status": status, "logs_query": "supported" if checks["logs"]["ok"] else "not verified",
            "indexed_history": "not offered by ChainGate (RPC-only)", "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "checks": checks}


async def _value(coro, key=None):
    result = await coro
    if result is None:
        raise ValueError("empty result")
    return result.get(key) if key and isinstance(result, dict) else result


async def _count(coro):
    result = await coro
    if not isinstance(result, list):
        raise ValueError("eth_getLogs did not return a list")
    return f"{len(result)} Transfer logs in the latest block"


async def main() -> int:
    key = chaingate.api_key()
    results = []
    for i, network in enumerate(chaingate.SLUGS):  # sequential: the keyless tier is rate-limited per IP
        if i and not key:
            await asyncio.sleep(KEYLESS_NETWORK_PAUSE)
        results.append(await probe(network, key))
    for r in results:
        print(f"{r['network']:<16} RPC {r['rpc_status']:<12} logs {r['logs_query']:<13} {r['elapsed_ms']:>6} ms  "
              f"{r['endpoint']} ({r['auth']})  history: {r['indexed_history']}")
        for name, c in r["checks"].items():
            print(f"    {name:<12} {'ok ' if c['ok'] else 'FAIL'} {json.dumps(c['detail'], default=str)[:160]}")
    with open(os.getenv("CHAINGATE_PROBE_OUT", "chaingate-probe.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2, default=str)
    live = sum(r["rpc_status"] == "LIVE" for r in results)
    limited = sum(r["rpc_status"] == "RATE_LIMITED" for r in results)
    print(f"SUMMARY ChainGate RPC LIVE={live}/{len(results)} RATE_LIMITED={limited} "
          f"FAILED={len(results) - live - limited}; indexed history offered on 0/{len(results)} (RPC-only)")
    return 0 if live == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
