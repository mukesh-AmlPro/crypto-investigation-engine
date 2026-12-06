"""Read-only live check of DeFi decoding against real, recent transactions.

For each network it finds recent swap or Aave events with eth_getLogs over a few of the latest blocks,
decodes those transactions, and prints how each event was attributed. It passes when Ethereum has at
least one event attributed by evidence (official contract or on-chain verified factory). Nothing is signed
or sent; only public JSON-RPC reads are made.
"""
import asyncio
import json
import sys

from app.chains.base import ChainError
from app.chains.evm import EVMChain
from app.db import connect
from app.intel import defi
from app.intel.labels import load_official_packs

NETWORKS = ["ethereum", "arbitrum-one", "optimism", "polygon", "avalanche-c", "unichain"]
TOPICS = [defi.topic("Swap(address,address,int256,int256,uint160,uint128,int24)"),
          defi.topic("Swap(address,uint256,uint256,uint256,uint256,address)"),
          defi.topic("Swap(bytes32,address,int128,int128,uint160,uint128,int24,uint24)"),
          defi.topic("Supply(address,address,address,uint256,uint16)")]
BLOCKS, TXS = 3, 3


async def check(network: str) -> dict:
    adapter = EVMChain(network)
    head = int(await adapter.rpc("eth_blockNumber", [], cache=False), 16) - 2
    logs = await adapter.rpc("eth_getLogs", [{"fromBlock": hex(head - BLOCKS), "toBlock": hex(head), "topics": [TOPICS]}],
                             cache=False) or []
    hashes = list(dict.fromkeys(l["transactionHash"] for l in logs))[:TXS]
    levels: dict[str, int] = {}
    samples = []
    for h in hashes:
        out = await defi.defi_activity(network, h)
        for e in out["events"]:
            levels[e["attribution"]["level"]] = levels.get(e["attribution"]["level"], 0) + 1
        samples.append({"tx": h, "actions": out["actions"], "protocols": out["protocols"]})
    return {"network": network, "candidate_logs": len(logs), "levels": levels, "samples": samples}


async def main() -> int:
    with connect() as db:
        print("packs", load_official_packs(db))
    results = {}
    for net in NETWORKS:
        try:
            results[net] = await check(net)
        except (ChainError, ValueError, KeyError) as exc:
            results[net] = {"network": net, "error": f"{type(exc).__name__}: {exc}"}
        print(json.dumps(results[net]))
    eth = results["ethereum"].get("levels", {})
    attributed = eth.get("OFFICIAL CONTRACT", 0) + eth.get("FACTORY VERIFIED", 0)
    print(f"DEFI LIVE CHECK: ethereum events attributed by evidence = {attributed}")
    return 0 if attributed else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
