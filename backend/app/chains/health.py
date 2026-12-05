"""Network health checks and live verification.

Status labels follow the master plan: a network is only LIVE after a real
check against its source succeeded; nothing is assumed from configuration.

    python -m app.chains.health          # verify every network against live sources
    python -m app.chains.health bitcoin  # one network
"""
import asyncio
import json
import sys
import time

from app.chains.base import ChainError, NotConfigured, NotSupported, RateLimited, SourceUnavailable, now_iso
from app.chains.evm import EVM_CONFIG
from app.chains.registry import ORDER, get_adapter
from app.db import connect

# Sample addresses used only to exercise each source (activity not required).
SAMPLES = {
    "bitcoin": "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
    "ethereum": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "bnb-smart-chain": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "polygon": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "arbitrum-one": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "optimism": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "avalanche-c": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "base": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "sonic": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "tron": "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t",
    "solana": "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
    "xrp-ledger": "rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh",
    "near": "wrap.near",
    "bitcoin-cash": "bitcoincash:qpm2qsznhks23z7629mms6s4cwef74vcwvy22gdx6a",
}


def _hex_quantity(value) -> bool:
    return isinstance(value, str) and value.startswith("0x") and len(value) > 2 and all(
        ch in "0123456789abcdefABCDEF" for ch in value[2:]
    )


def _hex_result(value, exact_bytes: int | None = None) -> bool:
    if not isinstance(value, str) or not value.startswith("0x") or len(value) % 2:
        return False
    if exact_bytes is not None and len(value) != 2 + exact_bytes * 2:
        return False
    return all(ch in "0123456789abcdefABCDEF" for ch in value[2:])


async def _advanced_evm_checks(adapter, sample: str) -> dict:
    """Probe optional read-only RPC capabilities without changing base LIVE status."""
    checks = {}
    try:
        block_tag = await adapter.rpc("eth_blockNumber", [], cache=False)
        if not isinstance(block_tag, str) or not block_tag.startswith("0x"):
            raise SourceUnavailable("Invalid latest block reference")
        int(block_tag, 16)
        checks["block_reference"] = "ok"
    except Exception:
        checks["block_reference"] = "unavailable"
        block_tag = None

    async def probe(name, method, params, validator):
        try:
            result = await adapter.rpc(method, params, cache=False)
            checks[name] = "ok" if validator(result) else "malformed response"
        except RateLimited:
            checks[name] = "rate limited"
        except NotConfigured:
            checks[name] = "needs key"
        except NotSupported:
            checks[name] = "not supported"
        except ChainError as exc:
            message = str(exc).lower()
            unsupported = ("method not found", "not supported", "unsupported method",
                           "debug namespace", "tracing is disabled", "trace api is disabled")
            checks[name] = "not supported" if any(x in message for x in unsupported) else "unavailable"
        except Exception:
            checks[name] = "unavailable"

    if block_tag is None:
        for key in ("contract_code", "storage_read", "logs", "eth_call", "gas_estimate", "debug_traceCall", "debug_traceTransaction"):
            checks[key] = "not tested (no block reference)"
        return checks

    await probe("contract_code", "eth_getCode", [sample, block_tag], lambda x: _hex_result(x))
    await probe("storage_read", "eth_getStorageAt", [sample, "0x0", block_tag], lambda x: _hex_result(x, 32))
    await probe("logs", "eth_getLogs", [{"fromBlock": block_tag, "toBlock": block_tag, "address": sample}], lambda x: isinstance(x, list))

    call = {"from": sample, "to": sample, "value": "0x0", "data": "0x"}
    await probe("eth_call", "eth_call", [call, block_tag], lambda x: _hex_result(x))
    await probe("gas_estimate", "eth_estimateGas", [call, block_tag],
                lambda x: _hex_quantity(x))

    trace_options = {"tracer": "callTracer", "tracerConfig": {"onlyTopCall": False}}
    await probe("debug_traceCall", "debug_traceCall", [call, block_tag, trace_options], lambda x: isinstance(x, dict))

    try:
        block = await adapter.rpc("eth_getBlockByNumber", [block_tag, False], cache=False)
        txs = block.get("transactions", []) if isinstance(block, dict) else []
        tx_hash = txs[0] if txs and isinstance(txs[0], str) else None
        if tx_hash:
            await probe("debug_traceTransaction", "debug_traceTransaction", [tx_hash, trace_options], lambda x: isinstance(x, dict))
        else:
            checks["debug_traceTransaction"] = "not tested (no transaction in latest block)"
    except ChainError as exc:
        message = str(exc).lower()
        checks["debug_traceTransaction"] = "not supported" if "not found" in message or "not supported" in message else "unavailable"
    except Exception:
        checks["debug_traceTransaction"] = "unavailable"
    return checks


