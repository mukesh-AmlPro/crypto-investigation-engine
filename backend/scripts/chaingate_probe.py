"""Live probe of ChainGate hosted JSON-RPC for the five networks ChainGate documents as RPC-only.

Each network is tested against ChainGate ALONE (no public-RPC fallback), so a pass proves ChainGate itself:
  chain_id      eth_chainId equals the network's chain id
  fresh_block   latest block is younger than FRESH_SECONDS
  balance       eth_getBalance answers for a sender in the sampled block
  receipt       eth_getTransactionReceipt matches both the sample transaction and its block
  logs          topic-only eth_getLogs over one block (needed by AMLPro's partial RPC history fallback)
Indexed wallet history is reported as not offered: ChainGate documents these networks as RPC-only.

RPC is LIVE only when chain_id, fresh_block, balance and receipt all pass. Uses AMLPRO_CHAINGATE_API_KEY when
set (never printed); otherwise ChainGate's documented keyless tier, which is rate-limited per IP.
Exit status is non-zero when any network's RPC is not LIVE. Usage: PYTHONPATH=. python scripts/chaingate_probe.py
"""
import asyncio
import json
import os
import re
import sys
import time

from app.chains import chaingate
from app.chains.base import RateLimited
from app.chains.evm import EVM_ADDRESS_RE, EVM_TX_HASH_RE, EVMChain, TRANSFER_TOPIC

FRESH_SECONDS = int(os.getenv("CHAINGATE_PROBE_FRESH_SECONDS", "900"))
# The keyless tier is rate-limited per IP: pace calls and pause between networks unless a key is configured.
KEYLESS_CALL_INTERVAL = float(os.getenv("CHAINGATE_PROBE_KEYLESS_CALL_INTERVAL", "6"))
KEYLESS_NETWORK_PAUSE = float(os.getenv("CHAINGATE_PROBE_KEYLESS_NETWORK_PAUSE", "75"))


def _quantity(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"0x(?:0|[1-9a-fA-F][0-9a-fA-F]{0,63})", value):
        raise ValueError(f"invalid {label}")
    return int(value, 16)


def _block(b, height=None):
    if not isinstance(b, dict) or not isinstance(b.get("transactions"), list):
        raise ValueError("missing block or transactions")
    number = _quantity(b.get("number"), "block number")
    if height is not None and number != height:
        raise ValueError("wrong sample block height")
    if not EVM_TX_HASH_RE.fullmatch(str(b.get("hash"))):
        raise ValueError("missing block hash")
    age = time.time() - _quantity(b.get("timestamp"), "block time")
    if age > FRESH_SECONDS or age < -30:
        raise ValueError(f"block age {int(age)} s outside freshness limits")
    return {"number": number, "age_seconds": int(age), "transactions": len(b["transactions"])}


def _candidates(block):
    # Skip system senders such as Arbitrum's ArbOS transaction, check up to three ordinary transfers.
    selected = []
    for tx in block["transactions"]:
        if not isinstance(tx, dict) or not EVM_ADDRESS_RE.fullmatch(str(tx.get("from"))):
            raise ValueError("invalid transaction sender in sample")
        if int(tx["from"], 16) <= 0xFFFFFF:
            continue
        if not EVM_TX_HASH_RE.fullmatch(str(tx.get("hash"))):
            raise ValueError("invalid transaction hash in sample")
        selected.append(tx)
        if len(selected) == 3:
            break
    return selected


def _receipt(result, tx, sample):
    if not isinstance(result, dict) or result.get("status") not in ("0x0", "0x1"):
        raise ValueError("missing or invalid receipt status")
    if (str(result.get("transactionHash")).lower() != tx["hash"].lower()
            or str(result.get("blockHash")).lower() != sample["hash"].lower()
            or _quantity(result.get("blockNumber"), "receipt block number") != int(sample["number"], 16)):
        raise ValueError("receipt does not belong to the sampled transaction and block")
    return result["status"]  # a reverted transaction also proves the receipt endpoint answered


