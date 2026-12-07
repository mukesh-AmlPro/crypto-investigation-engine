"""Informational probe: which keyless Ethereum JSON-RPC endpoints serve eth_getLogs from this runner.

Read-only (eth_blockNumber and one bounded eth_getLogs per endpoint). Prints one JSON line per endpoint.
Used to choose public fallbacks with evidence; it never fails the build."""
import asyncio
import json
import time

import httpx

CANDIDATES = [
    "https://ethereum-rpc.publicnode.com", "https://eth.llamarpc.com", "https://rpc.ankr.com/eth",
    "https://eth.drpc.org", "https://1rpc.io/eth", "https://ethereum.blockpi.network/v1/rpc/public",
    "https://eth-mainnet.public.blastapi.io", "https://cloudflare-eth.com", "https://eth.merkle.io",
    "https://rpc.mevblocker.io", "https://ethereum.rpc.subquery.network/public", "https://eth.api.onfinality.io/public",
]
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"


async def probe(client, url):
    out = {"rpc_logs_probe": url}
    t = time.monotonic()
    try:
        r = await client.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "eth_blockNumber", "params": []})
        head = int(r.json()["result"], 16) - 5
        r = await client.post(url, json={"jsonrpc": "2.0", "id": 2, "method": "eth_getLogs",
                                         "params": [{"fromBlock": hex(head - 399), "toBlock": hex(head), "address": [USDC]}]})
        body = r.json()
        if "result" in body and isinstance(body["result"], list):
            out.update(ok=True, logs=len(body["result"]))
        else:
            out.update(ok=False, error=str(body.get("error"))[:160], http=r.status_code)
    except Exception as exc:  # informational probe: record any failure
        out.update(ok=False, error=f"{type(exc).__name__}: {str(exc)[:120]}")
    out["ms"] = int((time.monotonic() - t) * 1000)
    return out


async def variants():
    """Why does the adapter get HTTP 403 from publicnode when a plain probe does not? Vary one thing at a time."""
    import json as _json
    from app.chains.base import USER_AGENT
    pools = [e["address"] for e in _json.load(open("app/intel/label_packs/official_mixers.json"))["entries"]
             if e["network"] == "ethereum" and "pool" in e["label"]]
    url = "https://ethereum-rpc.publicnode.com"
    for label, ua, addresses in (("probe UA, 1 address", "AMLPro-live-check", [USDC]),
                                 ("adapter UA, 1 address", USER_AGENT, [USDC]),
                                 ("probe UA, 19 pools", "AMLPro-live-check", pools),
                                 ("adapter UA, 19 pools", USER_AGENT, pools)):
        async with httpx.AsyncClient(timeout=20, headers={"User-Agent": ua, "Accept": "application/json"}) as c:
            try:
                head = int((await c.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "eth_blockNumber", "params": []})).json()["result"], 16) - 5
                r = await c.post(url, json={"jsonrpc": "2.0", "id": 2, "method": "eth_getLogs",
                                            "params": [{"fromBlock": hex(head - 399), "toBlock": hex(head), "address": addresses}]})
                print(json.dumps({"publicnode_variant": label, "http": r.status_code, "body": r.text[:160]}))
            except Exception as exc:
                print(json.dumps({"publicnode_variant": label, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}))


async def main():
    async with httpx.AsyncClient(timeout=20, headers={"User-Agent": "AMLPro-live-check"}) as client:
        for result in await asyncio.gather(*(probe(client, u) for u in CANDIDATES)):
            print(json.dumps(result))
    await variants()


if __name__ == "__main__":
    asyncio.run(main())
