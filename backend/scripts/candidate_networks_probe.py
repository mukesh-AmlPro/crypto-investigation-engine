"""Probe extra EVM networks that could be added with no paid service and no manual work.

For each candidate: a keyless public RPC must answer with the right chain id and a fresh
block, and an address that recently sent value must get a non-empty transaction history
from a free source (Blockscout PRO with the owner's free key, Etherscan V2 free tier, or a
keyless Blockscout host or Routescan). KEYLESS means a source with no API key at all returned
history; FREE KEY ONLY means only a free-tier key worked. Nothing else is counted.
Read-only; keys are sent only to their own providers and never printed.
"""
import asyncio
import json
import os

import httpx

CANDIDATES = {
    # id: (name, chain id, [keyless public RPCs], keyless Blockscout host or None)
    # Existing networks are included so keyless history options are measured for them too.
    "bnb-smart-chain": ("BNB Smart Chain", 56, ["https://bsc-rpc.publicnode.com"], None),
    "polygon": ("Polygon", 137, ["https://polygon-bor-rpc.publicnode.com"], "https://polygon.blockscout.com"),
    "arbitrum-one": ("Arbitrum One", 42161, ["https://arbitrum-one-rpc.publicnode.com"], "https://arbitrum.blockscout.com"),
    "sonic": ("Sonic", 146, ["https://sonic-rpc.publicnode.com"], None),
    "gnosis": ("Gnosis", 100, ["https://gnosis-rpc.publicnode.com", "https://rpc.gnosischain.com"], "https://gnosis.blockscout.com"),
    "linea": ("Linea", 59144, ["https://linea-rpc.publicnode.com", "https://rpc.linea.build"], None),
    "scroll": ("Scroll", 534352, ["https://scroll-rpc.publicnode.com", "https://rpc.scroll.io"], "https://scroll.blockscout.com"),
    "celo": ("Celo", 42220, ["https://celo-rpc.publicnode.com", "https://forno.celo.org"], "https://celo.blockscout.com"),
    "mantle": ("Mantle", 5000, ["https://mantle-rpc.publicnode.com", "https://rpc.mantle.xyz"], "https://explorer.mantle.xyz"),
    "zksync-era": ("zkSync Era", 324, ["https://mainnet.era.zksync.io"], "https://zksync.blockscout.com"),
    "moonbeam": ("Moonbeam", 1284, ["https://rpc.api.moonbeam.network"], "https://moonbeam.blockscout.com"),
    "blast": ("Blast", 81457, ["https://rpc.blast.io"], "https://blast.blockscout.com"),
    "opbnb": ("opBNB", 204, ["https://opbnb-rpc.publicnode.com", "https://opbnb-mainnet-rpc.bnbchain.org"], None),
    "cronos": ("Cronos", 25, ["https://cronos-evm-rpc.publicnode.com", "https://evm.cronos.org"], None),
    "unichain": ("Unichain", 130, ["https://unichain-rpc.publicnode.com", "https://mainnet.unichain.org"], "https://unichain.blockscout.com"),
    "taiko": ("Taiko", 167000, ["https://taiko-rpc.publicnode.com", "https://rpc.mainnet.taiko.xyz"], "https://blockscout.mainnet.taiko.xyz"),
    "berachain": ("Berachain", 80094, ["https://berachain-rpc.publicnode.com", "https://rpc.berachain.com"], None),
    "sei-evm": ("Sei EVM", 1329, ["https://sei-evm-rpc.publicnode.com", "https://evm-rpc.sei-apis.com"], "https://seitrace.com"),
    "ink": ("Ink", 57073, ["https://ink-rpc.publicnode.com", "https://rpc-gel.inkonchain.com"], "https://explorer.inkonchain.com"),
    "soneium": ("Soneium", 1868, ["https://soneium-rpc.publicnode.com", "https://rpc.soneium.org"], "https://soneium.blockscout.com"),
    "zora": ("Zora", 7777777, ["https://rpc.zora.energy"], "https://explorer.zora.energy"),
    "mode": ("Mode", 34443, ["https://mainnet.mode.network"], "https://explorer.mode.network"),
    "lisk": ("Lisk", 1135, ["https://rpc.api.lisk.com"], "https://blockscout.lisk.com"),
    "worldchain": ("World Chain", 480, ["https://worldchain-mainnet.g.alchemy.com/public"], "https://worldchain-mainnet.explorer.alchemy.com"),
    "rootstock": ("Rootstock", 30, ["https://public-node.rsk.co"], "https://rootstock.blockscout.com"),
    "fuse": ("Fuse", 122, ["https://rpc.fuse.io"], "https://explorer.fuse.io"),
    "metis": ("Metis", 1088, ["https://andromeda.metis.io/?owner=1088", "https://metis-rpc.publicnode.com"], "https://andromeda-explorer.metis.io"),
    "kava": ("Kava EVM", 2222, ["https://evm.kava.io", "https://kava-evm-rpc.publicnode.com"], "https://kavascan.com"),
    "fraxtal": ("Fraxtal", 252, ["https://rpc.frax.com"], None),
    "aurora": ("Aurora", 1313161554, ["https://mainnet.aurora.dev"], "https://explorer.mainnet.aurora.dev"),
    "flare": ("Flare", 14, ["https://flare-api.flare.network/ext/C/rpc"], "https://flare-explorer.flare.network"),
    "immutable-zkevm": ("Immutable zkEVM", 13371, ["https://rpc.immutable.com"], "https://explorer.immutable.com"),
    "apechain": ("ApeChain", 33139, ["https://rpc.apechain.com"], None),
    "core": ("Core", 1116, ["https://rpc.coredao.org"], None),
    "manta-pacific": ("Manta Pacific", 169, ["https://pacific-rpc.manta.network/http"], "https://pacific-explorer.manta.network"),
    "boba": ("Boba", 288, ["https://mainnet.boba.network"], None),
    "shape": ("Shape", 360, ["https://mainnet.shape.network"], "https://shapescan.xyz"),
    "ethereum-classic": ("Ethereum Classic", 61, ["https://etc.rivet.link"], "https://etc.blockscout.com"),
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
    """A sender of a recent ordinary transaction; value transfers are preferred."""
    start = int(await rpc(client, url, "eth_blockNumber", []), 16) - 300
    fallback = None
    for back in range(0, 60, 3):
        block = await rpc(client, url, "eth_getBlockByNumber", [hex(start - back), True]) or {}
        for t in block.get("transactions") or []:
            if not (isinstance(t, dict) and t.get("from") and int(t["from"], 16) > 0xFFFFFF and t.get("to")):
                continue
            if int(t.get("value") or "0x0", 16) > 0:
                return t["from"]
            fallback = fallback or t["from"]
        if fallback and back >= 15:
            break
    return fallback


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
    try:
        r = await client.get(f"https://api.routescan.io/v2/network/mainnet/evm/{chain_id}/etherscan/api", params={
            "module": "account", "action": "txlist", "address": address, "page": 1, "offset": 5, "sort": "desc"})
        body = r.json() if r.status_code == 200 else {}
        items = body.get("result") if isinstance(body.get("result"), list) else []
        out["routescan_keyless"] = f"{len(items)} items" if items else (f"HTTP {r.status_code}" if r.status_code != 200 else f"error: {str(body.get('result') or body.get('message'))[:60]}")
    except Exception as exc:  # noqa: BLE001
        out["routescan_keyless"] = type(exc).__name__
    if keyless_host:
        try:
            r = await client.get(f"{keyless_host}/api/v2/addresses/{address}/transactions")
            out["blockscout_keyless"] = f"{len(r.json().get('items') or [])} items" if r.status_code == 200 else f"HTTP {r.status_code}"
        except Exception as exc:  # noqa: BLE001
            out["blockscout_keyless"] = type(exc).__name__
    return out


async def probe(client, nid):
    name, chain_id, urls, keyless = CANDIDATES[nid]
    row = {"id": nid, "name": name, "chain_id": chain_id}
    try:
        url, cid, errors = None, None, []
        for candidate in urls:
            try:
                cid = int(await rpc(client, candidate, "eth_chainId", []), 16)
                url = candidate
                break
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{candidate.split('/')[2]}: {type(exc).__name__}")
        if url is None:
            raise RuntimeError("; ".join(errors))
        row["rpc"] = url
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
        keyless_ok = [k for k in good if k.endswith("_keyless")]
        row["status"] = ("KEYLESS" if keyless_ok else "FREE KEY ONLY" if good else "RPC ONLY (no free history source)")
    except Exception as exc:  # noqa: BLE001
        row["status"] = f"RPC FAILED ({type(exc).__name__}: {' '.join(str(exc).split())[:80]})"
    return row


async def main():
    async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": "amlpro-candidate-probe"}) as client:
        rows = await asyncio.gather(*(probe(client, n) for n in CANDIDATES))
    print("CANDIDATE NETWORK PROBE (free sources only)")
    for r in rows:
        print(f"  {r['id']:<12} {r['chain_id']:<7} {r['status'][:45]:<45} {json.dumps(r.get('history', {}))}")
    for label in ("KEYLESS", "FREE KEY ONLY"):
        ids = [r["id"] for r in rows if r["status"] == label]
        print(f"{label} {len(ids)}/{len(rows)}: {', '.join(ids) or 'none'}")
    with open("candidate-networks.json", "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=2)


if __name__ == "__main__":
    asyncio.run(main())