async def probe(network: str, key: str) -> dict:
    a = EVMChain(network)
    a.rpc_endpoints = [{"name": chaingate.SOURCE_NAME, "url": chaingate.rpc_url(network),
                        "params": {"api_key": key} if key else None, "timeout": chaingate.timeout(), "kind": "chaingate"}]
    if not key:
        # A separate explorer key on this adapter cannot raise the keyless RPC quota.
        a.min_interval = a.min_interval_with_key = KEYLESS_CALL_INTERVAL
    checks, started = {}, time.perf_counter()

    limited = False

    async def check(name, read, *args):
        nonlocal limited
        if limited:
            checks[name] = {"ok": False, "detail": "skipped after rate limit"}
            return
        try:
            checks[name] = {"ok": True, "detail": await read(*args)}
        except Exception as exc:  # keep checking the other networks, with bounded and redacted diagnostics
            limited = isinstance(exc, RateLimited)
            detail = chaingate.redact(str(exc))
            if key:
                detail = detail.replace(key, "[redacted]")
            checks[name] = {"ok": False, "detail": f"{type(exc).__name__}: {detail[:200]}"}

    async def chain_id():
        got = _quantity(await a.rpc("eth_chainId", [], cache=False), "chain ID")
        if got != a.chain_id:
            raise ValueError(f"chain id {got} != {a.chain_id}")
        return got

    head = {}
    sample = {}

    async def fresh_block():
        b = await a.rpc("eth_getBlockByNumber", ["latest", True], cache=False)
        detail = _block(b)
        head.update(b)
        return detail

    async def balance():
        sample.update(head)
        height = int(head["number"], 16)
        for back in range(6):  # a quiet network may need one of the five preceding blocks
            if back:
                if back > height:
                    break
                prev = await a.rpc("eth_getBlockByNumber", [hex(height - back), True], cache=False)
                _block(prev, height - back)
                if sample.get("parentHash") and str(sample["parentHash"]).lower() != prev["hash"].lower():
                    raise ValueError("sample block no longer belongs to the observed chain")
                sample.clear()
                sample.update(prev)
            candidates.extend(_candidates(sample))
            if candidates:
                value = await a.rpc("eth_getBalance", [candidates[0]["from"], "latest"], cache=False)
                _quantity(value, "balance")
                return value
        raise ValueError("no ordinary transaction in the sampled blocks")

    async def receipt(tx):
        response = await a.rpc("eth_getTransactionReceipt", [tx["hash"]], cache=False)
        return _receipt(response, tx, sample)

    async def logs():
        result = await a.rpc("eth_getLogs", [{"fromBlock": head["number"], "toBlock": head["number"],
                                              "topics": [TRANSFER_TOPIC]}], cache=False)
        if not isinstance(result, list):
            raise ValueError("eth_getLogs did not return a list")
        return f"{len(result)} Transfer logs in the latest block"

    candidates, attempts = [], []
    await check("chain_id", chain_id)
    await check("fresh_block", fresh_block)
    if head and checks["chain_id"]["ok"]:
        await check("balance", balance)
        for tx in candidates:
            if limited:
                break
            await check("receipt", receipt, tx)
            verdict = checks["receipt"]
            attempts.append({"tx": tx["hash"], "block_number": int(sample["number"], 16), "block_hash": sample["hash"],
                             "ok": verdict["ok"], "detail": verdict["detail"]})
            if verdict["ok"]:
                break
        if attempts:
            checks["receipt"]["attempts"] = attempts
        await check("logs", logs)
    for name in ("balance", "receipt", "logs"):
        checks.setdefault(name, {"ok": False, "detail": "skipped after rate limit" if limited else "no verified sample"})
    rpc_live = all(checks[k]["ok"] for k in ("chain_id", "fresh_block", "balance", "receipt"))
    status = "LIVE" if rpc_live else ("RATE_LIMITED" if limited else "FAILED")
    return {"network": network, "endpoint": chaingate.rpc_url(network), "auth": "api_key" if key else "keyless tier",
            "rpc_status": status, "logs_query": "supported" if checks["logs"]["ok"] else "not verified",
            "indexed_history": "not offered by ChainGate (RPC-only)", "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "checks": checks}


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