def ensure_health_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS network_health (
        network TEXT PRIMARY KEY, status TEXT NOT NULL, latest_block TEXT, checked_at TEXT NOT NULL,
        latency_ms INTEGER, checks_json TEXT NOT NULL DEFAULT '{}', error TEXT)""")


def _sample(network: str) -> str | None:
    """Known public address, or a checksum-valid generated one (activity not expected)."""
    if SAMPLES.get(network):
        return SAMPLES[network]
    if network == "monero":
        return None
    from app.chains.vectors import VALID
    return (VALID.get(network) or [None])[0]


async def check(network: str, deep: bool = True, advanced: bool = False) -> dict:
    adapter = get_adapter(network)
    started = time.monotonic()
    checks, latest, error = {}, None, None
    try:
        st = await adapter.status()
        latest = st.get("latest_block")
        checks["status"] = "ok"
    except ChainError as exc:
        checks["status"] = f"failed: {exc}"
        error = str(exc)
    except Exception as exc:  # network stack errors
        checks["status"] = f"failed: {type(exc).__name__}"
        error = type(exc).__name__
    sample = _sample(network)
    if deep and checks["status"] == "ok" and sample:
        for capability in ("balance", "history"):
            try:
                if capability == "history":
                    page = await adapter.history(sample, 5)  # small page: verification, not bulk download
                    if page.get("partial_source"):
                        checks[capability] = "partial: " + (page.get("coverage_note") or "fallback source")
                        continue
                else:
                    await adapter.balance(sample)
                checks[capability] = "ok"
            except NotConfigured as exc:
                checks[capability] = f"needs key: {exc}"
            except NotSupported:
                checks[capability] = "not supported"
            except ChainError as exc:
                checks[capability] = f"failed: {exc}"
            except Exception as exc:
                checks[capability] = f"failed: {type(exc).__name__}"
    if advanced and deep and checks["status"] == "ok" and network in EVM_CONFIG and sample:
        checks["advanced"] = await _advanced_evm_checks(adapter, sample)
    base_checks = {key: value for key, value in checks.items() if key != "advanced"}
    if base_checks["status"] != "ok":
        status = "UNAVAILABLE"
    elif network == "monero":
        status = "PARTIAL"
    elif any(str(v).startswith("failed") and "rate limit" not in str(v) for v in base_checks.values()):
        status = "DEGRADED"
    elif any("rate limit" in str(v) for v in base_checks.values()):
        status = "RATE_LIMITED"
    elif any(str(v).startswith(("needs key", "partial")) for v in base_checks.values()):
        status = "PARTIAL"
    else:
        status = "LIVE"
    return {"network": network, "status": status, "latest_block": latest, "checked_at": now_iso(),
            "latency_ms": int((time.monotonic() - started) * 1000), "checks": checks, "error": error}


def store(results: list[dict]) -> None:
    with connect() as db:
        ensure_health_schema(db)
        for r in results:
            db.execute("""INSERT INTO network_health (network,status,latest_block,checked_at,latency_ms,checks_json,error)
                          VALUES (?,?,?,?,?,?,?) ON CONFLICT(network) DO UPDATE SET status=excluded.status,
                          latest_block=excluded.latest_block, checked_at=excluded.checked_at, latency_ms=excluded.latency_ms,
                          checks_json=excluded.checks_json, error=excluded.error""",
                       (r["network"], r["status"], str(r["latest_block"]) if r["latest_block"] is not None else None,
                        r["checked_at"], r["latency_ms"], json.dumps(r["checks"]), r["error"]))


def load() -> dict:
    with connect() as db:
        ensure_health_schema(db)
        rows = db.execute("SELECT * FROM network_health").fetchall()
    return {r["network"]: {**dict(r), "checks": json.loads(r["checks_json"] or "{}")} for r in rows}


async def check_all(networks: list[str] | None = None, deep: bool = True, advanced: bool = False) -> list[dict]:
    targets = networks or ORDER
    semaphore = asyncio.Semaphore(6)

    async def guarded(n):
        async with semaphore:
            return await check(n, deep, advanced)

    results = await asyncio.gather(*(guarded(n) for n in targets))
    store(results)
    return results


def main(argv: list[str]) -> int:
    results = asyncio.run(check_all(argv[1:] or None))
    width = max(len(r["network"]) for r in results)
    print(f"{'NETWORK'.ljust(width)}  STATUS       LATEST BLOCK   DETAILS")
    for r in results:
        details = ", ".join(f"{k}={v}" for k, v in r["checks"].items())
        print(f"{r['network'].ljust(width)}  {r['status'].ljust(11)}  {str(r['latest_block'] or '-').ljust(13)}  {details[:160]}")
    problems = [r for r in results if r["status"] != "LIVE" and r["network"] != "monero"]
    if problems:
        print("\nFULL DETAILS FOR NETWORKS THAT ARE NOT LIVE")
        for r in problems:
            print(f"- {r['network']} ({r['status']}):")
            for k, v in r["checks"].items():
                if v != "ok":
                    print(f"    {k}: {v}")
            if r.get("error"):
                print(f"    error: {r['error']}")
    live = sum(r["status"] == "LIVE" for r in results)
    limited = [r["network"] for r in results if r["status"] == "RATE_LIMITED"]
    print(f"\n{live}/{len(results)} networks LIVE (verified against real sources at {results[0]['checked_at']}).")
    if limited:
        print(f"RATE_LIMITED (temporary, free-tier limit hit; wait ~10 minutes and re-run): {', '.join(limited)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
