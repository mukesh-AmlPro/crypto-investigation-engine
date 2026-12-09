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
from app.intel.balance_changes import balance_changes
from app.intel.mev_proxy import detect_proxy, detect_sandwich
from app.intel.labels import PACK_DIR, load_official_packs

NETWORKS = ["ethereum", "arbitrum-one", "optimism", "polygon", "avalanche-c", "unichain"]
# Public RPCs refuse eth_getLogs without an address, so discovery asks the official contracts from the pack.
DISCOVERY_LABELS = {"Uniswap V4 PoolManager", "Aave V3 Pool", "Balancer V2 Vault"}
TOPICS = [defi.topic("Swap(address,address,int256,int256,uint160,uint128,int24)"),
          defi.topic("Swap(address,uint256,uint256,uint256,uint256,address)"),
          defi.topic("Swap(bytes32,address,int128,int128,uint160,uint128,int24,uint24)"),
          defi.topic("Supply(address,address,address,uint256,uint16)"),
          defi.topic("Withdraw(address,address,address,uint256)"),
          defi.topic("Swap(bytes32,address,address,uint256,uint256)")]
BLOCK_WINDOWS = (3, 20, 100)


def discovery_addresses(network: str) -> list[str]:
    pack = json.loads((PACK_DIR / "official_defi.json").read_text())
    return [e["address"] for e in pack["entries"] if e["network"] == network and e["label"] in DISCOVERY_LABELS]
TXS = 3


async def check(network: str) -> dict:
    adapter = EVMChain(network)
    head = int(await adapter.rpc("eth_blockNumber", [], cache=False), 16) - 2
    addresses = discovery_addresses(network)
    logs = []
    for window in BLOCK_WINDOWS:  # widen until a quiet chain shows some activity
        logs = await adapter.rpc("eth_getLogs", [{"fromBlock": hex(head - window), "toBlock": hex(head),
                                                  "address": addresses, "topics": [TOPICS]}], cache=False) or []
        if logs:
            break
    hashes = list(dict.fromkeys(l["transactionHash"] for l in logs))[:TXS]
    levels: dict[str, int] = {}
    samples = []
    for h in hashes:
        out = await defi.defi_activity(network, h)
        for e in out["events"]:
            levels[e["attribution"]["level"]] = levels.get(e["attribution"]["level"], 0) + 1
        sample = {"tx": h, "actions": out["actions"], "protocols": out["protocols"]}
        if len(samples) == 0:  # one balance-changes read per network (same receipt, informational)
            try:
                bal = await balance_changes(network, h)
                sample["balance_changes"] = {"accounts": len(bal["accounts"]), "tokens": bal["token_count"],
                                             "scaled": sum(1 for a in bal["accounts"] for c in a["changes"] if c["delta"] is not None)}
            except (ChainError, ValueError) as exc:
                sample["balance_changes"] = {"error": f"{type(exc).__name__}: {exc}"}
        samples.append(sample)
    return {"network": network, "discovery_contracts": len(addresses), "candidate_logs": len(logs), "levels": levels, "samples": samples}


