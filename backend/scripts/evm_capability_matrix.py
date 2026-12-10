"""Advanced EVM provider capability matrix (Phase B A09). Informational: read-only probes, never fails the build.

Usage: PYTHONPATH=. python scripts/evm_capability_matrix.py
Writes EVM_CAPABILITIES_OUT (default evm-capabilities.json) and prints one row per enabled EVM network.
"""
import asyncio
import json
import os

from app.chains.evm import EVM_CONFIG
from app.chains.evm_capabilities import CAPABILITIES, evm_capabilities
from app.chains.health import _sample
from app.chains.registry import ORDER, get_adapter

PER_NETWORK_SECONDS = 90
SHORT = {"ok": "ok", "malformed response": "malformed", "oversized response": "oversized", "not supported": "no",
         "no archive state": "pruned", "needs key": "key", "rate limited": "429", "unavailable": "down"}


async def one(network: str) -> dict:
    adapter = get_adapter(network)
    try:
        return await asyncio.wait_for(evm_capabilities(adapter, _sample(network)), PER_NETWORK_SECONDS)
    except asyncio.TimeoutError:
        return {"network": network, "checks": {name: "unavailable" for name in CAPABILITIES},
                "note": f"Timed out after {PER_NETWORK_SECONDS} s; nothing is claimed."}


async def main() -> None:
    networks = [n for n in ORDER if n in EVM_CONFIG]
    rows = [await one(n) for n in networks]
    out = os.getenv("EVM_CAPABILITIES_OUT", "evm-capabilities.json")
    with open(out, "w", encoding="utf-8") as handle:
        json.dump({"networks": rows}, handle, indent=1)
    print(f"EVM CAPABILITY MATRIX ({len(networks)} enabled EVM networks; read-only probes, informational)")
    print("network".ljust(18) + " ".join(c[:10].ljust(10) for c in CAPABILITIES))
    for row in rows:
        checks = row["checks"]
        print(row["network"].ljust(18) + " ".join(
            (SHORT.get(checks.get(c), "n/t") if not str(checks.get(c, "")).startswith("not tested") else "n/t").ljust(10)
            for c in CAPABILITIES))
    print("Legend: ok, malformed, oversized, no = not supported, pruned = no archive state, key = needs key, "
          "429 = rate limited, down = unavailable, n/t = not tested")


async def simulation_observation() -> None:
    """Informational: one read-only simulation per network (a plain call to the sample address)."""
    from app.intel.evm_execution import SimulationIn, simulate_call
    for network in ("ethereum", "zksync-era"):
        if network not in ORDER:
            continue
        sample = _sample(network)
        try:
            out = await simulate_call(network, SimulationIn.model_validate({"from": sample, "to": sample}))
            print(json.dumps({"simulation": network, "outcome": out["outcome"], "gas_estimate": out["gas_estimate"],
                              "trace_available": out["trace_available"],
                              "trace_calls": (out.get("trace") or {}).get("call_count"), "source": out["source"]}))
        except Exception as exc:  # noqa: BLE001 - informational
            print(json.dumps({"simulation": network, "error": f"{type(exc).__name__}: {exc}"[:300]}))


if __name__ == "__main__":
    asyncio.run(main())
    asyncio.run(simulation_observation())
