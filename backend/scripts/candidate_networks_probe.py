"""Probe extra EVM networks that could be added with no paid service and no manual work.

For each candidate: a keyless public RPC must answer with the right chain id and a fresh
block, and an address that recently sent value must get a non-empty transaction history
from a free source (Blockscout PRO with the owner's free key, Etherscan V2 free tier, or a
keyless Blockscout host). Only candidates that pass every check are reported ADDABLE.
Read-only; keys are sent only to their own providers and never printed.
"""
import asyncio
import json
import os

import httpx

CANDIDATES = {
    # id: (name, chain id, keyless public RPC, keyless Blockscout host or None)
    "gnosis": ("Gnosis", 100, "https://gnosis-rpc.publicnode.com", "https://gnosis.blockscout.com"),
    "linea": ("Linea", 59144, "https://linea-rpc.publicnode.com", None),
    "scroll": ("Scroll", 534352, "https://scroll-rpc.publicnode.com", "https://scroll.blockscout.com"),
    "celo": ("Celo", 42220, "https://celo-rpc.publicnode.com", "https://celo.blockscout.com"),
    "mantle": ("Mantle", 5000, "https://mantle-rpc.publicnode.com", None),
    "zksync-era": ("zkSync Era", 324, "https://mainnet.era.zksync.io", "https://zksync.blockscout.com"),
    "moonbeam": ("Moonbeam", 1284, "https://moonbeam-rpc.publicnode.com", None),
    "blast": ("Blast", 81457, "https://blast-rpc.publicnode.com", None),
    "opbnb": ("opBNB", 204, "https://opbnb-rpc.publicnode.com", None),
    "cronos": ("Cronos", 25, "https://cronos-evm-rpc.publicnode.com", None),
    "unichain": ("Unichain", 130, "https://unichain-rpc.publicnode.com", "https://unichain.blockscout.com"),
    "taiko": ("Taiko", 167000, "https://taiko-rpc.publicnode.com", None),
    "berachain": ("Berachain", 80094, "https://berachain-rpc.publicnode.com", None),
    "sei-evm": ("Sei EVM", 1329, "https://sei-evm-rpc.publicnode.com", None),
    "ink": ("Ink", 57073, "https://ink-rpc.publicnode.com", "https://explorer.inkonchain.com"),
    "soneium": ("Soneium", 1868, "https://soneium-rpc.publicnode.com", "https://soneium.blockscout.com"),
}
BS_KEY = os.getenv("AMLPRO_BLOCKSCOUT_API_KEY", "").strip()
ES_KEY = os.getenv("AMLPRO_ETHERSCAN_API_KEY", "").strip()


async def rpc(client, url, method, params):
    r = await client.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    r.raise_for_status()
    body = r.json()
    if body.get("error"):
        raise RuntimeError(str(body["error"])[:120])
    return body["result"]


async def discover(client, url):
    start = int(await rpc(client, url, "eth_blockNumber", []), 16) - 300
    for back in range(8):
        block = await rpc(client, url, "eth_getBlockByNumber", [hex(start - back), True]) or {}
        for t in block.get("transactions") or []:
            if isinstance(t, dict) and t.get("from") and int(t["from"], 16) > 0xFFFFFF and t.get("to") \
                    and int(t.get("value") or "0x0", 16) > 0:
                return t["from"]
    return None


async def history_sources(client, chain_id, address, keyless_host):
    out = {}
    if BS_KEY:
        try:
            r = await client.get(f"https://api.blockscout.com/{chain_id}/api/v2/addresses/{address}/transactions",
                                 params={"apikey": BS_KEY})
            out["blockscout_pro"] = f"{len(r.json().get('items') or [])} items" if r.status_code == 200 else f"HTTP {r.status_code}"
        except Exception as exc:  # noqa: BLE001
            out["blockscout_pro"] = type(exc).__name__
    if ES_KEY:
        try:
            r = await client.get("https://api.etherscan.io/v2/api", params={
                "chainid": chain_id, "module": "account", "action": "txlist", "address": address,
                "page": 1, "offset": 5, "sort": "desc", "apikey": ES_KEY})
            body = r.json()
            items = body.get("result") if isinstance(body.get("result"), list) else []
            out["etherscan_v2"] = f"{len(items)} items" if items else f"error: {str(body.get('result') or body.get('message'))[:70]}"
        except Exception as exc:  # noqa: BLE001
            out["etherscan_v2"] = type(exc).__name__
    if keyless_host:
        try:
            r = await client.get(f"{keyless_host}/api/v2/addresses/{address}/transactions")
            out["blockscout_keyless"] = f"{len(r.json().get('items') or [])} items" if r.status_code == 200 else f"HTTP {r.status_code}"
        except Exception as exc:  # noqa: BLE001
            out["blockscout_keyless"] = type(exc).__name__
    return out


async def probe(client, nid):
    name, chain_id, url, keyless = CANDIDATES[nid]
    row = {"id": nid, "name": name, "chain_id": chain_id, "rpc": url.split("/")[2]}
    try:
        cid = int(await rpc(client, url, "eth_chainId", []), 16)
        row["rpc_ok"] = cid == chain_id
        if not row["rpc_ok"]:
            row["status"] = f"WRONG CHAIN ({cid})"
            return row
        address = await discover(client, url)
        if not address:
            row["status"] = "NO SAMPLE (no recent value transfer found)"
            return row
        row["sample"] = address
        row["history"] = await history_sources(client, chain_id, address, keyless)
        good = [k for k, v in row["history"].items() if v.endswith(" items") and not v.startswith("0 ")]
        row["working_history_sources"] = good
        row["status"] = "ADDABLE" if good else "RPC ONLY (no free history source)"
    except Exception as exc:  # noqa: BLE001
        row["status"] = f"RPC FAILED ({type(exc).__name__}: {' '.join(str(exc).split())[:80]})"
    return row


async def main():
    async with httpx.AsyncClient(timeout=20, headers={"User-Agent": "amlpro-candidate-probe"}) as client:
        rows = await asyncio.gather(*(probe(client, n) for n in CANDIDATES))
    print("CANDIDATE NETWORK PROBE (free sources only)")
    for r in rows:
        print(f"  {r['id']:<12} {r['chain_id']:<7} {r['status']:<45} {json.dumps(r.get('history', {}))}")
    addable = [r["id"] for r in rows if r["status"] == "ADDABLE"]
    print(f"ADDABLE {len(addable)}/{len(rows)}: {', '.join(addable) or 'none'}")
    with open("candidate-networks.json", "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=2)


if __name__ == "__main__":
    asyncio.run(main())