MIXER_WINDOW = 400       # blocks per eth_getLogs call
MIXER_MAX_WINDOWS = 60   # bounded scan: about 24,000 blocks (~3.3 days)
MIXER_ADDRESSES_PER_CALL = 10
COMET_WINDOW = 200        # blocks per eth_getLogs call for the Compound check
COMET_MAX_WINDOWS = 10    # bounded scan: about 2,000 blocks (~7 hours)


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
    # Mixer decoding (informational: mixer activity is sporadic, so an empty window is not a failure)
    try:
        adapter = EVMChain("ethereum")
        head = int(await adapter.rpc("eth_blockNumber", [], cache=False), 16) - 2
        pack = json.loads((PACK_DIR / "official_mixers.json").read_text())
        pools = [e["address"] for e in pack["entries"] if e["network"] == "ethereum" and "pool" in e["label"]]
        # Free RPCs refuse wide log ranges (a 2000-block query was rejected), and pool activity is sporadic:
        # walk back in small windows until a pool log is found or the bounded scan ends.
        logs, to_block, windows, window_errors = [], head, 0, []
        while not logs and windows < MIXER_MAX_WINDOWS:
            from_block = to_block - MIXER_WINDOW + 1
            windows += 1
            try:
                # Public RPCs cap the address list (publicnode: at most 10 per eth_getLogs call).
                for i in range(0, len(pools), MIXER_ADDRESSES_PER_CALL):
                    logs += await adapter.rpc("eth_getLogs", [{"fromBlock": hex(from_block), "toBlock": hex(to_block),
                                                               "address": pools[i:i + MIXER_ADDRESSES_PER_CALL]}], cache=False) or []
            except ChainError as exc:
                window_errors.append(f"{type(exc).__name__}: {str(exc)[:120]}")
                if len(window_errors) >= 3:
                    break
            to_block = from_block - 1
        hashes = list(dict.fromkeys(l["transactionHash"] for l in logs))[:2]
        mixer = [(await defi.defi_activity("ethereum", h))["mixer_interaction"] for h in hashes]
        print(json.dumps({"mixer_check": "ethereum", "pools": len(pools), "windows_scanned": windows,
                          "blocks_scanned": head - to_block, "logs": len(logs), "tx_hashes": hashes,
                          "decoded": mixer, "window_errors": window_errors,
                          "rpc_fallbacks": adapter.rpc_fallbacks[-6:], "served_rpc": getattr(adapter, "served_rpc", None)}))
    except (ChainError, ValueError, KeyError) as exc:
        print(json.dumps({"mixer_check": "ethereum", "error": f"{type(exc).__name__}: {exc}"}))
    # Compound V3 (Comet) decoding (informational): find recent market events on the official Ethereum markets
    # and decode them, so attribution and base-token scaling are observed on real receipts.
    try:
        adapter = EVMChain("ethereum")
        head = int(await adapter.rpc("eth_blockNumber", [], cache=False), 16) - 2
        pack = json.loads((PACK_DIR / "official_defi.json").read_text())
        markets = [e["address"] for e in pack["entries"] if e["network"] == "ethereum" and e["entity"] == "Compound"]
        comet_topics = [defi.topic(sig) for sig, family, *_ in defi.EVENTS if family == defi.COMET_FAMILY]
        logs, to_block, windows = [], head, 0
        while not logs and windows < COMET_MAX_WINDOWS:
            from_block = to_block - COMET_WINDOW + 1
            windows += 1
            logs = await adapter.rpc("eth_getLogs", [{"fromBlock": hex(from_block), "toBlock": hex(to_block),
                                                      "address": markets[:MIXER_ADDRESSES_PER_CALL],
                                                      "topics": [comet_topics]}], cache=False) or []
            to_block = from_block - 1
        decoded = []
        for h in list(dict.fromkeys(l["transactionHash"] for l in logs))[:2]:
            out = await defi.defi_activity("ethereum", h)
            decoded.append({"tx": h, "events": [
                {"event": e["event"], "action": e["action"], "level": e["attribution"]["level"],
                 "protocol": e["attribution"]["protocol"], "base_token": e["fields"].get("base_token"),
                 "base_token_read_at": e["fields"].get("base_token_read_at"),
                 "scaled": {k: v.get("symbol") for k, v in e["scaled"].items()}}
                for e in out["events"] if e["family"] == defi.COMET_FAMILY]})
        print(json.dumps({"compound_check": "ethereum", "markets": len(markets), "windows_scanned": windows,
                          "logs": len(logs), "decoded": decoded, "served_rpc": getattr(adapter, "served_rpc", None)}))
    except (ChainError, ValueError, KeyError) as exc:
        print(json.dumps({"compound_check": "ethereum", "error": f"{type(exc).__name__}: {exc}"}))
    # Uniswap V4 pool history (informational): take a pool id from a recent PoolManager swap and read its history.
    try:
        adapter = EVMChain("ethereum")
        head = int(await adapter.rpc("eth_blockNumber", [], cache=False), 16) - 2
        manager = defi._official_pool_manager("ethereum")["address"]
        swap_topic = defi.topic("Swap(bytes32,address,int128,int128,uint160,uint128,int24,uint24)")
        swaps = await adapter.rpc("eth_getLogs", [{"fromBlock": hex(head - 20), "toBlock": hex(head), "address": manager,
                                                   "topics": [swap_topic]}], cache=False) or []
        if swaps:
            pool_id = swaps[0]["topics"][1]
            history = await defi.v4_pool_history("ethereum", pool_id, 2_000, adapter)
            print(json.dumps({"v4_pool_history": "ethereum", "pool_id": pool_id, "actions": history["actions"],
                              "events": len(history["events"]), "complete_for_range": history["complete_for_range"],
                              "range": [history["scanned_from_block"], history["scanned_to_block"]],
                              "error": history["error"], "source": history["source"]}))
        else:
            print(json.dumps({"v4_pool_history": "ethereum", "note": "no V4 swap in the last 20 blocks"}))
    except (ChainError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"v4_pool_history": "ethereum", "error": f"{type(exc).__name__}: {exc}"}))
    # Balancer V2 pool history (informational): a pool id from a recent Vault swap, then its history.
    try:
        adapter = EVMChain("ethereum")
        head = int(await adapter.rpc("eth_blockNumber", [], cache=False), 16) - 2
        vault = defi._official_pool_manager("ethereum", "Balancer V2 Vault")["address"]
        swaps = await adapter.rpc("eth_getLogs", [{"fromBlock": hex(head - 200), "toBlock": hex(head), "address": vault,
                                                   "topics": [defi.topic("Swap(bytes32,address,address,uint256,uint256)")]}],
                                  cache=False) or []
        if swaps:
            pool_id = swaps[0]["topics"][1]
            history = await defi.pool_history("ethereum", "balancer-v2", pool_id, 5_000, adapter)
            print(json.dumps({"balancer_pool_history": "ethereum", "pool_id": pool_id, "actions": history["actions"],
                              "events": len(history["events"]), "complete_for_range": history["complete_for_range"],
                              "range": [history["scanned_from_block"], history["scanned_to_block"]],
                              "error": history["error"]}))
        else:
            print(json.dumps({"balancer_pool_history": "ethereum", "note": "no Vault swap in the last 200 blocks"}))
    except (ChainError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"balancer_pool_history": "ethereum", "error": f"{type(exc).__name__}: {exc}"}))
    # Proxy and sandwich detection (informational): USDC is a long-standing upgradeable proxy on Ethereum.
    try:
        p = await detect_proxy("ethereum", "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48")
        print(json.dumps({"proxy_check": "ethereum USDC", "is_proxy": p["is_proxy"], "type": p["proxy_type"],
                          "implementation": p["implementation"], "admin": p["admin"]}))
    except (ChainError, ValueError) as exc:
        print(json.dumps({"proxy_check": "ethereum USDC", "error": f"{type(exc).__name__}: {exc}"}))
    for sample in results["ethereum"].get("samples", [])[:2]:
        try:
            sw = await detect_sandwich("ethereum", sample["tx"])
            print(json.dumps({"sandwich_check": sample["tx"], "verdict": sw["verdict"], "candidates": len(sw["candidates"])}))
        except (ChainError, ValueError) as exc:
            print(json.dumps({"sandwich_check": sample["tx"], "error": f"{type(exc).__name__}: {exc}"}))
    eth = results["ethereum"].get("levels", {})
    attributed = eth.get("OFFICIAL CONTRACT", 0) + eth.get("FACTORY VERIFIED", 0)
    print(f"DEFI LIVE CHECK: ethereum events attributed by evidence = {attributed}")
    return 0 if attributed else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
